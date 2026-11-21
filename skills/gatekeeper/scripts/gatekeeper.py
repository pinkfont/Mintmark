#!/usr/bin/env python3
"""Gatekeeper skill driver. Decisions/writes happen server-side (gatekeeper.mjs)
via the Page API; this script drives that API and runs the founder-edit LLM
rule-proposal (temperature 0), which the Page runtime cannot do (no model key)."""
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
        sys.exit("gatekeeper: no LLM endpoint available in this environment")
    if not base.endswith("/v1"):
        base += "/v1"
    return base, key


def call_llm(system, user):
    base, key = resolve_endpoint()
    body = {"model": MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(f"{base}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                 "User-Agent": "curl/8.4.0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.load(resp)
    text = data["choices"][0]["message"]["content"].strip()
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text))


def api(page, path, method="GET", payload=None):
    req = urllib.request.Request(page.rstrip("/") + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else None


def get_standard(page):
    return api(page, "/api/house-standard")


def cmd_standard(a):
    d = get_standard(a.page)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(d["content"])
        print(f"saved standard v{d['version']} -> {a.out}")
    else:
        print(d["content"])


def cmd_request(a):
    payload = json.load(open(a.json, encoding="utf-8"))
    r = api(a.page, "/api/change-requests", "POST", payload)
    print(json.dumps({"id": r.get("id"), "status": r.get("status"), "gatekeeper_reason": r.get("gatekeeper_reason")}, ensure_ascii=False))


def cmd_decide(a):
    r = api(a.page, f"/api/change-requests/{a.id}/decide", "POST", {"action": a.action})
    print(json.dumps({"id": r.get("id"), "status": r.get("status"), "gatekeeper_reason": r.get("gatekeeper_reason")}, ensure_ascii=False))


# --- Founder-edit rule proposal (LLM, temperature 0) -------------------------

PROPOSE_SYSTEM = """You are the gatekeeper's rule-proposal step. A founder edited an outgoing draft.
Compare the ORIGINAL and EDITED text and propose ONE general rule, written as a House Standard
entry line, so the quality desk catches this pattern next time. Most often a removed hype/filler
phrase should be added to the voice-filler list.

You are given the current voice-filler and voice-banned lines. Return ONE JSON object, no prose:
{"action":"update"|"new"|"none", "target_entry":"<entry id>", "section":"voice",
 "proposed_line":"<full entry line>", "reason":"<one sentence>"}

Rules:
- To add a phrase to voice-filler, output the FULL updated line starting '- [voice-filler] ',
  keeping every existing phrase and appending the new one, and keeping the existing
  action=fix, effective and review_by values exactly. Grammar: '- [id] key=value | key=value'.
- Only propose a GENERAL rule (a reusable phrase or pattern), not a one-off fact about this client.
- If no general rule follows from the edit, return {"action":"none","reason":"<why>"}.
- Do not invent prices, claims or client facts. Voice rules only unless the edit clearly implies otherwise."""


def voice_lines(content):
    filler = banned = None
    for line in content.split("\n"):
        s = line.strip()
        if s.startswith("- [voice-filler]"):
            filler = s
        elif s.startswith("- [voice-banned]"):
            banned = s
    return filler, banned


def propose_rule(page, original, edited):
    std = get_standard(page)
    filler, banned = voice_lines(std["content"])
    user = json.dumps({"original": original, "edited": edited,
                       "current_voice_filler": filler, "current_voice_banned": banned}, ensure_ascii=False)
    return call_llm(PROPOSE_SYSTEM, user)


def submit_proposal(page, req_id, res, original, edited):
    payload = {
        "proposed_line": res["proposed_line"], "section": res.get("section", "voice"),
        "target_entry": res.get("target_entry", "voice-filler"),
        "evidence": f"Before: {original}\nAfter: {edited}",
        "reason": res.get("reason", "Rule learned from a founder edit"),
    }
    return api(page, f"/api/change-requests/{req_id}/propose", "POST", payload)


def cmd_propose_rule(a):
    res = propose_rule(a.page, a.original, a.edited)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if a.submit:
        out = submit_proposal(a.page, a.submit, res, a.original, a.edited)
        print(f"submitted -> request {a.submit}: {out.get('status')} — {out.get('gatekeeper_reason')}")


def cmd_process(a):
    reqs = api(a.page, "/api/change-requests")
    pending = [r for r in reqs if r.get("source") == "founder-edit" and r.get("status") == "pending"]
    if not pending:
        print("no pending founder edits")
        return
    for r in pending:
        original, edited = r.get("original_text", ""), r.get("edited_text", "")
        res = propose_rule(a.page, original, edited)
        if res.get("action") == "none" or not res.get("proposed_line"):
            print(f"request {r['id']}: no general rule — {res.get('reason')}")
            continue
        out = submit_proposal(a.page, r["id"], res, original, edited)
        print(f"request {r['id']}: {out.get('status')} — {out.get('gatekeeper_reason')}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("standard"); p.add_argument("--page", required=True); p.add_argument("--out"); p.set_defaults(fn=cmd_standard)
    p = sub.add_parser("request"); p.add_argument("--page", required=True); p.add_argument("--json", required=True); p.set_defaults(fn=cmd_request)
    p = sub.add_parser("decide"); p.add_argument("--page", required=True); p.add_argument("--id", required=True); p.add_argument("--action", required=True, choices=["approve", "deny"]); p.set_defaults(fn=cmd_decide)
    p = sub.add_parser("propose-rule"); p.add_argument("--page", required=True); p.add_argument("--original", required=True); p.add_argument("--edited", required=True); p.add_argument("--submit"); p.set_defaults(fn=cmd_propose_rule)
    p = sub.add_parser("process"); p.add_argument("--page", required=True); p.set_defaults(fn=cmd_process)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()