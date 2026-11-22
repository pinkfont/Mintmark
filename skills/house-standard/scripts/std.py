#!/usr/bin/env python3
"""Read-only House Standard accessor. Never writes."""
import argparse
import json
import re
import sys


def parse(path):
    entries, section = {}, None
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^## (\S+)", line)
        if m:
            section = m.group(1)
            continue
        m = re.match(r"^- \[([^\]]+)\]\s*(.*)$", line)
        if m:
            fields = dict(p.split("=", 1) for p in m.group(2).split("|") if "=" in p)
            fields = {k.strip(): v.strip() for k, v in fields.items()}
            entries[m.group(1)] = {"section": section, "fields": fields}
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("cmd", choices=["section", "entry", "price", "away", "all"])
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args()
    entries = parse(a.file)
    if a.cmd == "section":
        out = {k: v["fields"] for k, v in entries.items() if v["section"] == a.arg}
    elif a.cmd == "entry":
        out = entries.get(a.arg, {"error": "entry not in standard — unsupported"})
    elif a.cmd == "price":
        n = re.sub(r"[^a-z0-9]+", " ", a.arg.lower()).strip()
        out = next(({"entry": k, **v["fields"]} for k, v in entries.items()
                    if v["section"] == "prices"
                    and re.sub(r"[^a-z0-9]+", " ", v["fields"].get("item", "").lower()).strip() == n),
                   {"error": "no current price for that item — unsupported"})
    elif a.cmd == "away":
        out = {k: v["fields"] for k, v in entries.items() if v["section"] == "away"}
    else:
        out = entries
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()