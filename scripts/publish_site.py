#!/usr/bin/env python3
"""Publish local SarkariIndex content/changes cleanly to GitHub (triggers Cloudflare Pages deploy)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cmd(cmd: list[str], *, check_env: dict[str, str] | None = None) -> int:
    env = os.environ.copy()
    env["ASTRO_TELEMETRY_DISABLED"] = "1"
    if check_env:
        env.update(check_env)
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line.rstrip("\r\n"), flush=True)
    return proc.wait()


def _capture_git(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    return proc.returncode, (proc.stdout or "").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify build and push SarkariIndex updates to GitHub.")
    parser.add_argument("--scope", choices=["content", "all"], default="content")
    parser.add_argument("--message", default="", help="Git commit message")
    parser.add_argument("--build", action="store_true", help="Run npx astro check and npm run build first")
    args = parser.parse_args()

    rc_branch, branch = _capture_git(["rev-parse", "--abbrev-ref", "HEAD"])
    if rc_branch != 0 or not branch or branch == "HEAD":
        print("[ERROR] Could not determine current Git branch.", flush=True)
        return 1

    if args.build:
        print("[1/4] Running npx astro check...", flush=True)
        npx_bin = "npx.cmd" if os.name == "nt" else "npx"
        npm_bin = "npm.cmd" if os.name == "nt" else "npm"
        if _run_cmd([npx_bin, "astro", "check"]) != 0:
            print("[ERROR] astro check failed. Aborting publish.", flush=True)
            return 1
        print("[2/4] Running npm run build...", flush=True)
        if _run_cmd([npm_bin, "run", "build"]) != 0:
            print("[ERROR] npm run build failed. Aborting publish.", flush=True)
            return 1
    else:
        print("[1/4] Skipping local Astro check/build (--build disabled).", flush=True)

    print(f"[3/4] Staging changes (scope={args.scope})...", flush=True)
    if args.scope == "content":
        stage_targets = [
            rel
            for rel in ("src/data/jobs", "src/data/admissions")
            if (REPO_ROOT / rel).exists()
        ]
        if stage_targets:
            rc = _run_cmd(["git", "add", "--", *stage_targets])
            if rc != 0:
                print("[ERROR] Failed to stage src/data files.", flush=True)
                return rc
    else:
        rc = _run_cmd(["git", "add", "-A"])
        if rc != 0:
            print("[ERROR] Failed to stage workspace files.", flush=True)
            return rc

    # Check if there are staged changes OR unpushed commits ahead of upstream
    diff_rc, _ = _capture_git(["diff", "--cached", "--quiet"])
    has_staged = diff_rc != 0

    ahead = 0
    up_rc, up_count = _capture_git(["rev-list", "--count", "@{u}..HEAD"])
    if up_rc == 0 and up_count.isdigit():
        ahead = int(up_count)

    if has_staged:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        msg = args.message.strip() or (
            f"chore(content): publish recruitment updates ({today})"
            if args.scope == "content"
            else f"chore: publish SarkariIndex updates ({today})"
        )
        print(f"Committing staged changes: {msg}", flush=True)
        if _run_cmd(["git", "commit", "-m", msg]) != 0:
            print("[ERROR] git commit failed.", flush=True)
            return 1
        ahead += 1
    elif ahead == 0:
        print("No new changes or unpushed commits to publish. Live site is up to date.", flush=True)
        print("Run Summary: published=0, skipped=no_changes", flush=True)
        return 0

    print(f"[4/4] Pushing branch '{branch}' ({ahead} commit(s)) to GitHub origin...", flush=True)
    push_rc = _run_cmd(["git", "push", "origin", branch])
    if push_rc != 0:
        print("[ERROR] git push failed. Check Git credentials / network access.", flush=True)
        return push_rc

    print("Run Summary: pushed=ok, live_url=https://sarkariindex.pages.dev/", flush=True)
    print(
        "SUCCESS: Changes pushed to GitHub. Cloudflare Pages will deploy https://sarkariindex.pages.dev/ shortly.",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
