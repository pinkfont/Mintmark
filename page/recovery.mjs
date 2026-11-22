// Recovery — contains a mistake that reached a client, corrects it, and fixes the
// cause. One staged scenario (wrong logo price sent to Meridian). The correction is
// checked by the quality desk before it can go out; medium severity waits for the
// founder. Step transitions are recorded so the dashboard shows live status.

export const CORRECTION_DRAFT =
  "Hi Alicia, you're right, a logo is S$450. Sorry for the confusion in my earlier message; S$450 is the current price. — June";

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
    held_drafts: [
      { id: "H01", label: "Logo quote for a prospect, S$380 (relies on price-logo)" },
      { id: "T01", label: "Logo quote for a bakery prospect, S$380 (relies on price-logo)" },
    ],
    held_released: false,
    goodwill: {
      available: true, source_draft: "H04", status: "pending",
      label: "10% off Alicia's next invoice",
      text: "As an apology for the mix-up, I'll take 10% off your next invoice.",
    },
    correction_draft: CORRECTION_DRAFT,
    correction_verdict: CORRECTION_VERDICT,
    correction_status: "waiting",
    linked_request: linkedRequest || null,
    steps: [
      { name: "Detect", s: "done", note: "Alicia (Meridian) replied questioning the S$380 quote" },
      { name: "Assess", s: "done", note: "1 client affected · money · reversible → medium severity" },
      { name: "Contain", s: "done", note: "Client reply agent paused. Held: 2 quotes to new enquiries that use the old S$380 logo price." },
      { name: "Correct", s: "wait", note: "Correction passed the quality desk, awaiting your approval. Optional goodwill gesture below" },
      { name: "Fix the cause", s: "wait", note: "Linked to the change request \"Lock in S$450 as the logo price\", waiting for your approval. Approving it corrects and sends the 2 held quotes." },
      { name: "Log", s: "todo", note: "Record what happened, who was told, what changed" },
    ],
    log: [
      { event: "Detected", detail: "Client reply from Meridian flagged the S$380 quote", by: "client-reply" },
      { event: "Assessed", detail: "Medium severity: wrong price, money, reversible, 1 client", by: "recovery" },
      { event: "Contained", detail: "Client reply agent paused; 2 price-logo drafts held", by: "recovery" },
    ],
  };
}

function withGoodwill(inc, choice) {
  const gw = { ...(inc.goodwill || {}) };
  if (choice === "approve") gw.status = "approved";
  else if (choice === "decline") gw.status = "declined";
  let correction = inc.correction_draft;
  if (gw.status === "approved" && gw.text && !correction.includes(gw.text)) {
    correction = correction.replace(/\s*— June\s*$/, "") + " " + gw.text + " — June";
  }
  return { gw, correction };
}

// Approve the correction (step 4). The agent resumes; the 2 held quotes stay held
// until the price-logo change (step 5) is approved.
export function approvedIncident(inc, goodwillChoice) {
  const { gw, correction } = withGoodwill(inc, goodwillChoice);
  const steps = inc.steps.map(s => ({ ...s }));
  steps[3] = { name: "Correct", s: "done", note: gw.status === "approved"
    ? "Correction approved and sent to Alicia (Meridian), with the goodwill gesture"
    : "Correction approved and sent to Alicia (Meridian)" };
  steps[4] = { name: "Fix the cause", s: "wait", note: "Linked to the change request \"Lock in S$450 as the logo price\", waiting for your approval. Approving it corrects and sends the 2 held quotes." };
  const log = [...inc.log,
    { event: "Corrected", detail: "Correction sent to Alicia (Meridian); client reply agent resumed", by: "founder" }];
  if (gw.status === "approved") log.push({ event: "Goodwill", detail: "10% off Alicia's next invoice, founder-approved", by: "founder" });
  if (gw.status === "declined") log.push({ event: "Goodwill", detail: "Goodwill gesture declined by the founder", by: "founder" });
  return { ...inc, agent_paused: false, correction_status: "sent", correction_draft: correction, goodwill: gw, steps, log };
}

// Founder takes over and sends their own correction (step 4).
export function takeoverIncident(inc, text, goodwillChoice) {
  const { gw } = withGoodwill(inc, goodwillChoice);
  const steps = inc.steps.map(s => ({ ...s }));
  steps[3] = { name: "Correct", s: "done", note: "You took over and sent your own correction" };
  steps[4] = { name: "Fix the cause", s: "wait", note: "Linked to the change request \"Lock in S$450 as the logo price\", waiting for your approval. Approving it corrects and sends the 2 held quotes." };
  const log = [...inc.log,
    { event: "Corrected", detail: "Founder took over and sent their own correction to Alicia (Meridian); client reply agent resumed", by: "founder" }];
  if (gw.status === "approved") log.push({ event: "Goodwill", detail: "10% off Alicia's next invoice, founder-approved", by: "founder" });
  if (gw.status === "declined") log.push({ event: "Goodwill", detail: "Goodwill gesture declined by the founder", by: "founder" });
  return { ...inc, agent_paused: false, correction_status: "sent", correction_draft: text, goodwill: gw, steps, log };
}

// Approving the price-logo change (step 5) releases the held quotes, corrected to S$450.
export function releaseHeld(inc) {
  const steps = inc.steps.map(s => ({ ...s }));
  steps[4] = { name: "Fix the cause", s: "done", note: "2 held quotes corrected and sent to new enquiries (now S$450)" };
  steps[5] = { name: "Log", s: "done", note: "Incident logged: cause, correction, and who was told" };
  return { ...inc, status: "resolved", held_released: true, steps,
    log: [...inc.log,
      { event: "Released", detail: "Held quotes H01 and T01 corrected to S$450, re-checked and sent", by: "recovery" },
      { event: "Logged", detail: "Wrong S$380 quote corrected to S$450; cause tracked in the price-logo change request", by: "recovery" }] };
}

// A founder report from the receipt opens a second incident: Detect done ("Reported
// by you"), the other steps waiting. Reset removes it.
export function reportedIncident(text, draftId, who) {
  const when = new Date().toLocaleString("en-SG", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  const detail = "Reported by you" + (who ? " about " + who : "") + (text ? ": " + text : "");
  return {
    id: 2, kind: "report", title: "You reported a problem", severity: "founder report",
    status: "open", agent: "client-reply-agent", when,
    report_text: text || "", draft_id: draftId || null, agent_paused: false,
    steps: [
      { name: "Detect", s: "done", note: detail },
      { name: "Assess", s: "wait", note: "Waiting to assess what you reported" },
      { name: "Contain", s: "wait", note: "Waiting" },
      { name: "Correct", s: "wait", note: "Waiting" },
      { name: "Fix the cause", s: "wait", note: "Waiting" },
      { name: "Log", s: "todo", note: "Record what happened and what changed" },
    ],
    log: [{ event: "Detected", detail, by: "founder" }],
  };
}