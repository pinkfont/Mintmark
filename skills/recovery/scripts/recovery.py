#!/usr/bin/env python3
"""Recovery skill driver. The Page server (recovery.mjs) stores the incident and
records step status; this script orchestrates the workflow from an agent session and
runs the quality-desk check on the correction (the Page runtime has no model key)."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.normpath(os.path.join(HERE, "..", "..", "quality-desk", "scripts"))


def api(page, path, method="GET", payload=None):
    req = urllib.request.Request(page.rstrip("/") + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else None


def print_incident(inc):
    print(f"Incident: {inc['title']}  |  severity: {inc['severity']}  |  status: {inc['status']}")
    print(f"Trigger: {inc.get('trigger')}  |  agent paused: {inc.get('agent_paused')}  |  correction: {inc.get('correction_status')}")
    for i, s in enumerate(inc["steps"], 1):
        mark = {"done": "[x]", "wait": "[~]", "todo": "[ ]"}.get(s["s"], "[ ]")
        print(f"  {mark} {i}. {s['name']}: {s['note']}")


def desk_check_correction(page, correction):
    """Run extract -> check on the correction draft against the current standard."""
    with urllib.request.urlopen(page.rstrip("/") + "/api/house-standard", timeout=60) as r:
        std = json.load(r)["content"]
    tmp = tempfile.mkdtemp(prefix="recovery-")
    std_path = os.path.join(tmp, "std.md")
    draft_path = os.path.join(tmp, "corr.json")
    ex_path = os.path.join(tmp, "ex.json")
    out_path = os.path.join(tmp, "verdict.json")
    open(std_path, "w", encoding="utf-8").write(std)
    json.dump([{"id": "CORR", "type": "message", "agent": "client-reply-agent",
                "recipient": "meridian", "body": correction}], open(draft_path, "w", encoding="utf-8"))
    subprocess.run([sys.executable, os.path.join(DESK, "extract.py"),
                    "--standard", std_path, "--drafts", draft_path, "--out", ex_path],
                   check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(DESK, "check.py"),
                    "--standard", std_path, "--drafts", draft_path,
                    "--extractions", ex_path, "--out", out_path], check=True, capture_output=True)
    return json.load(open(out_path, encoding="utf-8"))[0]


def cmd_status(a):
    print_incident(api(a.page, "/api/recovery"))


def cmd_run(a):
    inc = api(a.page, "/api/recovery")  # server stages the incident if absent
    inc["trigger"] = a.trigger
    api(a.page, "/api/recovery", "POST", inc)
    print(f"Recovery triggered by: {a.trigger}")
    verdict = desk_check_correction(a.page, inc["correction_draft"])
    print(f"\nCorrection quality-desk verdict: {verdict['verdict']} (mintmarked={verdict['mintmarked']})")
    for f in verdict["findings"]:
        print(f"   {f['result']} {f['entry']}: {f['reason']}")
    for f in verdict["verified"]:
        print(f"   verified {f['entry']}: {f['reason']}")
    if verdict["verdict"] == "block":
        print("Correction BLOCKED by the desk — it cannot go out.")
    elif inc["severity"] == "medium":
        print("Medium severity — correction waits for founder approval.")
    elif inc["severity"] == "low":
        print("Low severity — correction would send automatically.")
    else:
        print("High severity — stop all sending and alert the founder at once.")
    print()
    print_incident(api(a.page, "/api/recovery"))


def cmd_approve(a):
    inc = api(a.page, "/api/recovery/approve", "POST")
    print(f"Correction {inc['correction_status']}; agent paused: {inc['agent_paused']}; status: {inc['status']}")
    print_incident(inc)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status"); p.add_argument("--page", required=True); p.set_defaults(fn=cmd_status)
    p = sub.add_parser("run"); p.add_argument("--page", required=True); p.add_argument("--trigger", default="client-reply", choices=["client-reply", "founder", "truth-keeper"]); p.set_defaults(fn=cmd_run)
    p = sub.add_parser("approve"); p.add_argument("--page", required=True); p.set_defaults(fn=cmd_approve)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()