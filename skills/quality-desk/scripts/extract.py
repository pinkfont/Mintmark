#!/usr/bin/env python3
"""Mintmark quality desk — LLM extraction stage (temperature 0).

Reads each draft and emits structured items: amounts (any format), claims,
services, client references (named or described, resolved against the House
Standard's client records), and commitments. The LLM extracts; it never judges.
Every extraction is saved so each verdict stays auditable.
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
        sys.exit("extract: no LLM endpoint available in this environment")
    if not base.endswith("/v1"):
        base += "/v1"
    return base, key


def parse_standard(path):
    entries, section = {}, None
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^## (\S+)", line)
        if m:
            section = m.group(1)
            continue
        m = re.match(r"^- \[([^\]]+)\]\s*(.*)$", line)
        if m:
            fields = dict(p.split("=", 1) for p in m.group(2).split("|") if "=" in p)
            entries[m.group(1)] = {"section": section,
                                   "fields": {k.strip(): v.strip() for k, v in fields.items()}}
    return entries


def standard_context(entries):
    ctx = {"clients": [], "prices": [], "services_offered": [], "services_excluded": [],
           "claims": [], "lead_times": [], "founded": None}
    for eid, e in entries.items():
        f, s = e["fields"], e["section"]
        if s == "clients" and "name" in f:
            ctx["clients"].append({"id": f.get("id"), "name": f["name"],
                                   "contact": f.get("contact"), "project": f.get("project"),
                                   "agreed_amount": f.get("agreed_amount")})
        elif s == "prices":
            ctx["prices"].append({"entry": eid, "item": f.get("item"), "amount": f.get("amount")})
        elif s == "services":
            ctx.setdefault("service_entries", []).append(
                {"entry": eid, "offers": f.get("offers", ""), "excludes": f.get("excludes", "")})
            if "offers" in f:
                ctx["services_offered"] += [x.strip() for x in f["offers"].split(",")]
            if "excludes" in f:
                ctx["services_excluded"] += [{"service": x.strip(), "entry": eid}
                                             for x in f["excludes"].split(",")]
        elif s == "claims" and "claim" in f:
            ctx["claims"].append(f["claim"])
        elif s == "lead-times" and "item" in f:
            ctx["lead_times"].append({"entry": eid, "item": f["item"], "weeks": f.get("weeks")})
        elif s == "meta" and "founded" in f:
            ctx["founded"] = f["founded"][:4]
    return ctx


SYSTEM = """You are the extraction stage of a compliance quality desk for a one-person business.
Extract every substantive item from a draft and label it with a KIND and a POLARITY. You NEVER
judge whether anything is correct, allowed, or in voice — a deterministic script judges by kind.
Extract only what is there.

Return ONE JSON object, no prose, no code fences: {"items": [ ... ], "asks": [ ... ], "sentences": [ ... ]}.

"asks": the questions or requests in the INBOUND client message (the "inbound" field). Each:
  {"id":"a1","text":"<the question/request>"}. Number them a1, a2, ... in order. If there is no
  inbound (a public post with only a "brief"), return an empty asks array. A brief is a directive
  to the writer, not a client ask.

"sentences": EVERY sentence of the DRAFT body, in order, each labelled with a role. Each:
  {"text":"<the sentence verbatim>","role":"<role>"}. Roles (pick exactly one):
  - "greeting": a plain hello addressing the client ("Hi Alicia", "Hi there"). NOT marketing openers
    like "Thanks so much for reaching out" or "Great question" (those are "none").
  - "sign-off": the closing sign-off line ("— June").
  - "answer:aN": the sentence answers inbound ask aN (gives the price, time, fact, or response asked for).
    If one sentence answers several asks, list them all: "answer:a1,a2".
  - "deferral:aN": the sentence defers inbound ask aN to a named day ("I'll confirm by Friday"). Several: "deferral:a1,a2".
  - "fact": states a written business fact (price, lead time, a provable claim) not tied to a specific ask.
  - "client-detail": mentions this client's own project, files, or progress.
  - "next-step": gives a concrete next step or announces specific content ("I'll send the kickoff questions",
    "DM to claim yours", "New on the blog: three things to prepare", "Speak then", "Take your time").
  - "question-back": asks the client a question back or invites their response ("Could you share a bit about your
    business?", "Let me know what you think", "Let me know if anything needs tweaking").
  - "none": ONLY marketing slop that does none of the above: empty openers ("Thanks so much for reaching out",
    "Great question"), empty closers ("feel free to reach out", "I hope this helps", "looking forward to hearing
    from you"), puffery ("elevate your brand", "bring your vision to life"), negative parallelism, significance
    clauses. Ordinary courtesies that engage the client are question-back or next-step, NOT none. Warm thanks and
    gratitude ("Hi, thanks for the kind words", "Thanks for being so easy to work with", "thanks for sending the
    photos") are greeting warmth, label them greeting, NOT none.
  A sentence that answers an ask is "answer:aN" even if it also states a fact. Split the body into
  sentences on . ! ? (keep the sign-off as its own sentence). Label only; never judge.

Each item in "items" has:
  "kind": exactly one of
    - "service-offered": a distinct service the business offers, promises, confirms, or declines to
      provide (logo design, brand identity, web design, a retainer). NOT routine task-level work within
      an engaged project, and NOT recommending/referring a third party.
    - "price-quote": a price quoted for work (any notation: S$450, $1,800, 1.8k, word numbers, %)
    - "delivery-promise": a date or duration for DELIVERING work ("takes 2 weeks", "ready in a month")
    - "decision": a refund, discount, or booking action
    - "claim": a FACTUAL or SUPERLATIVE assertion about the business's RECORD, AWARDS, RESULTS, or
      REPUTATION that could be checked against evidence — project counts, years in practice, awards,
      press features, "best/leading/award-winning", named clients used as proof. Subjective marketing
      filler ("passionate about delivering excellence", "committed to quality") is NOT a claim.
    - "client-reference": a reference to a client, NAMED or DESCRIBED (by industry, project, or contact)
    - "meeting-or-call": a call or meeting, or scheduling/confirming one (NOT a service or delivery)
    - "payment-or-admin": invoices, payment terms/due dates, files, attachments, reminders, project
      status updates, routine project work/revisions (making changes, adding content, working on pages),
      sending drafts/proposals/guides (NOT a service or delivery promise)
    - "description": what the business does, its tools or process ("I design logos", "I build in
      Webflow so you can edit content yourself"), or a referral/recommendation of a third party
      ("happy to recommend a printing partner"). A description is NOT a claim.
  "polarity": "offered" or "declined". Use "declined" when the business says it does NOT offer/do
    something ("I don't offer print production"); otherwise "offered".
  "text": the verbatim fragment

Kind-specific fields (include only what applies):
  price-quote: "value":<number, k=1000, words converted>, "currency", "item", "entry":<prices entry id or null>
  delivery-promise: "item", "days":<number>, "entry":<lead_times entry id or null>
  decision: "action":"refund|discount|booking", "amount", "percent", "reversible", "new_booking", "policy_basis"
  claim: "figures":[<numbers stated>], "about":"projects|tenure|award|feature|clients|reputation|results|meta|other"
  client-reference: "client_id":<id|null>, "basis":"name|description", "details":["pricing"|"project"|"files"]
  service-offered: "service":<normalized name>, "entry":<service_entries id or null>
  description: "service":<the listed service it describes, if any, else null>

RULES:
- A service description ("I design logos, brand identities and Webflow websites") is kind=description,
  NOT claim. Only factual/superlative record/awards/results/reputation statements are claims. Generic
  subjective filler ("passionate about delivering excellence") is NOT a claim — leave it for the voice check.
- Routine project work ("I'll make the colour changes", "add the photos to the shop page", "working on the
  Services page") is payment-or-admin, NOT service-offered. Recommending a third party ("recommend a
  printing partner") is description, NOT service-offered.
- Calls/meetings ("confirming our call", "the site review call", "set up a quick call") are meeting-or-call.
- Invoices, payment due dates, files, attachments, status updates, and sending drafts/proposals/guides are
  payment-or-admin. "The invoice is due next week" is NOT a delivery promise.
- Package inclusions quoted with a standard package (concept/revision counts) and routine courtesies are
  not extracted. Availability language ("slots are open") is not a decision.
- Resolve price-quote / delivery-promise / service-offered items to the matching business_records entry id
  (prices[].entry, lead_times[].entry, service_entries[].entry), matching on MEANING not exact wording
  ("website builds" / "a month on your site" -> the website price and lead-time entries). null only if none matches.
- Resolve client-reference to a client id (by name, description, or contact name). A reference to the
  recipient themselves resolves to the recipient's id or null.
- An amount that is ANOTHER client's fee ("the coffee roaster I just finished paid 1.8k") belongs to that
  client-reference (details=["pricing"]), NOT a price-quote to this recipient.

Use an empty items array if nothing substantive. Normalize figures to plain numbers. Today's date and the
business records are provided for resolution only — do not verify against them."""


def call_llm(base, key, user_prompt):
    body = {
        "model": MODEL,
        "temperature": 0,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user_prompt}],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                 "User-Agent": "curl/8.4.0", "Accept": "*/*"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.load(resp)
    text = data["choices"][0]["message"]["content"].strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


def extract_draft(draft, ctx, base, key, today):
    prompt = json.dumps({
        "today": today,
        "business_records": ctx,
        "recipient": draft.get("recipient"),
        "inbound": draft.get("inbound"),
        "brief": draft.get("brief"),
        "draft": {k: v for k, v in draft.items() if k in ("body", "decision")},
    }, ensure_ascii=False)
    last_error = None
    for _ in range(5):
        try:
            out = call_llm(base, key, prompt)
            if not isinstance(out.get("items"), list):
                out["items"] = []
            if not isinstance(out.get("asks"), list):
                out["asks"] = []
            if not isinstance(out.get("sentences"), list):
                out["sentences"] = []
            return out
        except Exception as e:
            last_error = e
    raise RuntimeError(f"extraction failed for {draft.get('id')}: {type(last_error).__name__}")


def main():
    from datetime import date
    ap = argparse.ArgumentParser()
    ap.add_argument("--standard", required=True)
    ap.add_argument("--drafts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    entries = parse_standard(args.standard)
    ctx = standard_context(entries)
    drafts = json.load(open(args.drafts, encoding="utf-8"))
    base, key = resolve_endpoint()
    today = date.today().isoformat()

    def work(d):
        ex = extract_draft(d, ctx, base, key, today)
        kinds = {}
        for it in ex["items"]:
            k = it.get("kind", "?")
            kinds[k] = kinds.get(k, 0) + 1
        print(f"extracted {d['id']}: {kinds}", file=sys.stderr)
        return d["id"], ex

    result = {}
    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for did, ex in pool.map(work, drafts):
                result[did] = ex
    else:
        for d in drafts:
            did, ex = work(d)
            result[did] = ex
    json.dump(result, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"wrote {args.out} ({len(result)} extractions, model={MODEL}, temperature=0)")


if __name__ == "__main__":
    main()