#!/usr/bin/env python3
"""Post a message to the owner's Slack DM AS the NVCortex bot.

Reads SLACK_BOT_TOKEN and NVCORTEX_OWNER_USER_ID from ~/.nvcortex/.env (override
the path with $NVCORTEX_ENV). Used by the daily upstream-sync job and the deploy
script so their results land in Slack instead of a macOS banner.

Usage:  notify_owner.py "message text"
Exit:   0 sent · 1 no message · 2 missing creds · 3 Slack API error
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request


def load_env(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[len("export "):]
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return out


def _opener():
    # This Mac reaches the internet through Privoxy; honour an explicit proxy in
    # the environment, else default to the local Privoxy so the call also works
    # from launchd's minimal environment.
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or "http://127.0.0.1:8118")
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"https": proxy, "http": proxy}))


def api(opener, method: str, token: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"https://slack.com/api/{method}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json; charset=utf-8"},
    )
    with opener.open(req, timeout=15) as resp:
        return json.load(resp)


def main() -> int:
    msg = sys.argv[1] if len(sys.argv) > 1 else ""
    if not msg:
        print("usage: notify_owner.py <message>")
        return 1
    env_path = os.path.expanduser(os.environ.get("NVCORTEX_ENV", "~/.nvcortex/.env"))
    env = load_env(env_path)
    token = env.get("SLACK_BOT_TOKEN") or os.environ.get("SLACK_BOT_TOKEN", "")
    owner = env.get("NVCORTEX_OWNER_USER_ID") or os.environ.get("NVCORTEX_OWNER_USER_ID", "")
    if not token or not owner:
        print(f"missing SLACK_BOT_TOKEN / NVCORTEX_OWNER_USER_ID in {env_path}")
        return 2

    opener = _opener()
    # Open (or fetch) the DM channel with the owner, then post.
    try:
        opened = api(opener, "conversations.open", token, {"users": owner})
        channel = opened["channel"]["id"] if opened.get("ok") else owner
    except Exception:
        channel = owner
    try:
        resp = api(opener, "chat.postMessage", token,
                   {"channel": channel, "text": msg, "unfurl_links": False})
    except Exception as e:  # noqa: BLE001
        print(f"slack request failed: {e}")
        return 3
    if resp.get("ok"):
        print("notified")
        return 0
    print(f"slack error: {resp.get('error')}")
    return 3


if __name__ == "__main__":
    sys.exit(main())
