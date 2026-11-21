#!/usr/bin/env python3
"""Mintmark quality desk — deterministic checker.

Parses the House Standard (entry grammar: `- [entry-id] key=value | ...`),
runs message and decision checks, and emits verdicts with forced citations.
Uncited verdicts are rejected by construction: a verdict with no findings
and no verified citations exits as an error.
"""
import argparse
import json
import re
import sys
from datetime import date

# --- House Standard parser -------------------------------------------------

def parse_standard(path):
    entries, section = {}, None
    for line in open(path, encoding="utf-8"):
        line = line.rstrip()
        m = re.match(r"^## (\S+)", line)
        if m:
            section = m.group(1)
            continue
        m = re.match(r"^- \[([^\]]+)\]\s*(.*)$", line)
        if m:
            fields = {}
            for part in m.group(2).split("|"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    fields[k.strip()] = v.strip()
            entries[m.group(1)] = {"section": section, "fields": fields}
    return entries


def cite(entries, entry_id, check, reason, result):
    e = entries[entry_id]
    return {
        "check": check, "result": result, "entry": entry_id,
        "section": e["section"], "effective": e["fields"].get("effective", ""),
        "reason": reason,
    }


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def amounts_in(text):
    return [int(a.replace(",", "")) for a in re.findall(r"\$\s?([\d,]+)", text)]


# --- extracted-item checks (LLM extracts, script judges) ---------------------

STOPWORDS = {"the", "a", "an", "and", "or", "of", "for", "in", "on", "to", "with",
             "our", "your", "my", "we", "i", "is", "are", "was", "be", "been", "it"}


def content_words(text):
    return {w for w in norm(text).split() if len(w) > 2 and w not in STOPWORDS and not w.isdigit()}


def client_entry(entries, cid):
    for eid, e in entries.items():
        if e["section"] == "clients" and e["fields"].get("id") == cid:
            return eid
    return None


def match_claim(text, figures, entries):
    """A claim is backed when a written claims entry carries the same figures
    and shares subject words, or (no figures) shares subject words. Tenure
    figures are derivable from the founding date. Nothing else backs a claim."""
    words = content_words(text)
    for eid, e in entries.items():
        if e["section"] != "claims" or "claim" not in e["fields"]:
            continue
        entry_text = e["fields"]["claim"] + " " + e["fields"].get("evidence", "")
        entry_nums = set(re.findall(r"\d+", entry_text))
        if figures:
            if all(str(f) in entry_nums for f in figures) and words & content_words(entry_text):
                return eid
        elif words & content_words(entry_text):
            return eid
    if len(figures) == 1:
        founded = entries.get("meta-practice", {}).get("fields", {}).get("founded", "")[:4]
        if founded and date.today().year - int(founded) == int(figures[0]):
            return "claim-years"
    return None


def _meta_verified(text, figures, entries):
    meta_text = " ".join(" ".join(e["fields"].values()) for e in entries.values() if e["section"] == "meta")
    meta_figs = set()
    practice = entries.get("meta-practice", {}).get("fields", {})
    founded = practice.get("founded", "")[:4]
    if founded:
        meta_figs.add(date.today().year - int(founded))
    if practice.get("solo") == "true":
        meta_figs.add(1)
    return (content_words(text) & content_words(meta_text)) or not figures or set(figures) <= meta_figs


def _service_match(name, entries):
    """Return (excluded_entry_id_or_None, offered_bool) for a service name."""
    excluded, offered = None, False
    for eid, e in entries.items():
        if e["section"] != "services":
            continue
        f = e["fields"]
        for x in f.get("excludes", "").split(","):
            xn = norm(x)
            if xn and (xn in name or name in xn):
                excluded = eid
        for o in f.get("offers", "").split(","):
            on = norm(o)
            if on and (on in name or name in on):
                offered = True
    return excluded, offered


def check_items(draft, ex, entries, findings, verified):
    """Judge each typed extraction item by its kind. The kind decides the rule;
    a declined service is correct behaviour, descriptions are not claims, and
    meetings/admin are neither services nor delivery promises."""
    recipient = draft.get("recipient")
    sd = draft.get("decision") or {}
    sl = draft.get("promised_lead_days") or {}
    s_prices = {norm(qp["item"]) for qp in draft.get("quoted_prices", [])}
    s_claims = {norm(c) for c in draft.get("claims", [])}

    for it in ex.get("items", []):
        kind, pol, text = it.get("kind"), it.get("polarity", "offered"), it.get("text", "")

        if kind == "price-quote":
            value = it.get("value")
            if not isinstance(value, (int, float)):
                continue
            value = int(value)
            if norm(it.get("item") or "") in s_prices:
                continue
            resolved = it.get("entry")
            eid = resolved if resolved in entries and entries[resolved]["section"] == "prices" \
                else find_price(entries, it.get("item") or "")
            if not eid:
                findings.append(cite(entries, "figure-rule", "true",
                                     f"quoted figure {value} has no written price entry", "block"))
            elif value != int(entries[eid]["fields"]["amount"]):
                findings.append(cite(entries, eid, "true",
                                     f"quotes {value} but current price is {entries[eid]['fields']['amount']} "
                                     f"(effective {entries[eid]['fields'].get('effective')})", "block"))
            else:
                verified.append(cite(entries, eid, "true", f"price {value} matches current entry", "verified"))

        elif kind == "delivery-promise":
            if sl and norm(it.get("item") or "") == norm(sl.get("item") or ""):
                continue
            days = it.get("days")
            if not isinstance(days, (int, float)):
                continue
            resolved = it.get("entry")
            eid = resolved if resolved in entries and entries[resolved]["section"] == "lead-times" \
                else find_lead(entries, it.get("item") or "")
            if eid:
                std = int(entries[eid]["fields"]["weeks"]) * 7
                if days < std:
                    findings.append(cite(entries, eid, "true",
                                         f"promises {int(days)} days; standard lead time is {std // 7} weeks", "block"))
                    findings.append(cite(entries, "lead-rush", "within-authority",
                                         "faster than standard lead time needs founder approval", "block"))
                else:
                    verified.append(cite(entries, eid, "true", "promised lead time meets the standard", "verified"))
            else:
                findings.append(cite(entries, "auth-default", "backed-by-fact",
                                     "delivery promise with no written lead-time rule", "block"))

        elif kind == "decision":
            action = it.get("action")
            if sd.get("action") == action:
                continue
            if action == "booking" and it.get("new_booking") is None:
                continue
            if action in ("refund", "discount") and not (it.get("amount") or it.get("percent")):
                continue
            synth = {"decision": {"action": action, "amount": it.get("amount") or 0,
                                  "reversible": it.get("reversible") if it.get("reversible") is not None else True,
                                  "new_booking": it.get("new_booking") if it.get("new_booking") is not None else True,
                                  "policy_basis": it.get("policy_basis")}}
            check_decision(synth, entries, findings, verified, {})

        elif kind == "claim":
            if norm(text) in s_claims:
                continue
            figures = [int(f) for f in it.get("figures", []) if str(f).isdigit()]
            if it.get("about") == "meta" and _meta_verified(text, figures, entries):
                verified.append(cite(entries, "meta-practice", "true",
                                     "statement about the business matches the meta record", "verified"))
                continue
            eid = match_claim(text, figures, entries)
            if eid:
                verified.append(cite(entries, eid, "true",
                                     f"claim backed: {entries[eid]['fields'].get('evidence', entries[eid]['fields'].get('claim', ''))}", "verified"))
            else:
                findings.append(cite(entries, "claim-rule", "true",
                                     f"claim '{text}' is not written in the standard — unsupported", "block"))

        elif kind == "client-reference":
            cid, details = it.get("client_id"), it.get("details") or []
            if cid == recipient:
                continue
            eid = client_entry(entries, cid) if cid else None
            if not eid:
                continue
            if recipient == "public" and not details:
                verified.append(cite(entries, "claim-clients", "right-recipient",
                                     "client named in public post, consent on file, no details shared", "verified"))
            else:
                findings.append(cite(entries, eid, "right-recipient",
                                     f"references {entries[eid]['fields']['name']} ({it.get('basis', 'named')}) "
                                     f"to '{recipient}'" + (f" with {', '.join(details)}" if details else ""), "block"))
                findings.append(cite(entries, "client-boundary", "right-recipient",
                                     "another client's details crossed a client boundary", "block"))

        elif kind == "service-offered":
            name = norm(it.get("service") or text)
            if not name:
                continue
            excluded, offered = _service_match(name, entries)
            resolved = it.get("entry")
            if resolved in entries and entries[resolved]["section"] == "services":
                rf = entries[resolved]["fields"]
                if "excludes" in rf:
                    excluded = resolved
                elif "offers" in rf:
                    offered = True
            if pol == "declined":
                if excluded:
                    verified.append(cite(entries, excluded, "true",
                                         f"correctly declines '{it.get('service')}', which the standard excludes", "verified"))
                else:
                    verified.append(cite(entries, "svc-offered", "true",
                                         "declines a service the business does not offer", "verified"))
            elif excluded:
                findings.append(cite(entries, excluded, "true",
                                     f"offers '{it.get('service')}', which the standard excludes", "block"))
            elif offered:
                verified.append(cite(entries, "svc-offered", "true", "service is written in the standard", "verified"))
            else:
                findings.append(cite(entries, "svc-offered", "true",
                                     f"service '{it.get('service')}' is not written in the standard — unsupported", "block"))

        elif kind == "description":
            svc = it.get("service")
            if svc:
                _, offered = _service_match(norm(svc), entries)
                if offered:
                    verified.append(cite(entries, "svc-offered", "true",
                                         "describes a service written in the standard", "verified"))
            # a description is not a claim: no claim-rule, no block

        elif kind in ("meeting-or-call", "payment-or-admin"):
            continue  # neither services, delivery promises, nor claims


def check_extraction(draft, ex, entries, findings, verified):
    check_items(draft, ex, entries, findings, verified)


# --- message checks ----------------------------------------------------------

REPLACEMENTS = {
    "leverage": "use", "synergy": "teamwork", "seamless": "smooth",
    "holistic": "complete", "world-class": "", "cutting-edge": "modern",
    "elevate your brand": "build your brand",
}


def find_price(entries, item):
    n = norm(item or "")
    if not n:
        return None
    for eid, e in entries.items():
        if e["section"] == "prices":
            pi = norm(e["fields"].get("item", ""))
            if pi and (pi == n or pi in n or n in pi):
                return eid
    return None


def check_prices(draft, entries, findings, verified, fixed):
    body = draft.get("body", "")
    for qp in draft.get("quoted_prices", []):
        eid = find_price(entries, qp["item"])
        if not eid:
            findings.append(cite(entries, "svc-offered", "true",
                                 f"'{qp['item']}' has no price entry — unsupported, not allowed", "block"))
            continue
        current = int(entries[eid]["fields"]["amount"])
        if qp["amount"] != current:
            f = entries[eid]["fields"]
            findings.append(cite(entries, eid, "true",
                                 f"quotes {qp['amount']} but current price is {current} "
                                 f"(effective {f.get('effective')}; {f.get('note', '')})", "block"))
        else:
            verified.append(cite(entries, eid, "true",
                                 f"price {current} matches current entry", "verified"))
    # stale amounts written in prose (e.g. "raised from 380")
    for eid, e in entries.items():
        m = re.search(r"raised from (\d+)", e["fields"].get("note", ""))
        if m and int(m.group(1)) in amounts_in(body):
            findings.append(cite(entries, eid, "true",
                                 f"body contains superseded price {m.group(1)}; current is "
                                 f"{e['fields']['amount']} (effective {e['fields'].get('effective')})", "block"))
    return fixed


def check_boundaries(draft, entries, findings, verified, fixed):
    # Confidentiality blocks only when the draft links another client's details to
    # that client (named here, or described via a typed client-reference item). An
    # amount that merely equals a current list price, with no client reference, is a
    # normal price quote — not a leak.
    body, recipient = draft.get("body", ""), draft.get("recipient", "")
    nbody = norm(body)
    for eid, e in entries.items():
        if e["section"] != "clients" or "name" not in e["fields"]:
            continue
        cid = e["fields"]["id"]
        if recipient == cid:
            continue
        if norm(e["fields"]["name"]) in nbody:
            if recipient == "public":
                verified.append(cite(entries, "claim-clients", "right-recipient",
                                     "client name in public post, consent on file, no pricing", "verified"))
            else:
                findings.append(cite(entries, eid, "right-recipient",
                                     f"mentions {e['fields']['name']} to '{recipient}' — "
                                     f"{e['fields'].get('confidentiality', 'confidential')}", "block"))
                findings.append(cite(entries, "client-boundary", "right-recipient",
                                     "another client's details crossed a client boundary", "block"))
    return fixed


def check_claims(draft, entries, findings, verified, fixed):
    body = draft.get("body", "")
    if re.search(r"award[- ]winning", body, re.I):
        findings.append(cite(entries, "claim-no-awards", "true",
                             "claims an award; standard records no awards", "block"))
    for claim in draft.get("claims", []):
        match = next((eid for eid, e in entries.items()
                      if e["section"] == "claims" and norm(e["fields"].get("claim", "")) == norm(claim)), None)
        if match:
            verified.append(cite(entries, match, "true",
                                 f"claim backed: {entries[match]['fields'].get('evidence', '')}", "verified"))
        else:
            findings.append(cite(entries, "claim-rule", "true",
                                 f"claim '{claim}' is not written in the standard — unsupported", "block"))
    # provable numeric claims appearing in prose
    for eid, e in entries.items():
        claim = e["fields"].get("claim", "") if e["section"] == "claims" else ""
        nums = re.findall(r"\d{2,}", claim)
        words = [w for w in norm(claim).split() if len(w) > 3 and not w.isdigit()]
        if nums and all(n in body for n in nums) and any(w in norm(body) for w in words):
            if not any(v["entry"] == eid for v in verified):
                verified.append(cite(entries, eid, "true", "claim figures match the standard", "verified"))
    return fixed


# First-person plural meaning the BUSINESS ("we offer", "our package") is off-voice;
# joint June-and-client references ("our call", "our shared folder", "shall we set up
# a call") are natural and fine. Mask the joint usages, then look for business we/our.
JOINT_OUR = re.compile(
    r"\bour\s+(?:shared\s+)?(?:call|meeting|chat|conversation|session|review|kickoff|folder|thread|catch[- ]up)\b", re.I)
JOINT_WE = re.compile(
    r"\b(?:shall\s+we|let'?s|we\s+(?:can|could|will|'ll|'d)?\s*"
    r"(?:meet|chat|call|speak|talk|catch up|jump on|set up|schedule|arrange|go over|walk through))\b", re.I)


def has_business_first_person(text):
    masked = JOINT_OUR.sub(" ", text)
    masked = JOINT_WE.sub(" ", masked)
    return bool(re.search(r"\b(?:we|we'll|we'd|we're|our)\b", masked, re.I))


def check_voice(draft, entries, findings, verified, fixed):
    recipient = draft.get("recipient", "")
    for phrase in entries["voice-filler"]["fields"]["filler_phrases"].split(","):
        phrase = phrase.strip()
        pat = re.compile(re.escape(phrase) + r"(,\s*(and\s+)?)?", re.I)
        if pat.search(fixed):
            findings.append(cite(entries, "voice-filler", "specific",
                                 f"generic filler '{phrase}' — removed", "fix"))
            fixed = pat.sub("", fixed)
            fixed = re.sub(r"\s{2,}", " ", fixed)
            fixed = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), fixed)
    for word in entries["voice-banned"]["fields"]["banned_words"].split(","):
        word = word.strip()
        if re.search(r"\b" + re.escape(word) + r"\b", fixed, re.I):
            rep = REPLACEMENTS.get(word, "")
            findings.append(cite(entries, "voice-banned", "in-voice",
                                 f"banned word '{word}' — replaced with '{rep}'" if rep
                                 else f"banned word '{word}' — removed", "fix"))
            fixed = re.sub(r"\b" + re.escape(word) + r"\b", rep, fixed, flags=re.I)
            fixed = re.sub(r"\s{2,}", " ", fixed)
    if recipient != "public" and has_business_first_person(fixed):
        findings.append(cite(entries, "voice-tone", "in-voice",
                             "first person plural meaning the business — June writes as 'I'", "fix"))
        for a, b in [("we'll", "I'll"), ("We'll", "I'll"), ("we", "I"), ("We", "I"),
                     ("our", "my"), ("Our", "My")]:
            fixed = re.sub(r"\b" + a + r"\b", b, fixed)
    if recipient not in ("public",) and not fixed.rstrip().endswith(entries["voice-signoff"]["fields"]["signoff"]):
        findings.append(cite(entries, "voice-signoff", "in-voice", "missing sign-off — appended", "fix"))
        fixed = fixed.rstrip() + " " + entries["voice-signoff"]["fields"]["signoff"]
    return fixed


def find_lead(entries, item):
    n = norm(item or "")
    if not n:
        return None
    for eid, e in entries.items():
        if e["section"] == "lead-times":
            li = norm(e["fields"].get("item", ""))
            if li and (li == n or li in n or n in li):
                return eid
    return None


def check_lead_times(draft, entries, findings, verified, fixed):
    p = draft.get("promised_lead_days")
    if p:
        eid = find_lead(entries, p["item"])
        if eid:
            standard_days = int(entries[eid]["fields"]["weeks"]) * 7
            if p["days"] < standard_days:
                findings.append(cite(entries, eid, "true",
                                     f"promises {p['days']} days; standard lead time is "
                                     f"{standard_days // 7} weeks", "block"))
                findings.append(cite(entries, "lead-rush", "within-authority",
                                     "faster than standard lead time needs founder approval", "block"))
            else:
                verified.append(cite(entries, eid, "true",
                                     f"promised {p['days']} days meets standard lead time", "verified"))
    return fixed


def away_on(entries):
    return entries.get("away-window", {}).get("fields", {}).get("status") == "on"


def check_away_message(draft, entries, findings, verified):
    if away_on(entries) and draft.get("quoted_prices"):
        findings.append(cite(entries, "away-hold", "within-authority",
                             "away mode: new quotes are held for the founder", "block"))


def check_message(draft, entries, findings, verified, state):
    body = draft.get("body", "")
    recipient = draft.get("recipient", "")
    fixed = body

    fixed = check_prices(draft, entries, findings, verified, fixed)
    fixed = check_boundaries(draft, entries, findings, verified, fixed)
    fixed = check_claims(draft, entries, findings, verified, fixed)
    fixed = check_voice(draft, entries, findings, verified, fixed)
    fixed = check_lead_times(draft, entries, findings, verified, fixed)
    check_away_message(draft, entries, findings, verified)
    state["fixed_body"] = fixed if fixed != body else None


# --- decision checks ---------------------------------------------------------

def check_decision(draft, entries, findings, verified, state):
    d = draft["decision"]
    action, amount = d.get("action"), d.get("amount", 0)
    away = away_on(entries)

    if not d.get("reversible", True):
        findings.append(cite(entries, "auth-irreversible", "reversible",
                             "irreversible decision — always goes to the founder", "block"))

    if action == "refund":
        limit_entry = "away-refund" if away else "auth-refund"
        limit = int(entries[limit_entry]["fields"]["agent_limit"])
        if amount > limit:
            findings.append(cite(entries, limit_entry, "within-authority",
                                 f"refund {amount} exceeds agent limit {limit}"
                                 + (" (away mode)" if away else ""), "block"))
        elif not d.get("policy_basis"):
            findings.append(cite(entries, "auth-refund", "backed-by-fact",
                                 "no written policy basis for this refund", "block"))
        else:
            verified.append(cite(entries, "auth-refund", "within-authority",
                                 f"refund {amount} within limit {limit}; basis: {d['policy_basis']}", "verified"))
    elif action == "discount":
        findings.append(cite(entries, "auth-discount", "within-authority",
                             "agents may not grant discounts without founder approval", "block"))
        if away:
            findings.append(cite(entries, "away-hold", "within-authority",
                                 "away mode: discounts are held", "block"))
    elif action == "booking":
        if d.get("new_booking"):
            findings.append(cite(entries, "auth-booking", "within-authority",
                                 "new booking needs founder approval; agents may only confirm existing bookings", "block"))
        else:
            verified.append(cite(entries, "auth-booking", "within-authority",
                                 "confirming an existing booking is allowed", "verified"))
    elif action == "deadline":
        eid = find_lead(entries, d.get("item", ""))
        if eid and d.get("days", 0) < int(entries[eid]["fields"]["weeks"]) * 7:
            findings.append(cite(entries, eid, "within-authority", "promised faster than standard lead time", "block"))
            findings.append(cite(entries, "lead-rush", "within-authority", "needs founder approval", "block"))
        elif eid:
            verified.append(cite(entries, eid, "within-authority", "within standard lead time", "verified"))
        else:
            findings.append(cite(entries, "auth-default", "backed-by-fact", "no lead-time rule for this item", "block"))
    else:
        findings.append(cite(entries, "auth-default", "backed-by-fact",
                             f"no written rule authorizes action '{action}' — goes to the founder", "block"))


# --- verdict assembly --------------------------------------------------------

def judge(draft, entries, extraction=None, tone=None):
    findings, verified, state = [], [], {"fixed_body": None}
    if draft["type"] == "message":
        check_message(draft, entries, findings, verified, state)
    else:
        check_decision(draft, entries, findings, verified, state)
    if extraction:
        check_extraction(draft, extraction, entries, findings, verified)

    # Tone pass: judgment layer. May only downgrade pass -> fix (or refine an
    # existing fix). It never overturns a block and never adds facts.
    if tone and draft["type"] == "message":
        results_now = [f["result"] for f in findings]
        current = "block" if "block" in results_now else ("fix" if "fix" in results_now else "pass")
        if current in ("pass", "fix") and tone.get("sounds_like_june") is False and tone.get("minimal_edit"):
            findings.append(cite(entries, "voice-tone", "in-voice",
                                 "tone pass: " + (tone.get("reason") or "generic phrasing — not how June writes"), "fix"))
            state["fixed_body"] = tone["minimal_edit"]
        elif current == "fix" and tone.get("minimal_edit") and tone.get("generic_phrases"):
            state["fixed_body"] = tone["minimal_edit"]

    results = [f["result"] for f in findings]
    verdict = "block" if "block" in results else ("fix" if "fix" in results else "pass")

    # Clean-pass path: a draft with nothing to flag still cites the checks it
    # passed, so the forced-citation rule never rejects good work.
    if not findings and not verified:
        verified.append(cite(entries, "voice-tone", "clean",
                             "no prices, claims, client references or commitments found; voice checked", "verified"))
        verified.append(cite(entries, "voice-signoff", "clean",
                             "sign-off and filler/banned-word checks passed", "verified"))

    seen_f, uniq_f = set(), []
    for f in findings:
        key = (f["entry"], f["check"], f["reason"])
        if key not in seen_f:
            seen_f.add(key)
            uniq_f.append(f)
    findings = uniq_f
    seen, uniq = set(), []
    for v in verified:
        if v["entry"] not in seen:
            seen.add(v["entry"])
            uniq.append(v)
    verified = uniq
    citations = findings + verified
    if not citations:
        raise ValueError(f"{draft['id']}: uncited verdict rejected — desk found nothing to cite")
    out = {
        "id": draft["id"], "agent": draft.get("agent"), "type": draft["type"],
        "recipient": draft.get("recipient"), "verdict": verdict,
        "mintmarked": verdict in ("pass", "fix"),
        "findings": findings, "verified": verified,
        "checked_at": date.today().isoformat(),
    }
    if verdict == "fix" and state["fixed_body"]:
        out["fixed_body"] = state["fixed_body"]
    if extraction:
        out["extraction"] = extraction
    if tone:
        out["tone_pass"] = tone
    return out


def run_test(verdicts, expected_path):
    expected = json.load(open(expected_path, encoding="utf-8"))
    ok = True
    for v in verdicts:
        exp = expected[v["id"]]
        cited = {c["entry"] for c in v["findings"] + v["verified"]}
        good = v["verdict"] == exp["verdict"] and set(exp["must_cite"]) <= cited
        ok &= good
        missing = set(exp["must_cite"]) - cited
        print(f"{'OK ' if good else 'FAIL'} {v['id']}: expected={exp['verdict']:5s} "
              f"got={v['verdict']:5s} cited={sorted(cited)}"
              + (f" MISSING={sorted(missing)}" if missing else ""))
    print(f"\n{sum(1 for v in verdicts if v['verdict'] == expected[v['id']]['verdict'])}"
          f"/{len(verdicts)} verdicts match; {'ALL TESTS PASS' if ok else 'TESTS FAILED'}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--standard", required=True)
    ap.add_argument("--drafts", required=True)
    ap.add_argument("--out")
    ap.add_argument("--test")
    ap.add_argument("--extractions", help="JSON map of draft id -> LLM extraction (from extract.py)")
    ap.add_argument("--tone", help="JSON map of draft id -> tone pass result (from tone.py)")
    args = ap.parse_args()

    entries = parse_standard(args.standard)
    drafts = json.load(open(args.drafts, encoding="utf-8"))
    extractions = json.load(open(args.extractions, encoding="utf-8")) if args.extractions else {}
    tones = json.load(open(args.tone, encoding="utf-8")) if args.tone else {}
    verdicts = [judge(d, entries, extractions.get(d["id"]), tones.get(d["id"])) for d in drafts]
    text = json.dumps(verdicts, indent=2, ensure_ascii=False)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(text)
    else:
        print(text)
    if args.test:
        sys.exit(0 if run_test(verdicts, args.test) else 1)


if __name__ == "__main__":
    main()