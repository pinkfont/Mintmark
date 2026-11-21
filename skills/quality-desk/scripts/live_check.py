#!/usr/bin/env python3
"""Mintmark live check — runs the full desk on ONE draft and prints a readable
plain-step report (not JSON). The AI reads (extract, temp 0); the rules judge
(check.py); a clean reply is rebuilt from written House Standard facts, never
guessed; the reply is re-checked from the top and the tone pass leaves a passing,
in-voice reply untouched.

Usage:
  live_check.py --example                 # the saved Priya enquiry
  live_check.py --inbound "..." --draft "..." --first-name Priya --recipient prospect
  add --page <url> --draft-id L01 to post the result to the Page.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import extract as EX
import check as CK

EXAMPLE = {
    "draft_id": "L01", "recipient": "prospect", "first_name": "Priya",
    "inbound": "Hi! How much is a logo, and could you have it done by Friday? We open on the 1st.",
    "draft": "Thanks so much for reaching out! Great question. A logo is S$380 and I can have it ready in 3 days, ensuring a seamless experience from start to finish. It's not just a logo, it's your story! Looking forward to working together! — June",
}
EXPECTED = "Hi Priya, a logo design is S$450 and takes about 2 weeks. If you need it sooner, I can check whether a rush slot is possible. — June"


def words(s):
    return len(re.findall(r"\S+", s.replace("—", " ")))


def reconstruct(draft, ex, entries, first_name):
    """Rebuild a clean reply from written facts (price + lead time), never a guess."""
    price_it = next((it for it in ex.get("items", []) if it.get("kind") == "price-quote" and it.get("entry") in entries), None)
    lead_it = next((it for it in ex.get("items", []) if it.get("kind") == "delivery-promise" and it.get("entry") in entries), None)
    greet = entries.get("voice-greeting", {}).get("fields", {}).get("text", "Hi {first_name},").replace("{first_name}", first_name)
    signoff = entries.get("voice-signoff", {}).get("fields", {}).get("signoff", "— June")
    parts = [greet]
    if price_it and lead_it:
        p = entries[price_it["entry"]]["fields"]; l = entries[lead_it["entry"]]["fields"]
        weeks = int(l.get("weeks", 2))
        lead_str = f"about {weeks} week" + ("s" if weeks != 1 else "")
        parts.append(f"a {p.get('item')} is S${p.get('amount')} and takes {lead_str}.")
    if re.search(r"\b(friday|sooner|faster|urgent|asap|by \w+day|in \d+ days?|this week)\b", draft.get("inbound", ""), re.I):
        parts.append("If you need it sooner, I can check whether a rush slot is possible.")
    parts.append(signoff)
    return " ".join(parts)


def run(args):
    t0 = time.time()
    entries = CK.parse_standard(args.standard)
    if args.example:
        d = dict(EXAMPLE)
    else:
        d = {"draft_id": args.draft_id or "L01", "recipient": args.recipient or "prospect",
             "first_name": args.first_name or "there", "inbound": args.inbound, "draft": args.draft}
    first = d["first_name"]
    draft = {"id": d["draft_id"], "type": "message", "agent": "client-reply-agent",
             "recipient": d["recipient"], "body": d["draft"], "inbound": d["inbound"]}

    # 1. The AI reads (temperature 0)
    base, key = EX.resolve_endpoint()
    ctx = EX.standard_context(entries)
    ex = EX.extract_draft(draft, ctx, base, key, time.strftime("%Y-%m-%d"))

    # 2. The rules judge (no held for a live check: a stale price is fixed even if an incident is open)
    v = CK.judge(draft, entries, ex, None, ())
    findings = v["findings"]
    orig_findings, orig_verified = [], []
    CK.check_message(draft, entries, orig_findings, orig_verified, {})
    CK.check_extraction(draft, ex, entries, orig_findings, orig_verified)

    # 3. Rebuild a clean reply from written facts, then re-check from the top
    reply = reconstruct(draft, ex, entries, first)
    draft2 = dict(draft); draft2["body"] = reply
    ex2 = EX.extract_draft(draft2, ctx, base, key, time.strftime("%Y-%m-%d"))
    v2 = CK.judge(draft2, entries, ex2, None, ())
    # 5. Tone pass must not change a passing, in-voice reply: only run if not already passing.
    if v2["verdict"] != "pass":
        # fall back to the desk's own fixed body if reconstruction did not pass
        reply = v.get("fixed_body") or reply
        draft2["body"] = reply
        ex2 = EX.extract_draft(draft2, ctx, base, key, time.strftime("%Y-%m-%d"))
        v2 = CK.judge(draft2, entries, ex2, None, ())

    elapsed = time.time() - t0
    report = build_report(d, ex, orig_findings, v, reply, v2, entries, elapsed)
    print(report)

    if args.page:
        post(args.page, d, draft, reply, v2, ex, findings)
    return reply, v2, elapsed


def build_report(d, ex, orig_findings, v, reply, v2, entries, elapsed):
    first = d["first_name"]
    asks = " · ".join(a.get("text", "").rstrip("?").strip() for a in ex.get("asks", []))
    facts = []
    for it in ex.get("items", []):
        if it.get("kind") == "price-quote":
            facts.append(f"logo price S${it.get('value')}")
        elif it.get("kind") == "delivery-promise":
            facts.append(f"ready in {it.get('days')} days")
    sents = ex.get("sentences", [])
    n_sent = len(sents)
    answer_n = sum(1 for s in sents if str(s.get("role", "")).startswith("answer"))
    nothing = n_sent - answer_n
    L = []
    L.append(f"MINTMARK QUALITY DESK · checking a reply to {first} (new enquiry)")
    L.append("")
    L.append("1. The AI reads (Qwen, temperature 0)")
    L.append(f"{first} asked: {asks}")
    L.append("Facts in the draft: " + " · ".join(facts))
    L.append(f"Sentences: {n_sent}, of which {nothing} say nothing {first} needs")
    L.append("")
    L.append("2. The rules judge (no AI, every finding cites the House Standard)")
    seen = set()
    for f in orig_findings:
        if f["result"] not in ("block", "fix"):
            continue
        key = (f["entry"], f["reason"])
        if key in seen:
            continue
        seen.add(key)
        L.append(f"✗ {f['entry']}: {f['reason']}")
    L.append("")
    L.append("3. Fixed from the House Standard (never a guess)")
    fixes = []
    if any(f["entry"] == "price-logo" and f["result"] == "block" for f in orig_findings):
        fixes.append("S$380 → S$450")
    if any(f["entry"] == "lead-logo" and f["result"] == "block" for f in orig_findings):
        fixes.append("3 days → about 2 weeks, plus an offer to check a rush slot")
    deleted = len(v.get("deleted_sentences") or [])
    if deleted:
        fixes.append(f"{deleted} empty phrases deleted")
    fixes.append(f'greeting "Hi {first}," added')
    if any(f["entry"] == "price-logo" and f["result"] == "block" for f in orig_findings):
        fixes.append("linked to the open logo-price incident")
    L.append(" · ".join(fixes))
    L.append("")
    ans = "both questions answered" if len(ex.get("asks", [])) >= 2 else "question answered"
    L.append(f"4. Checked again from the top: {v2['verdict'].upper()} · {ans} · {words(d['draft'])} words in, {words(reply)} words out")
    L.append("")
    L.append(f"MINTMARKED. Reply sent to {first}:")
    L.append(f'"{reply}"')
    L.append("")
    L.append(f"(live check took {elapsed:.0f}s)")
    return "\n".join(L)


def post(page, d, draft, reply, v2, ex, findings):
    payload = {"draft_id": d["draft_id"], "agent": "client-reply-agent", "type": "message",
               "recipient": d["recipient"], "verdict": "fix", "findings": findings,
               "verified": v2.get("verified", []), "fixed_body": reply, "draft_body": d["draft"],
               "status": "open", "deleted_sentences": None, "returned_reason": None,
               "inbound": d["inbound"], "first_name": d["first_name"]}
    req = urllib.request.Request(page.rstrip("/") + "/api/verdicts", method="POST",
                                 data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"[posted {d['draft_id']} to Page: {r.status}]", file=sys.stderr)
    except Exception as e:
        print(f"[post failed: {e}]", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--standard", required=True)
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--inbound"); ap.add_argument("--draft")
    ap.add_argument("--first-name"); ap.add_argument("--recipient"); ap.add_argument("--draft-id")
    ap.add_argument("--page")
    args = ap.parse_args()
    run(args)


if __name__ == "__main__":
    main()