"""LLM backends.

Three interchangeable backends implement one small interface:

* OpenAICompatibleBackend - any /v1/chat/completions server: vLLM or TGI serving
  Qwen2.5-7B-Instruct (supports JSON-schema guided decoding), the Hugging Face
  inference router, or a hosted API.
* TransformersBackend - loads Qwen2.5-7B-Instruct (or any chat model) locally with
  Hugging Face Transformers. Schema conformance is enforced by the caller with a
  validate-and-repair loop.
* ScriptedBackend - deterministic canned responses, used by the test-suite.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Protocol

Message = dict[str, str]


@dataclass
class LLMResponse:
    text: str
    mean_logprob: float | None = None
    latency_s: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMBackend(Protocol):
    name: str

    def generate(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        seed: int | None = None,
    ) -> LLMResponse: ...


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _close(text: str) -> str:
    """Add the brackets a model left off at the very end. Small models drop the last one surprisingly often."""
    stack: list[str] = []
    in_str = esc = False
    for ch in text:
        if in_str:
            in_str, esc = (True, not esc) if ch == "\\" else (ch != '"' or esc, False)
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if not stack or stack.pop() != ch:
                return text  # broken in the middle: not something to guess at
    return text if in_str else text + "".join(reversed(stack))


def extract_json(text: str) -> Any:
    """Parse the first JSON object or array in a model response (tolerates code fences and prose)."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    for cand in candidates:
        cand = cand.strip()
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            pass
        if cand[:1] in ("{", "["):
            # before looking for a smaller complete object inside: that would silently be the wrong one
            try:
                return json.loads(_close(cand))
            except json.JSONDecodeError:
                pass
        for open_ch, close_ch in (("{", "}"), ("[", "]")):
            start = cand.find(open_ch)
            if start < 0:
                continue
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(cand)):
                ch = cand[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(cand[start : i + 1])
                        except json.JSONDecodeError:
                            break
    raise ValueError("no JSON object found in model output")


class OpenAICompatibleBackend:
    """Client for any OpenAI-compatible chat-completions endpoint."""

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:8000/v1",
        api_key: str | None = None,
        timeout: float = 120.0,
        guided_json: bool = True,
        max_retries: int = 3,
        logprobs: bool = False,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.guided_json = guided_json
        self.max_retries = max_retries
        self.logprobs = logprobs  # off by default: some servers keep full-vocabulary logits for it
        self.name = f"openai:{model}"
        import httpx  # imported lazily so the package also loads where httpx is absent (e.g. Pyodide)

        self._httpx = httpx
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(timeout=timeout, headers=headers)

    def generate(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        seed: int | None = None,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self.logprobs:
            body["logprobs"] = True
        if seed is not None:
            body["seed"] = seed
        if json_schema is not None and self.guided_json:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": json_schema, "strict": False},
            }
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            t0 = time.perf_counter()
            try:
                resp = self._client.post(f"{self.base_url}/chat/completions", json=body)
                if resp.status_code == 400 and "response_format" in body:
                    # Server does not support guided decoding: fall back to prompt-only JSON.
                    body.pop("response_format")
                    resp = self._client.post(f"{self.base_url}/chat/completions", json=body)
                if resp.status_code == 400 and "logprobs" in body:
                    body.pop("logprobs")
                    resp = self._client.post(f"{self.base_url}/chat/completions", json=body)
                resp.raise_for_status()
                data = resp.json()
                choice = data["choices"][0]
                lp = None
                content_lp = ((choice.get("logprobs") or {}).get("content")) or []
                if content_lp:
                    lp = sum(t["logprob"] for t in content_lp) / len(content_lp)
                usage = data.get("usage") or {}
                return LLMResponse(
                    text=choice["message"]["content"] or "",
                    mean_logprob=lp,
                    latency_s=time.perf_counter() - t0,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                )
            except (self._httpx.HTTPError, KeyError) as exc:
                last_exc = exc
                time.sleep(min(2**attempt, 8))
        raise RuntimeError(f"LLM request failed after {self.max_retries} attempts: {last_exc}")

    def stream(self, messages: list[Message], *, temperature: float = 0.0, max_tokens: int = 700) -> Iterator[str]:
        """Yield text as the server produces it."""
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        with self._client.stream("POST", f"{self.base_url}/chat/completions", json=body) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                choices = json.loads(data).get("choices") or [{}]
                if piece := (choices[0].get("delta") or {}).get("content"):
                    yield piece


class TransformersBackend:
    """Local Hugging Face Transformers backend (default model: Qwen/Qwen2.5-7B-Instruct)."""

    def __init__(self, model_id: str = "Qwen/Qwen2.5-7B-Instruct", load_in_4bit: bool = False) -> None:
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("install the 'llm' extra: pip install -e '.[llm]'") from exc
        self._torch = torch
        self.name = f"hf:{model_id}"
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        kwargs: dict[str, Any] = {"torch_dtype": "auto", "device_map": "auto"}
        if load_in_4bit:
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, **kwargs)

    def generate(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        seed: int | None = None,
    ) -> LLMResponse:  # pragma: no cover - needs model weights
        torch = self._torch
        if seed is not None:
            torch.manual_seed(seed)
        prompt = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tokenizer([prompt], return_tensors="pt").to(self.model.device)
        t0 = time.perf_counter()
        out = self.model.generate(
            **inputs,
            max_new_tokens=max_tokens,
            do_sample=temperature > 0,
            temperature=temperature if temperature > 0 else None,
            top_p=0.95 if temperature > 0 else None,
            output_scores=True,
            return_dict_in_generate=True,
        )
        gen = out.sequences[0, inputs["input_ids"].shape[1] :]
        scores = self.model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)[0]
        finite = [float(s) for s in scores if math.isfinite(float(s))]
        return LLMResponse(
            text=self.tokenizer.decode(gen, skip_special_tokens=True),
            mean_logprob=sum(finite) / len(finite) if finite else None,
            latency_s=time.perf_counter() - t0,
            prompt_tokens=int(inputs["input_ids"].shape[1]),
            completion_tokens=int(gen.shape[0]),
        )


class ScriptedBackend:
    """Deterministic backend for tests: a callable maps the message list to a response string."""

    def __init__(self, responder: Callable[[list[Message]], str], name: str = "scripted") -> None:
        self.responder = responder
        self.name = name
        self.calls: list[list[Message]] = []

    def generate(self, messages, *, json_schema=None, temperature=0.0, max_tokens=1024, seed=None) -> LLMResponse:
        self.calls.append(messages)
        return LLMResponse(text=self.responder(messages), mean_logprob=-0.05)


def backend_from_env() -> LLMBackend | None:
    """Build a backend from SCHEMESETU_LLM_* environment variables, or None if disabled."""
    kind = os.environ.get("SCHEMESETU_LLM_BACKEND", "none").lower()
    model = os.environ.get("SCHEMESETU_LLM_MODEL", "Qwen/Qwen2.5-7B-Instruct")
    if kind in ("", "none", "off"):
        return None
    if kind in ("openai", "vllm", "hf-router", "tgi"):
        return OpenAICompatibleBackend(
            model=model,
            base_url=os.environ.get("SCHEMESETU_LLM_BASE_URL", "http://localhost:8000/v1"),
            api_key=os.environ.get("SCHEMESETU_LLM_API_KEY") or os.environ.get("HF_TOKEN"),
            guided_json=os.environ.get("SCHEMESETU_LLM_GUIDED_JSON", "1") == "1",
        )
    if kind in ("transformers", "hf"):
        return TransformersBackend(model, load_in_4bit=os.environ.get("SCHEMESETU_LLM_4BIT") == "1")
    raise ValueError(f"unknown SCHEMESETU_LLM_BACKEND={kind!r}")
