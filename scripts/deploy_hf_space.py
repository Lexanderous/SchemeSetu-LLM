"""Create (if needed) and update the SchemeSetu Docker Space on Hugging Face.

Usage:
    HF_TOKEN=... python scripts/deploy_hf_space.py --folder space [--space user/schemesetu]

The space id defaults to $HF_SPACE, then to <token owner>/schemesetu.
"""

from __future__ import annotations

import argparse
import os
import sys
import time


def report(message: str) -> None:
    """Print and add to the GitHub Actions job summary (shown at the top of the run page)."""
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
    parser.add_argument("--private", action="store_true")
    parser.add_argument(
        "--wait", type=int, default=900, help="seconds to wait for the Space to start (0 = do not wait)"
    )
    args = parser.parse_args()

    token = os.environ.get("HF_TOKEN")
    if not token:
        sys.exit("HF_TOKEN is not set")
    api = HfApi(token=token)
    space = args.space or f"{api.whoami()['name']}/schemesetu"

    api.create_repo(space, repo_type="space", space_sdk="docker", private=args.private, exist_ok=True)
    api.upload_folder(
        folder_path=args.folder, repo_id=space, repo_type="space", commit_message=args.commit, delete_patterns=["*"]
    )
    owner, name = space.split("/")
    app_url = f"https://{owner.lower()}-{name.lower().replace('_', '-')}.hf.space"
    print(f"Space:   https://huggingface.co/spaces/{space}")
    print(f"App URL: {app_url}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as fh:
            fh.write(f"Space: https://huggingface.co/spaces/{space}\n\nApp: {app_url}\n")

    deadline = time.time() + args.wait
    stage = None
    while time.time() < deadline:
        stage = api.get_space_runtime(space).stage
        print(f"runtime stage: {stage}", flush=True)
        if stage == "RUNNING":
            return
        if stage in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR"):
            fail(f"the Space reported {stage}; open the Space page and check its Logs tab.")
        time.sleep(20)
    if args.wait:
        report(f"Space not running yet (last stage: {stage}); it may still be building, check the Space page.")


if __name__ == "__main__":
    main()
