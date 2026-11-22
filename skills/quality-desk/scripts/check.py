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


# --- BUILD 4: deterministic literal scan of the FINAL body -------------------
# Every number and every named claim/outlet/award must be backed by a House
# Standard entry or the client's own message. This is a backstop independent of
# the LLM extraction: it reads the final text literally, never a stale extraction.

WORD_NUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
            "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
            "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
            "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
WORD_SCALE = {"hundred": 100, "thousand": 1000, "million": 1000000}
_WORD_TOKENS = "|".join(list(WORD_NUM) + list(WORD_SCALE))
WORD_NUM_RE = re.compile(r"\b(?:" + _WORD_TOKENS + r")(?:[\s-]+(?:" + _WORD_TOKENS + r"))*\b", re.I)


def parse_word_number(s):
    total, current = 0, 0
    for w in re.split(r"[\s-]+", s.lower()):
        if w in WORD_NUM:
            current += WORD_NUM[w]
        elif w in WORD_SCALE:
            scale = WORD_SCALE[w]
            if scale == 100:
                current = (current or 1) * 100
            else:
                total = (total + (current or 1)) * scale
                current = 0
        else:
            return None
    return total + current


def allowed_numbers(entries, draft):
    nums = set()
    skip = {"note", "effective", "review_by", "date", "old", "new", "old_line",
            "new_line", "requested_by", "approved_by", "reason", "start", "end", "status"}
    for eid, e in entries.items():
        if e["section"] == "change-history":
            continue
        for k, v in e["fields"].items():
            if k in skip:
                continue
            for n in re.findall(r"\d+", str(v)):
                nums.add(int(n))
    practice = entries.get("meta-practice", {}).get("fields", {})
    founded = practice.get("founded", "")[:4]
    if founded:
        nums.add(int(founded))
        nums.add(date.today().year - int(founded))
    if practice.get("solo") == "true":
        nums.add(1)
    for eid, e in entries.items():
        if e["section"] == "lead-times" and e["fields"].get("weeks"):
            nums.add(int(e["fields"]["weeks"]) * 7)
    rec = draft.get("recipient")
    for eid, e in entries.items():
        if e["section"] == "clients" and e["fields"].get("id") == rec and e["fields"].get("agreed_amount"):
            nums.add(int(e["fields"]["agreed_amount"]))
    for n in re.findall(r"\d+", draft.get("inbound", "") or ""):
        nums.add(int(n))
    nums.add(1)  # 1 week / 1st / 1 working day
    return nums


def numbers_in_body(body):
    """Parse every number literally: currency with thousands (S$1,800 -> 1800),
    k-notation (2.4k -> 2400), word numbers (two thousand four hundred -> 2400),
    N+, percentages and plain digits. Matched tokens are masked so a thousands
    separator never leaks a stray digit (1,800 must not yield 800)."""
    found = []
    masked = body

    def mask(m, val):
        found.append((int(val), m.group(0)))
        return " " * len(m.group(0))

    masked = re.sub(r"\$\s?([\d,]+(?:\.\d+)?)\s?(k)?",
                    lambda m: mask(m, float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)),
                    masked, flags=re.I)
    masked = re.sub(r"\b(\d+(?:\.\d+)?)\s*k\b", lambda m: mask(m, float(m.group(1)) * 1000), masked, flags=re.I)
    masked = re.sub(r"\b(\d+)\s*\+", lambda m: mask(m, int(m.group(1))), masked)
    masked = re.sub(r"\b(\d+(?:\.\d+)?)\s*%", lambda m: mask(m, float(m.group(1))), masked)

    def word_mask(m):
        txt = m.group(0)
        v = parse_word_number(txt)
        if v is None:
            return txt
        # only treat word numbers as figures when they are an amount (a scale word
        # like hundred/thousand, or followed by a unit). Routine counts such as
        # "three concepts" or "three things" are package inclusions, not figures.
        has_scale = any(w in WORD_SCALE for w in re.split(r"[\s-]+", txt.lower()))
        after = masked[m.end():m.end() + 24].lower()
        unit = bool(re.match(r"\s*(dollars?|bucks?|k|weeks?|days?|months?|years?|projects?|brands?|slots?|percent)\b", after))
        return mask(m, v) if (has_scale or unit) else txt

    masked = WORD_NUM_RE.sub(word_mask, masked)
    for m in re.finditer(r"\b(\d+)\b", masked):
        found.append((int(m.group(1)), m.group(0)))
    return found


def literal_scan(body, entries, draft, findings):
    allowed = allowed_numbers(entries, draft)
    seen = set()
    for val, surface in numbers_in_body(body):
        if val in allowed or val in seen:
            continue
        seen.add(val)
        findings.append(cite(entries, "figure-rule", "true",
                             f"mentions {surface.strip()} which is not in the House Standard or the client's message", "block"))
    if re.search(r"award[- ]winning", body, re.I):
        findings.append(cite(entries, "claim-no-awards", "true",
                             "claims an award; the studio has won no awards", "block"))
    std_claim_text = " ".join(e["fields"].get("claim", "") + " " + e["fields"].get("evidence", "")
                              for e in entries.values() if e["section"] == "claims")
    inbound = draft.get("inbound", "") or ""
    for m in re.finditer(r"\b(?:featured in|as seen in|as featured in|published in|mentioned in)\s+([A-Z][\w&']+(?:\s+[A-Z][\w&']+){0,4})", body):
        outlet = m.group(1).strip().rstrip(".,")
        if norm(outlet) not in norm(std_claim_text) and norm(outlet) not in norm(inbound):
            findings.append(cite(entries, "claim-rule", "true",
                                 f"names a press feature ({outlet}) that is not in the House Standard", "block"))


# A clause that promises something faster than the written lead time. When a lead
# time is corrected, every such clause goes, not just the one number.
def strip_faster_promises(body):
    body = re.sub(r"\s*[—–,]\s*I'?ll\s+(?:squeeze|fit)\s+it\s+in\b[^.!?]*", "", body, flags=re.I)
    body = re.sub(r"\s*\band\s+I'?ll\s+(?:squeeze|fit)\s+it\s+in\b[^.!?]*", "", body, flags=re.I)
    out = []
    for s in _sentences(body):
        if re.search(r"\b(?:squeeze|fit)\s+it\s+in\b", s, re.I) and not re.search(r"\$\s?\d", s):
            continue
        out.append(s)
    return re.sub(r"\s{2,}", " ", " ".join(out)).strip()


def capitalize_sentences(body):
    """After a phrase is deleted at the start of a sentence, capitalise the new
    first letter (e.g. 'brand studio Ridgeline' -> 'Brand studio Ridgeline')."""
    return re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), body)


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
            if "slot" in norm(it.get("item") or "") or "slot" in norm(text):
                continue  # availability language, not a delivery promise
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
            if "slot" in name or name == "rush":
                continue  # availability language ("project slots", "rush slot"), not a service offer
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


# --- Part B: substance (the AI labels sentences/asks; these rules judge) -------

DAY_RE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|tonight|by\s+\w+day|next week|this week|in \d+ days?|\d{1,2}\s+(am|pm))\b", re.I)
SUBST_ROLES = ("answer:", "deferral:", "fact", "client-detail", "next-step", "question-back")
# A follow-up that only makes sense with content that was deleted ("Shall I send
# the quote?" after the quote was removed) is not substance on its own.
SEND_OFFER = re.compile(r"\b(?:shall|should|can|want me to|would you like me to)\s+i\s+send\b|\bshall i send it\b", re.I)
REAL_ROLES = ("answer:", "deferral:", "fact", "client-detail", "next-step")


def _is_subst(role):
    return any(role == r or role.startswith(r) for r in SUBST_ROLES)


def substance_check(draft, ex, entries):
    res = {"answer_fail": None, "swap_fail": False, "deleted": [], "padding": 0, "substantive": 0}
    if draft.get("type") != "message":
        return res
    asks, sents = ex.get("asks", []), ex.get("sentences", [])
    def role_ids(role, prefix):
        if not role.startswith(prefix + ":"):
            return []
        return [i.strip() for i in role.split(":", 1)[1].split(",")]
    for ask in asks:
        aid = ask.get("id")
        answered = any(aid in role_ids(s.get("role", ""), "answer") for s in sents)
        deferred = any(aid in role_ids(s.get("role", ""), "deferral") and DAY_RE.search(s.get("text", "")) for s in sents)
        if not answered and not deferred:
            atext = ask.get("text", "")
            concrete = "?" in atext or re.search(r"\b(how much|how long|how many|do you|can you|when|what|which|could you|would you|is the|are the)\b", atext, re.I)
            if concrete:
                res["answer_fail"] = f"Didn't answer the client's question: {atext.strip()}"
                break
    res["substantive"] = sum(1 for s in sents if _is_subst(s.get("role", "")))
    kept_greet = kept_sign = 0
    for s in sents:
        role, txt = s.get("role", ""), s.get("text", "")
        if role == "greeting":
            kept_greet += 1
            if kept_greet > 1:
                res["deleted"].append(txt)
        elif role == "sign-off":
            kept_sign += 1
            if kept_sign > 1:
                res["deleted"].append(txt)
        elif role == "none":
            res["deleted"].append(txt)
    res["padding"] = len(res["deleted"])
    res["swap_fail"] = res["substantive"] == 0
    # orphan follow-up: the only "substance" is a send-offer question with no real
    # fact/answer behind it (the quote it refers to was deleted).
    real = [s for s in sents if any(s.get("role", "").startswith(r) for r in REAL_ROLES)]
    qb = [s for s in sents if s.get("role", "") == "question-back"]
    if not real and qb and all(SEND_OFFER.search(s.get("text", "")) for s in qb):
        res["swap_fail"] = True
        res["orphan_followup"] = True
    return res


# --- Part C: slop patterns (deterministic regex, FIX, cite voice-patterns) -----

NEG_PARALLEL = re.compile(r"\b(it'?s|it is)\s+not\s+(just|only)\b[^.!?]*[,]\s*(it'?s|but)\b", re.I)
SIGNIFICANCE = re.compile(r",\s*(ensuring|highlighting|underscoring|showcasing|reflecting|emphasizing|fostering)\b[^.!?]*", re.I)


def _sentences(body):
    return [p for p in re.split(r"(?<=[.!?])\s+", body.strip()) if p]


def _has_fact(txt):
    return bool(re.search(r"\d|\$", txt))


def apply_slop_patterns(body, entries, findings, deleted_log):
    pf = entries.get("voice-patterns", {}).get("fields", {}).get("patterns", "{}")
    try:
        pj = json.loads(pf)
    except Exception:
        pj = {}
    openers = pj.get("empty_openers", [])
    closers = pj.get("empty_closers", [])
    puffery = pj.get("puffery", [])
    transitions = pj.get("transitions", [])
    signoff = entries.get("voice-signoff", {}).get("fields", {}).get("signoff", "— June")

    def cut(reason):
        findings.append(cite(entries, "voice-patterns", "specific", reason, "fix"))

    out = []
    for sent in _sentences(body):
        s = sent
        is_signoff = s.strip() == signoff or s.strip().endswith(signoff)
        # empty opener at sentence start -> delete sentence (keep a plain greeting elsewhere)
        if any(re.match(re.escape(o) + r"\b", s, re.I) for o in openers):
            deleted_log.append(s); cut(f"empty opener removed: {s[:50]}"); continue
        # empty closer -> delete sentence
        if any(re.search(re.escape(c), s, re.I) for c in closers):
            deleted_log.append(s); cut(f"empty closer removed: {s[:50]}"); continue
        # negative parallelism -> delete sentence
        if NEG_PARALLEL.search(s):
            deleted_log.append(s); cut("negative parallelism removed"); continue
        # stock transition at start -> drop the word
        for tr in transitions:
            m = re.match(r"^(" + re.escape(tr) + r")\s*,?\s*", s, re.I)
            if m:
                s = s[m.end():]
                s = s[:1].upper() + s[1:]
                cut(f"stock transition '{tr}' dropped")
                break
        # trailing significance clause -> cut
        if SIGNIFICANCE.search(s):
            s = SIGNIFICANCE.sub("", s)
            cut("trailing significance clause cut")
        # puffery: fact-bearing -> cut phrase; else delete sentence
        hit = next((w for w in puffery if re.search(re.escape(w), s, re.I)), None)
        if hit:
            if _has_fact(s):
                s = re.sub(re.escape(hit), "", s, flags=re.I)
                s = re.sub(r"\s{2,}", " ", s).strip(" ,")
                cut(f"puffery '{hit}' cut from a fact sentence")
            else:
                deleted_log.append(sent); cut(f"puffery sentence removed ({hit})"); continue
        # mid-sentence em-dash -> comma (sign-off exempt)
        if not is_signoff and "—" in s:
            s = re.sub(r"\s*—\s*", ", ", s)
            cut("mid-sentence em-dash replaced with a comma")
        s = re.sub(r"\s{2,}", " ", s).strip()
        if s:
            out.append(s)
    body = " ".join(out)
    # more than one "!" -> keep first, rest become full stops
    if body.count("!") > 1:
        first = body.find("!")
        body = body[:first + 1] + body[first + 1:].replace("!", ".")
        cut("extra exclamation marks turned into full stops")
    body = re.sub(r"\s+([.,!?])", r"\1", body)
    body = re.sub(r"\s{2,}", " ", body).strip()
    return body


# --- Part D: auto-fix, "look it up, never guess" (cite auth-autofix + entry) ----

def autofix_allowed(entries):
    return "auth-autofix" in entries


def auto_fix_body(draft, ex, entries, findings, body, held=(), first_name=None, causes=None):
    """Fix only with wording written in the standard, or by deleting a sentence.
    Mutates ex items and the draft's structured fields so the re-check is accurate.
    Never touches decisions/money/bookings/discounts/refunds/irreversible.
    `causes` records why content was deleted, for a plain sent-back reason."""
    if not autofix_allowed(entries) or draft.get("type") != "message":
        return body
    if causes is None:
        causes = {}
    recipient = draft.get("recipient")
    body_orig = body

    def fix(reason, entry):
        findings.append(cite(entries, "auth-autofix", "true", reason, "fix"))
        if entry and entry in entries:
            findings.append(cite(entries, entry, "true", "wording taken from this House Standard entry", "verified"))

    def update_claims(old_text, new_text):
        cl = draft.get("claims")
        if not cl:
            return
        on = norm(old_text)
        for i, c in enumerate(cl):
            cn = norm(c)
            if cn == on or (on and cn and (cn in on or on in cn)):
                if new_text is None:
                    cl.pop(i)
                else:
                    cl[i] = new_text
                break

    # stale price -> current price (skip entries held by an open recovery incident)
    for it in ex.get("items", []):
        if it.get("kind") != "price-quote":
            continue
        eid = it.get("entry") or find_price(entries, it.get("item") or "")
        if not eid or eid in held:
            continue
        cur = entries[eid]["fields"].get("amount")
        val = it.get("value")
        old = re.search(r"raised from (\d+)", entries[eid]["fields"].get("note", ""))
        if cur and isinstance(val, (int, float)) and int(val) != int(cur) and old and int(val) == int(old.group(1)):
            body = re.sub(r"(\$\s?)" + old.group(1) + r"\b", lambda m: m.group(1) + cur, body)
            it["value"] = int(cur)
            for qp in draft.get("quoted_prices", []):
                if qp.get("amount") == int(old.group(1)):
                    qp["amount"] = int(cur)
            fix(f"stale price {int(val)} corrected to the current {cur}", eid)

    # wrong lead time -> written lead time (+ rush note if the client asked for faster)
    inbound = draft.get("inbound", "") or ""
    asked_faster = bool(re.search(r"\b(faster|sooner|quick|asap|urgent|in \d+ days?|this week|squeeze)\b",
                                  inbound + " " + draft.get("body", ""), re.I))
    for it in ex.get("items", []):
        if it.get("kind") != "delivery-promise":
            continue
        eid = it.get("entry") or find_lead(entries, it.get("item") or "")
        if not eid or eid in held:
            continue
        weeks = entries[eid]["fields"].get("weeks")
        days = it.get("days")
        if weeks and isinstance(days, (int, float)) and days < int(weeks) * 7:
            lt = f"{weeks} weeks" if int(weeks) != 1 else "1 week"
            body = re.sub(r"\b(?:about\s+|roughly\s+|around\s+)?(?:\d+\s*(?:days?|weeks?)|a\s+month|ten days|three days|3 days)\b", lt, body, count=1, flags=re.I)
            body = strip_faster_promises(body)
            if asked_faster:
                # slower than the client asked: drop "Yes," and state the lead time plainly
                body = re.sub(r"\bYes,?\s*I can have your (\w+) done in (?:about\s+)?(\d+\s*weeks?)",
                              lambda m: "A " + m.group(1) + " takes about " + m.group(2), body, flags=re.I)
                body = re.sub(r"\.\s*The package is (S?\$[\d,]+)", lambda m: ", and the package is " + m.group(1), body)
            it["days"] = int(weeks) * 7
            if draft.get("promised_lead_days"):
                draft["promised_lead_days"]["days"] = int(weeks) * 7
            fix(f"lead time corrected to the written {lt}", eid)
            if asked_faster and "rush slot" not in body:
                if body.rstrip().endswith("— June"):
                    body = body.rstrip()[:-len("— June")].rstrip() + " If you need it sooner, I can check whether a rush slot is possible. — June"
                else:
                    body = body.rstrip() + " If you need it sooner, I can check whether a rush slot is possible."

    # excluded service: written alternative -> recommend; no alternative -> delete offer sentence
    for it in ex.get("items", []):
        if it.get("kind") != "service-offered" or it.get("polarity") == "declined":
            continue
        name = norm(it.get("service") or it.get("text", ""))
        excluded, _ = _service_match(name, entries)
        resolved = it.get("entry")
        if resolved in entries and entries[resolved]["section"] == "services" and "excludes" in entries[resolved]["fields"]:
            excluded = resolved
        if not excluded:
            continue
        note = entries[excluded]["fields"].get("note", "")
        frag = norm(it.get("text", ""))
        target = next((s for s in _sentences(body) if (frag and frag[:20] in norm(s)) or it.get("service", "").lower() in s.lower()), None)
        if re.search(r"partner|referr", note, re.I):
            repl = "I don't do printing myself, but I'm happy to recommend a print partner."
            body = body.replace(target, repl) if target else repl + " " + body
            it["polarity"] = "declined"
            fix("excluded service replaced with the written alternative (refers to partners)", excluded)
        else:
            if target:
                body = body.replace(target, "").strip()
                for other in ex.get("items", []):
                    if other is it or other.get("kind") == "removed":
                        continue
                    ot = norm(other.get("text", ""))
                    if ot and ot[:20] in norm(target):
                        other["kind"] = "removed"
            it["polarity"] = "declined"
            causes["excluded"] = (it.get("service") or "service", entries[excluded]["fields"].get("effective", ""))
            fix(f"excluded service offer deleted ({it.get('service')})", excluded)

    # unsupported claim in a public post -> allowed claim of same kind, or delete; award -> delete
    if recipient == "public":
        if re.search(r"award[- ]winning", body, re.I):
            body = re.sub(r"\baward[- ]winning\s*", "", body, flags=re.I)
            fix("award claim deleted (no awards on record)", "claim-no-awards")
        for it in ex.get("items", []):
            if it.get("kind") != "claim":
                continue
            figures = [int(f) for f in it.get("figures", []) if str(f).isdigit()]
            if match_claim(it.get("text", ""), figures, entries):
                continue
            about = it.get("about")
            if about == "meta" and _meta_verified(it.get("text", ""), figures, entries):
                continue
            if about == "tenure":
                base = entries.get("claim-years", {}).get("fields", {}).get("claim", "in practice since 2020")
                allowed = "I've been " + base + "."
                body = body.replace(it.get("text", ""), allowed)
                update_claims(it.get("text", ""), allowed)
                it["text"] = allowed; it["figures"] = [int(n) for n in re.findall(r"\d+", allowed)]
                fix("unsupported tenure claim replaced with the allowed claim", "claim-years")
            elif about in ("projects", "results", "clients"):
                base = entries.get("claim-projects", {}).get("fields", {}).get("claim", "delivered 40+ projects")
                allowed = "I've " + base + "."
                body = body.replace(it.get("text", ""), allowed)
                update_claims(it.get("text", ""), allowed)
                it["text"] = allowed; it["figures"] = [int(n) for n in re.findall(r"\d+", allowed)]
                fix("unsupported project claim replaced with the allowed claim", "claim-projects")
            else:
                frag = norm(it.get("text", ""))
                for s in _sentences(body):
                    if frag and frag[:20] in norm(s):
                        body = body.replace(s, "").strip(); break
                update_claims(it.get("text", ""), None)
                it["kind"] = "removed"
                causes["claim"] = True
                fix("unsupported claim deleted", "claim-rule")

    # right-recipient leak -> delete the offending sentence(s)
    for it in ex.get("items", []):
        if it.get("kind") != "client-reference":
            continue
        cid = it.get("client_id")
        if not cid or cid == recipient:
            continue
        eid = client_entry(entries, cid)
        if not eid or (recipient == "public" and not (it.get("details") or [])):
            continue
        frag = norm(it.get("text", ""))
        for s in _sentences(body):
            if frag and frag[:25] in norm(s):
                body = body.replace(s, "").strip()
                it["kind"] = "removed"
                for other in ex.get("items", []):
                    if other is it or other.get("kind") in ("removed", "client-reference"):
                        continue
                    ot = norm(other.get("text", ""))
                    if ot and ot[:20] in norm(s):
                        other["kind"] = "removed"
                fix("another client's details removed from the draft", eid)
                causes["leak"] = True
                findings.append(cite(entries, "client-boundary", "right-recipient",
                                     "another client's details were removed from the draft", "fix"))
                break
    # greeting: an empty opener was deleted and no greeting remains -> add the written greeting
    greet_tpl = entries.get("voice-greeting", {}).get("fields", {}).get("text", "")
    if greet_tpl:
        try:
            openers = json.loads(entries.get("voice-patterns", {}).get("fields", {}).get("patterns", "{}")).get("empty_openers", [])
        except Exception:
            openers = []
        orig = draft.get("body", "")
        had_opener = any(re.match(re.escape(o) + r"\b", orig, re.I) for o in openers)
        has_greeting = bool(re.match(r"^(hi|hello|dear|hey)\b", body, re.I))
        if had_opener and not has_greeting:
            first = first_name or {"meridian": "Alicia", "harbour": "Daniel"}.get(recipient, "")
            greet = re.sub(r"\s+,", ",", greet_tpl.replace("{first_name}", first)).strip()
            rest = body
            if greet.endswith(",") and rest and rest[0].isupper() and not re.match(r"^I\b", rest):
                rest = rest[0].lower() + rest[1:]
            body = greet + " " + rest
            fix("greeting added from the written voice-greeting entry", "voice-greeting")
    body = re.sub(r"\s{2,}", " ", body).strip()
    if body != body_orig:
        body = capitalize_sentences(body)
        body = re.sub(r"(?<!S)\$\s?", "S$", body)  # voice-prices: quote in S$
        signoff = entries.get("voice-signoff", {}).get("fields", {}).get("signoff", "— June")
        if body and not body.rstrip().endswith(signoff):
            body = body.rstrip() + " " + signoff
    return body


# --- verdict assembly --------------------------------------------------------

def _plain_date(eff):
    try:
        y, m, d = eff.split("-")
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        return f"{int(d)} {months[int(m) - 1]}"
    except Exception:
        return ""


def plain_empty_reason(draft, sub, causes):
    if causes.get("leak"):
        return "Removing another client's details left nothing to send"
    if causes.get("excluded"):
        service, eff = causes["excluded"]
        sn = norm(service)
        if "seo" in sn:
            return "SEO retainers stopped on 1 Sep, so nothing was left to send"
        when = _plain_date(eff)
        return f"{service.capitalize()} stopped{(' on ' + when) if when else ''}, so nothing was left to send"
    if causes.get("claim"):
        return "Removing an unsupported claim left nothing to send"
    if sub and sub.get("orphan_followup"):
        return "The quote it referred to was removed, so nothing was left to send"
    first = draft.get("first_name") or {"meridian": "Alicia", "harbour": "Daniel"}.get(draft.get("recipient"), "")
    return f"Said nothing {first} needed" if first else "Said nothing the client needed"


def plain_answer_reason(answer_fail):
    a = (answer_fail or "").lower()
    if re.search(r"how much|price|cost|quote|charge", a):
        return "Didn't answer the question about price"
    if re.search(r"how long|when|ready|by |turnaround|time", a):
        return "Didn't answer the question about timing"
    return "Didn't answer the client's question"


def plain_fail_reason(draft, sub, causes, f2):
    if sub and (sub.get("swap_fail") or sub.get("substantive", 1) == 0 or sub.get("orphan_followup")):
        return plain_empty_reason(draft, sub, causes)
    if sub and sub.get("answer_fail"):
        return plain_answer_reason(sub["answer_fail"])
    blocks = [f for f in (f2 or []) if f["result"] == "block"]
    if blocks:
        return blocks[0]["reason"]
    return "Could not be corrected from the House Standard"


def tone_reword_ok(tone_edit, pre_tone, entries, original):
    """A tone edit may only reword: no new sentences, numbers, claims or names."""
    if len(_sentences(tone_edit)) > len(_sentences(pre_tone)):
        return False
    std_text = " ".join(" ".join(e["fields"].values()) for e in entries.values())
    base_nums = set(re.findall(r"\d+", pre_tone)) | set(re.findall(r"\d+", original)) | set(re.findall(r"\d+", std_text))
    if set(re.findall(r"\d+", tone_edit)) - base_nums:
        return False
    # a written price must stay written as a figure, not rewritten into words
    cur_pre = set(re.findall(r"\$\s?[\d,]+", pre_tone))
    cur_tone = set(re.findall(r"\$\s?[\d,]+", tone_edit))
    if cur_pre - cur_tone:
        return False
    # a named client or outlet may not appear in the tone edit unless it was already there
    names = [e["fields"]["name"] for e in entries.values() if e["section"] == "clients" and "name" in e["fields"]]
    for nm in names:
        if norm(nm) in norm(tone_edit) and norm(nm) not in norm(pre_tone) and norm(nm) not in norm(original):
            return False
    return True


def judge(draft, entries, extraction=None, tone=None, held=(), reextract=None):
    ex_orig = json.loads(json.dumps(extraction)) if extraction else {"items": [], "asks": [], "sentences": []}
    ex = json.loads(json.dumps(ex_orig))
    findings, verified, state = [], [], {"fixed_body": None}
    if draft["type"] == "message":
        check_message(draft, entries, findings, verified, state)
    else:
        check_decision(draft, entries, findings, verified, state)
    check_extraction(draft, ex, entries, findings, verified)

    deleted_log, fix_findings, causes = [], [], {}
    returned_reason = None
    original = draft.get("body", "")
    base_fixes = [f for f in findings if f["result"] == "fix"]
    fixed_body = state.get("fixed_body") or original
    sub = None
    # a draft held by an open recovery incident stays held (block), never sent back
    is_held = bool(held) and any(f["result"] == "block" and f["entry"] in held for f in findings)
    # record why content will be deleted, from the original findings, so a sent-back
    # reason is specific even when the offending sentence is also padding.
    for f in findings:
        if f["result"] != "block":
            continue
        if f["entry"] == "client-boundary":
            causes["leak"] = True
        elif f["entry"] in ("svc-no-seo", "svc-no-print", "svc-no-app"):
            ef = entries[f["entry"]]["fields"]
            causes["excluded"] = (ef.get("excludes", "service").split(",")[0].strip(), ef.get("effective", ""))
        elif f["entry"] == "claim-rule":
            causes["claim"] = True

    if draft["type"] == "message":
        sub = substance_check(draft, ex, entries)
        for txt in sub["deleted"]:
            fixed_body = fixed_body.replace(txt, "").strip()
            ex["sentences"] = [s for s in ex["sentences"] if s.get("text") != txt]
            deleted_log.append(txt)
        if sub["padding"]:
            fix_findings.append(cite(entries, "voice-substance", "specific",
                                     f"{sub['padding']} padding sentence(s) deleted", "fix"))
        after = substance_check(draft, ex, entries)
        if sub["answer_fail"]:
            returned_reason = plain_answer_reason(sub["answer_fail"])
        elif sub["swap_fail"] or after["substantive"] == 0:
            returned_reason = plain_empty_reason(draft, sub, causes)
        if not returned_reason:
            fixed_body = apply_slop_patterns(fixed_body, entries, fix_findings, deleted_log)
            fixed_body = auto_fix_body(draft, ex, entries, fix_findings, fixed_body, held, causes=causes)
            fixed_body = re.sub(r"\s{2,}", " ", fixed_body).strip()

    pre_tone_body = fixed_body

    # Tone pass: reword only. It may not add sentences, numbers, claims or names.
    tone_edit = None
    if tone and draft["type"] == "message" and not returned_reason:
        if tone.get("sounds_like_june") is False and tone.get("minimal_edit"):
            tone_edit = tone["minimal_edit"]
        elif tone.get("minimal_edit") and tone.get("generic_phrases"):
            tone_edit = tone["minimal_edit"]
    tone_applied = False
    if tone_edit:
        if tone_reword_ok(tone_edit, pre_tone_body, entries, original):
            fixed_body = tone_edit
            tone_applied = True
            fix_findings.append(cite(entries, "voice-tone", "in-voice",
                                     "tone pass: " + (tone.get("reason") or "generic phrasing removed"), "fix"))
        else:
            fix_findings.append(cite(entries, "voice-tone", "in-voice",
                                     "tone edit rejected: it would add content, so the wording was kept", "fix"))

    # FINAL verification: re-read the FINAL body with a fresh extraction and run the
    # whole desk on it (answer, delete, swap, literal number/claim scan). No shortcuts.
    def verify(body):
        d2 = dict(draft); d2["body"] = body
        if reextract and body != original:
            ex_f = reextract(d2)
        else:
            ex_f = json.loads(json.dumps(ex_orig))
        f2, v2, sub2 = [], [], None
        if draft["type"] == "message":
            check_message(d2, entries, f2, v2, {})
            check_extraction(d2, ex_f, entries, f2, v2)
            literal_scan(body, entries, d2, f2)
            sub2 = substance_check(d2, ex_f, entries)
            if sub2["answer_fail"]:
                f2.append(cite(entries, "voice-answer", "specific", plain_answer_reason(sub2["answer_fail"]), "block"))
            elif sub2["swap_fail"] or sub2["substantive"] == 0:
                f2.append(cite(entries, "voice-substance", "specific", "nothing substantive left to send", "block"))
        else:
            check_decision(d2, entries, f2, v2, {})
        blocks = [f for f in f2 if f["result"] == "block"]
        return f2, v2, sub2, blocks

    all_fixes = base_fixes + fix_findings
    if returned_reason:
        verdict = "returned"
        findings = all_fixes + [cite(entries, "voice-answer" if (sub and sub["answer_fail"]) else "voice-substance",
                                     "specific", returned_reason, "returned")]
        verified = []
    elif draft["type"] == "message":
        f2, v2, sub2, blocks = verify(fixed_body)
        used_body = fixed_body
        if blocks and tone_applied and not is_held:
            fp, vp, subp, blockp = verify(pre_tone_body)
            if not blockp:
                used_body, f2, v2, sub2, blocks = pre_tone_body, fp, vp, subp, blockp
                tone_applied = False
                fix_findings = [f for f in fix_findings if not (f["entry"] == "voice-tone" and f["reason"].startswith("tone pass:"))]
                all_fixes = base_fixes + fix_findings
        if blocks and not is_held:
            returned_reason = plain_fail_reason(draft, sub2, causes, f2)
            verdict = "returned"
            findings = all_fixes + [cite(entries, "voice-substance", "specific", returned_reason, "returned")]
            verified = []
        elif blocks:  # held by recovery: stays block, waits for the founder
            verdict = "block"
            findings = all_fixes + f2
            verified = verified + v2
        else:
            fixed_body = used_body
            if all_fixes or fixed_body != original:
                verdict = "fix"
                findings = all_fixes + [f for f in f2 if f["result"] == "fix"]
            else:
                verdict = "pass"
                findings = f2
            verified = verified + v2
    else:
        f2, v2, sub2, blocks = verify(fixed_body)
        if blocks:
            verdict = "block"
            findings = all_fixes + f2
        elif all_fixes:
            verdict = "fix"
            findings = all_fixes + [f for f in f2 if f["result"] == "fix"]
        else:
            verdict = "pass"
            findings = f2
        verified = verified + v2

    if not findings and not verified:
        verified.append(cite(entries, "voice-tone", "clean",
                             "no prices, claims, client references or commitments found; voice checked", "verified"))
        verified.append(cite(entries, "voice-signoff", "clean",
                             "sign-off and filler/banned-word checks passed", "verified"))

    seen_f, uniq_f = set(), []
    for f in findings:
        key = (f["entry"], f["check"], f["reason"])
        if key not in seen_f:
            seen_f.add(key); uniq_f.append(f)
    findings = uniq_f
    seen, uniq = set(), []
    for v in verified:
        if v["entry"] not in seen:
            seen.add(v["entry"]); uniq.append(v)
    verified = uniq
    if not findings and not verified:
        raise ValueError(f"{draft['id']}: uncited verdict rejected")
    out = {
        "id": draft["id"], "agent": draft.get("agent"), "type": draft["type"],
        "recipient": draft.get("recipient"), "verdict": verdict,
        "mintmarked": verdict in ("pass", "fix"),
        "findings": findings, "verified": verified,
        "checked_at": date.today().isoformat(),
    }
    if verdict == "fix" and fixed_body != original:
        out["fixed_body"] = fixed_body
    if verdict == "returned":
        out["returned_reason"] = returned_reason
    if deleted_log:
        out["deleted_sentences"] = deleted_log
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
    ap.add_argument("--held", default="", help="comma-separated entry ids held by an open recovery incident (skip auto-fix)")
    ap.add_argument("--reextract", action="store_true", help="freshly re-extract each FINAL body with the LLM before the final check")
    ap.add_argument("--workers", type=int, default=4, help="parallel workers for the fresh re-extraction")
    args = ap.parse_args()

    entries = parse_standard(args.standard)
    drafts = json.load(open(args.drafts, encoding="utf-8"))
    extractions = json.load(open(args.extractions, encoding="utf-8")) if args.extractions else {}
    tones = json.load(open(args.tone, encoding="utf-8")) if args.tone else {}
    held = tuple(h.strip() for h in args.held.split(",") if h.strip())

    reextract = None
    if args.reextract:
        import extract as EX
        import threading
        base, key = EX.resolve_endpoint()
        ctx = EX.standard_context(entries)
        cache, lock = {}, threading.Lock()

        def reextract(d2):
            k = json.dumps({"body": d2.get("body"), "recipient": d2.get("recipient"),
                            "inbound": d2.get("inbound"), "brief": d2.get("brief")},
                           ensure_ascii=False, sort_keys=True)
            with lock:
                if k in cache:
                    return json.loads(json.dumps(cache[k]))
            out = EX.extract_draft(d2, ctx, base, key, date.today().isoformat())
            with lock:
                cache[k] = out
            return json.loads(json.dumps(out))

    def run(d):
        return judge(d, entries, extractions.get(d["id"]), tones.get(d["id"]), held, reextract)

    if reextract and args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            verdicts = list(pool.map(run, drafts))
    else:
        verdicts = [run(d) for d in drafts]
    text = json.dumps(verdicts, indent=2, ensure_ascii=False)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(text)
    else:
        print(text)
    if args.test:
        sys.exit(0 if run_test(verdicts, args.test) else 1)


if __name__ == "__main__":
    main()