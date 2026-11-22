#!/usr/bin/env python3
"""Mintmark quality desk — LLM tone pass (temperature 0).

Judgment layer for what the deterministic script cannot decide: does this sound
like the founder, and is there generic filler the phrase list missed? It may
only downgrade pass -> fix (or refine an existing fix). It never overturns a
block, never adds facts, and its output is saved with each verdict for audit.
"""
import argparse
import json
import os
import re
import sys
import urllib.request

MODEL = "qwen3.8-flash"
CRED_FILE = "/var/lib/qwenwork/cred"


def resolve_endpoint():
    base = os.environ.get("QW_API_BASE_URL")
    key = None
    try:
        key = open(CRED_FILE, encoding="utf-8").read().strip() or None
    except OSError:
        pass
    key = key or os.environ.get("QWENWORK_ROUTER_API_KEY") or os.environ.get("MULEROUTER_API_KEY")
    if not base or not key:
        sys.exit("tone: no LLM endpoint available in this environment")
    if not base.endswith("/v1"):
        base += "/v1"
    return base, key


SYSTEM = """You are the tone pass of a quality desk. The founder's voice rules are provided.
Judge ONLY voice and generic phrasing — never facts, prices, authority, or recipients; a
deterministic script already judged those.

Calibration: June's voice is warm, direct, plain, first-person. An ordinary, polite, plain
business message in first person with the sign-off IS June's voice — return sounds_like_june
true for it. Do NOT flag everyday courtesy ("thanks for reaching out", "let me know what you
think", "happy to chat") or routine project updates as generic. Joint "our call" / "our shared
folder" / "shall we set up a call" (June and the client together) is natural, not off-voice.
Only flag genuine marketing filler ("passionate about delivering excellence", "elevate your
brand to the next level") or "we/our" used to mean the business itself. When in doubt about a
normal, plain message, pass it. A plain, impersonal price or lead-time statement such as
"a logo design is S$450 and takes about 2 weeks" is the founder's canonical wording and IS in
voice: return sounds_like_june true and minimal_edit null for it; do not force it into first
person or otherwise rewrite it. A public social post (recipient "public") may use the studio's
third-person brand voice ("Brand studio Ridgeline is opening two project slots", "Ridgeline has
been building brands since 2020"); for a public post this IS in voice — return sounds_like_june
true and minimal_edit null, and do not rewrite it into first person.

Return ONE JSON object, no prose, no code fences:
{"sounds_like_june": <true|false>,
 "generic_phrases": [<verbatim fragments that could have come from any business>],
 "minimal_edit": "<the body rewritten with the smallest possible change that removes generic
                  phrasing and matches the voice rules, or null if no edit is needed>",
 "reason": "<one sentence>"}

Rules for minimal_edit: keep every fact, figure, name and commitment exactly as written.
Change only phrasing. Preserve the sign-off if present. If the text already sounds like the
founder, return sounds_like_june true, empty generic_phrases, and minimal_edit null."""


def call_llm(base, key, user_prompt):
    body = {"model": MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": user_prompt}]}
    req = urllib.request.Request(
        f"{base}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                 "User-Agent": "curl/8.4.0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.load(resp)
    text = data["choices"][0]["message"]["content"].strip()
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--standard", required=True)
    ap.add_argument("--drafts", required=True)
    ap.add_argument("--verdicts", required=True, help="verdicts from check.py (pre-tone)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    voice = []
    for line in open(args.standard, encoding="utf-8"):
        if line.startswith("- [voice-"):
            voice.append(line.strip())
    drafts = {d["id"]: d for d in json.load(open(args.drafts, encoding="utf-8"))}
    verdicts = json.load(open(args.verdicts, encoding="utf-8"))
    base, key = resolve_endpoint()

    def work(v):
        if v["verdict"] == "block" or v["type"] != "message":
            return None
        d = drafts[v["id"]]
        body = v.get("fixed_body") or d.get("body", "")
        prompt = json.dumps({"voice_rules": voice, "recipient": d.get("recipient"), "body": body},
                            ensure_ascii=False)
        try:
            r = call_llm(base, key, prompt)
            if not isinstance(r, dict):
                raise ValueError("non-object tone response")
        except Exception as e:
            r = {"sounds_like_june": True, "generic_phrases": [],
                 "minimal_edit": None, "reason": f"tone pass unavailable ({type(e).__name__}); script verdict stands"}
        print(f"tone {v['id']}: sounds_like_june={r.get('sounds_like_june')}", file=sys.stderr)
        return v["id"], r

    result = {}
    todo = [v for v in verdicts if v["verdict"] != "block" and v["type"] == "message"]
    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for item in pool.map(work, todo):
                if item:
                    result[item[0]] = item[1]
    else:
        for v in todo:
            item = work(v)
            if item:
                result[item[0]] = item[1]
    json.dump(result, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"wrote {args.out} ({len(result)} tone results, model={MODEL}, temperature=0)")


if __name__ == "__main__":
    main()