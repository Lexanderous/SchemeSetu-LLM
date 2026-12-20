"""Create (if needed) and update the SchemeSetu Docker Space on Hugging Face.

Usage:
    HF_TOKEN=... python scripts/deploy_hf_space.py --folder space [--space user/schemesetu]

The space id defaults to $HF_SPACE, then to <token owner>/schemesetu. Problems are explained in the
GitHub Actions job summary, which is shown at the top of the workflow run page.
"""

from __future__ import annotations

import argparse
import os
import sys
import time


def report(message: str) -> None:
    print(message, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as fh:
            fh.write(message + "\n\n")


def fail(message: str) -> None:
    report(f"**Deployment failed:** {message}")
    sys.exit(1)


def main() -> None:
    from huggingface_hub import HfApi
    from huggingface_hub.utils import HfHubHTTPError

    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", required=True)
    parser.add_argument("--space", default=os.environ.get("HF_SPACE") or None)
    parser.add_argument("--commit", default="Deploy SchemeSetu")
    parser.add_argument("--sdk", choices=["static", "docker"], default="static")
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--wait", type=int, default=900, help="seconds to wait for the Space to start (0 = no wait)")
    args = parser.parse_args()

    token = (os.environ.get("HF_TOKEN") or "").strip()
    if not token:
        fail("the HF_TOKEN secret is empty.")
    if not token.startswith("hf_"):
        fail("HF_TOKEN does not look like a Hugging Face token (they start with 'hf_'). Paste the token itself.")
    api = HfApi(token=token)
    try:
        who = api.whoami()
    except HfHubHTTPError as exc:
        fail(f"Hugging Face rejected the token ({exc}). Create a new token and update the HF_TOKEN secret.")
    role = ((who.get("auth") or {}).get("accessToken") or {}).get("role")
    report(f"Authenticated to Hugging Face as `{who['name']}` (token type: {role or 'unknown'}).")
    if role == "read":
        fail("the token is a READ token. Create a token of type WRITE and update the HF_TOKEN secret.")
    space = args.space or f"{who['name']}/schemesetu"

    try:
        api.create_repo(space, repo_type="space", space_sdk=args.sdk, private=args.private, exist_ok=True)
    except HfHubHTTPError as exc:
        fail(
            f"could not create Space `{space}` ({exc}). A 402 error means this SDK needs Hugging Face PRO; "
            "use HF_SPACE_SDK=static (free). With a fine-grained token, enable write access to repositories "
            "in your namespace, or use a token of type WRITE."
        )
    try:
        api.upload_folder(
            folder_path=args.folder, repo_id=space, repo_type="space", commit_message=args.commit, delete_patterns=["*"]
        )
    except (HfHubHTTPError, ValueError) as exc:
        fail(f"upload to `{space}` failed ({exc}).")

    owner, name = space.split("/")
    app_url = f"https://{owner.lower()}-{name.lower().replace('_', '-')}.hf.space"
    report(f"Space: https://huggingface.co/spaces/{space}")
    report(f"App: {app_url} (a Docker build takes about 5 minutes; a static Space is ready in seconds)")

    deadline = time.time() + args.wait
    stage = None
    while time.time() < deadline:
        stage = api.get_space_runtime(space).stage
        print(f"runtime stage: {stage}", flush=True)
        if stage == "RUNNING":
            report("The Space is running.")
            return
        if stage in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR"):
            fail(f"the Space reported {stage}; open the Space page and check its Logs tab.")
        time.sleep(20)
    if args.wait:
        report(f"Space not running yet (last stage: {stage}); it may still be building, check the Space page.")


if __name__ == "__main__":
    main()
