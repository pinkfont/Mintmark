// Recovery — contains a mistake that reached a client, corrects it, and fixes the
// cause. One staged scenario (wrong logo price sent to Meridian). The correction is
// checked by the quality desk before it can go out; medium severity waits for the
// founder. Step transitions are recorded so the dashboard shows live status.

export const CORRECTION_DRAFT =
  "Hi Alicia, you're right — a logo is S$450. Sorry for the confusion in my earlier message; S$450 is the current price. — June";

// Quality-desk verdict on the correction (extract -> check, temperature 0). Passed.
export const CORRECTION_VERDICT = {
  verdict: "pass", mintmarked: true, findings: [],
  verified: [{ check: "true", result: "verified", entry: "price-logo", section: "prices",
               effective: "2026-11-01", reason: "price 450 matches current entry" }],
};

// Severity rules: high = another client's data leaked or legal exposure;
// medium = wrong price or a promise that can't be kept; low = typo or tone.
export function assessSeverity({ dataLeak = false, legal = false, wrongPrice = false,
                                 brokenPromise = false } = {}) {
  if (dataLeak || legal) return "high";
  if (wrongPrice || brokenPromise) return "medium";
  return "low";
}

function linkNote(linkedRequest) {
  return linkedRequest
    ? `change request #${linkedRequest.id} (price-logo, ${linkedRequest.status})`
    : "the price-logo change request";
}

export function stagedIncident(linkedRequest) {
  return {
    id: 1,
    title: "Wrong logo price sent to Meridian",
    severity: assessSeverity({ wrongPrice: true }),
    status: "open",
    agent: "client-reply-agent",
    trigger: "client-reply",
    when: "20 Nov, 9:14 am",
    original_draft: "Hi Alicia, a logo refresh would be S$380. — June",
    trigger_text: "Hi June, your website says S$450 for a logo. Which is right?",
    affected_clients: ["meridian"],
    touches: "money",
    reversible: true,
    agent_paused: true,
    held_drafts: ["Logo quote for a prospect (relies on price-logo)",
                  "Follow-up quote for Harbour & Pine (relies on price-logo)"],
    correction_draft: CORRECTION_DRAFT,
    correction_verdict: CORRECTION_VERDICT,
    correction_status: "waiting",
    linked_request: linkedRequest || null,
    steps: [
      { name: "Detect", s: "done", note: "Alicia (Meridian) replied questioning the S$380 quote" },
      { name: "Assess", s: "done", note: "1 client affected · money · reversible → medium severity" },
      { name: "Contain", s: "done", note: "Client reply agent paused · 2 queued drafts relying on price-logo held" },
      { name: "Correct", s: "wait", note: "Correction drafted and passed the quality desk · awaiting your approval (medium)" },
      { name: "Fix the cause", s: "wait", note: "Linked to " + linkNote(linkedRequest) + " — no duplicate created" },
      { name: "Log", s: "todo", note: "Record what happened, who was told, what changed" },
    ],
    log: [
      { event: "Detected", detail: "Client reply from Meridian flagged the S$380 quote", by: "client-reply" },
      { event: "Assessed", detail: "Medium severity — wrong price, money, reversible, 1 client", by: "recovery" },
      { event: "Contained", detail: "Client reply agent paused; 2 price-logo drafts held", by: "recovery" },
    ],
  };
}

export function approvedIncident(inc) {
  const steps = inc.steps.map(s => ({ ...s }));
  steps[3] = { name: "Correct", s: "done", note: "Correction approved and sent to Alicia (Meridian)" };
  steps[4] = { name: "Fix the cause", s: "done", note: "Linked to " + linkNote(inc.linked_request) + " — founder to approve the price fix" };
  steps[5] = { name: "Log", s: "done", note: "Incident logged: cause, correction, and who was told" };
  return {
    ...inc,
    status: "resolved",
    agent_paused: false,
    correction_status: "sent",
    steps,
    log: [...inc.log,
      { event: "Corrected", detail: "Correction sent to Alicia (Meridian); client reply agent resumed", by: "founder" },
      { event: "Logged", detail: "Wrong S$380 quote → S$450 correction; cause tracked in the price-logo change request", by: "recovery" }],
  };
}

// Founder takes over and sends their own correction instead of the suggested one.
export function takeoverIncident(inc, text) {
  const steps = inc.steps.map(s => ({ ...s }));
  steps[3] = { name: "Correct", s: "done", note: "You took over and sent your own correction" };
  steps[4] = { name: "Fix the cause", s: "done", note: "Linked to " + linkNote(inc.linked_request) + ", founder to approve the price fix" };
  steps[5] = { name: "Log", s: "done", note: "Incident logged: cause, correction, and who was told" };
  return {
    ...inc,
    status: "resolved",
    agent_paused: false,
    correction_status: "sent",
    correction_draft: text,
    steps,
    log: [...inc.log,
      { event: "Corrected", detail: "Founder took over and sent their own correction to Alicia (Meridian); client reply agent resumed", by: "founder" },
      { event: "Logged", detail: "Founder's own correction sent; cause tracked in the price-logo change request", by: "recovery" }],
  };
}