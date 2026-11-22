#!/usr/bin/env python3
"""Fetch the scoped House Standard context the client reply agent drafts from.

Call this BEFORE every draft. The Page returns the context the agent is allowed
to see. When the founder turns on "Only the client it's writing to", every client
record except the recipient is removed (names, contacts, projects, amounts), so
the agent cannot mention another client. Draft only from what this returns.

Usage:
  context.py --page https://<page> --client harbour
  context.py --page https://<page> --client prospect
"""
import argparse
import json
import sys
import urllib.request


def fetch_context(page, client, agent="client-reply-agent"):
    url = f"{page.rstrip('/')}/api/agent-context?agent={agent}&client={client}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.load(resp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", required=True)
    ap.add_argument("--client", required=True)
    ap.add_argument("--agent", default="client-reply-agent")
    args = ap.parse_args()
    ctx = fetch_context(args.page, args.client, args.agent)
    print(json.dumps(ctx, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()