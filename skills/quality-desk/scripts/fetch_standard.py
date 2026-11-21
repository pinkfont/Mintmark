#!/usr/bin/env python3
"""Fetch the canonical House Standard from the Page so the desk always judges
against the current version. This is a data-fetch step, not judging logic."""
import argparse
import json
import urllib.request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", required=True, help="published Page base URL")
    ap.add_argument("--out", required=True, help="write the standard markdown here")
    a = ap.parse_args()
    with urllib.request.urlopen(a.page.rstrip("/") + "/api/house-standard", timeout=60) as r:
        d = json.load(r)
    open(a.out, "w", encoding="utf-8").write(d["content"])
    print(f"house standard v{d['version']} -> {a.out}")


if __name__ == "__main__":
    main()