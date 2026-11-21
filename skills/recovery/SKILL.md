---
name: recovery
description: >
  Use when a mistake has reached a client and needs to be contained and corrected —
  a wrong price or promise sent, another client's data leaked, or a founder/truth-keeper
  report of an error. Runs the recovery workflow (detect, assess, contain, correct, fix
  the cause, log), checks the correction through the quality desk, and records each step
  on the review dashboard. Use to view, approve, or re-stage a recovery incident.
---

# Recovery

Handles a mistake that reached a client: understand the consequences, contain the
damage, correct it, and fix the cause so it can't happen twice. Recovery limits damage
but cannot unsend a message — that is why the quality desk exists.

## The six steps (each recorded on the dashboard)

1. **Detect** — triggered by a client reply pointing out an error, a founder report, or
   a truth-keeper alert that a sent message used a stale fact.
2. **Assess** — blast radius (which clients received it), what it touches (money, a
   promise, another client's data), and whether it is reversible → severity:
   - **High**: another client's data leaked, or legal exposure.
   - **Medium**: wrong price, or a promise that can't be kept.
   - **Low**: a typo, or wrong tone.
3. **Contain** — pause the agent that made the mistake and hold queued drafts that rely
   on the same bad fact, so the error does not spread.
4. **Correct** — draft a correction to each affected client. It MUST pass the quality
   desk before it can go out. **Medium waits for founder approval; Low sends
   automatically; High stops all sending and alerts the founder at once, even in away mode.**
5. **Fix the cause** — link to the existing change request for the bad fact (do NOT
   create a duplicate). The gatekeeper owns the actual House Standard fix.
6. **Log** — record what happened, who was told, and what changed.

## Where it runs

The Page server (`recovery.mjs`) stores the incident and records step status; the
dashboard shows it live and the founder approves the correction there. This skill
orchestrates the workflow from an agent session and runs the quality-desk check on the
correction (the Page runtime has no model key). The staged scenario is a wrong S$380
logo price sent to Meridian (medium severity); the correction quotes the current S$450.

## Commands

    python3 scripts/recovery.py status  --page <page-url>
    python3 scripts/recovery.py run     --page <page-url> --trigger client-reply|founder|truth-keeper
    python3 scripts/recovery.py approve --page <page-url>

`run` stages the incident, runs the correction through the quality desk (extract →
check), and reports the six steps, the severity, and the desk verdict. `approve` marks
the correction sent and resumes the paused agent (founder action).

## Hard rules

- The correction never goes out until it passes the quality desk.
- Medium severity waits for the founder; only low severity auto-sends.
- Fix the cause by linking to the existing change request — never duplicate it.
- Recovery does not write the House Standard; the gatekeeper does.