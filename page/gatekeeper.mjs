// Gatekeeper — the only role that writes the House Standard.
// Deterministic decision + apply logic, shared by the Page API (live) and driven
// by the gatekeeper skill. The LLM rule-proposal for founder edits runs in the
// gatekeeper skill (agent session), not here — the Page runtime has no model key.

export const SECTIONS = ["meta", "prices", "services", "lead-times", "claims", "voice", "clients", "authority", "away", "change-history"];
export const SECTION_DISPLAY = {
  meta: "Business", prices: "Prices and packages", services: "Services",
  "lead-times": "Lead times", claims: "Provable claims", voice: "Voice",
  clients: "Client boundaries", authority: "Authority limits", away: "Away-mode limits",
  "change-history": "Change history",
};
const WORKERS = new Set(["client-reply-agent", "content-agent", "away-manager"]);
// Sections where the AI may only suggest; the founder makes them official.
const FOUNDER_ONLY = new Set(["prices", "lead-times", "services", "claims", "clients", "authority", "away"]);

export function parseLine(line) {
  const m = String(line).trim().match(/^-\s*\[([A-Za-z0-9_-]+)\]\s*(.*)$/);
  if (!m) return null;
  const fields = {};
  for (const part of m[2].split("|")) {
    const i = part.indexOf("=");
    if (i < 0) continue;
    fields[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return { entryId: m[1], fields };
}

export function parseStandard(content) {
  const lines = String(content).split("\n");
  const entries = {};
  let section = null;
  lines.forEach((line, idx) => {
    const h = line.match(/^##\s+(\S+)/);
    if (h) { section = h[1]; return; }
    const p = parseLine(line);
    if (p && section) entries[p.entryId] = { section, fields: p.fields, line: line.trim(), idx };
  });
  return { lines, entries };
}

export function validateProposed(line) {
  if (typeof line !== "string" || !line.trim()) return { ok: false, error: "no proposed line" };
  const m = line.trim().match(/^-\s*\[([A-Za-z0-9_-]+)\]\s*(.*)$/);
  if (!m) return { ok: false, error: "expected '- [entry-id] key=value | ...' grammar" };
  const fields = {};
  for (const part of m[2].split("|")) {
    const i = part.indexOf("=");
    if (i < 0) return { ok: false, error: "field without '=': '" + part.trim() + "'" };
    fields[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  if (!fields.effective) return { ok: false, error: "missing effective date" };
  if (!fields.review_by) return { ok: false, error: "missing review_by date" };
  if (!/^\d{4}-\d{2}-\d{2}$/.test(fields.effective)) return { ok: false, error: "effective must be YYYY-MM-DD" };
  if (!/^\d{4}-\d{2}-\d{2}$/.test(fields.review_by)) return { ok: false, error: "review_by must be YYYY-MM-DD" };
  return { ok: true, entryId: m[1], fields };
}

function checkContradiction(req, v, entries) {
  const f = v.fields;
  if (req.section === "claims") {
    const txt = (f.claim || "") + " " + (f.rule || "");
    if (/award/i.test(txt) && entries["claim-no-awards"] && !/no award/i.test(txt))
      return "claim-no-awards records that the studio has won no awards";
  }
  if (req.section === "prices" && req.target_entry === "new" && f.item && f.amount) {
    for (const id in entries) {
      const e = entries[id];
      if (e.section === "prices" && e.fields.item &&
          e.fields.item.toLowerCase() === f.item.toLowerCase() && e.fields.amount !== f.amount)
        return "price entry '" + id + "' already lists '" + f.item + "' at " + e.fields.amount;
    }
  }
  return null;
}

const deny = (reason) => ({ status: "denied", gatekeeper_reason: reason, decided_by: "gatekeeper" });
const approve = (reason, by) => ({ status: "approved", gatekeeper_reason: reason, decided_by: by });

export function decideRequest(req, entries) {
  if (WORKERS.has(req.source))
    return deny("Worker agents may not request changes. Only the founder, truth keeper and recovery may.");
  if (req.source === "founder-edit" && !req.proposed_line)
    return { status: "pending", gatekeeper_reason: "Awaiting a general rule proposed from the founder's edit.", decided_by: null };

  const v = validateProposed(req.proposed_line);
  if (!v.ok) return deny("Malformed entry: " + v.error + ".");

  if (req.target_entry === "new") {
    if (entries[v.entryId]) return deny("Entry '" + v.entryId + "' already exists; a new entry needs a fresh id.");
    if (!SECTIONS.includes(req.section)) return deny("Unknown section '" + req.section + "'.");
  } else {
    if (!entries[req.target_entry]) return deny("Target entry '" + req.target_entry + "' does not exist.");
    if (v.entryId !== req.target_entry) return deny("Proposed id '" + v.entryId + "' does not match target '" + req.target_entry + "'.");
  }

  if (!req.evidence || !String(req.evidence).trim())
    return deny("No evidence provided. Every change needs supporting evidence.");

  const contra = checkContradiction(req, v, entries);
  if (contra) return deny("Contradicts the House Standard: " + contra + ".");

  if (req.source === "founder-add")
    return approve("Founder's own fact, validated and applied directly.", "founder");
  if (req.section === "voice")
    return approve("Voice change from " + req.source + "; the gatekeeper may approve voice rules.", "gatekeeper");
  if (FOUNDER_ONLY.has(req.section))
    return { status: "awaiting-founder", gatekeeper_reason: "Changes to " + req.section + " make a truth official. The AI only suggests; only the founder approves.", decided_by: null };
  return approve("Validated change in " + req.section + ".", "gatekeeper");
}

// --- Writing the change (gatekeeper is the only writer) ---------------------

function sectionEndIndex(lines, section) {
  let start = -1;
  for (let i = 0; i < lines.length; i++) {
    if (new RegExp("^##\\s+" + section + "\\s*$").test(lines[i])) { start = i; break; }
  }
  if (start < 0) return lines.length;
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i++) {
    if (/^##\s+/.test(lines[i])) { end = i; break; }
  }
  while (end > start + 1 && lines[end - 1].trim() === "") end--;
  return end;
}

function nextChgId(entries) {
  let max = 0;
  for (const id in entries) {
    const m = id.match(/^chg-(\d+)$/);
    if (m) max = Math.max(max, parseInt(m[1], 10));
  }
  return "chg-" + String(max + 1).padStart(3, "0");
}

function summarizeChange(oldLine, newLine) {
  if (oldLine === "(new entry)") return { old: "none", new: "new entry " + parseLine(newLine).entryId };
  const of = parseLine(oldLine)?.fields || {}, nf = parseLine(newLine)?.fields || {};
  const changed = Object.keys(nf).filter(k => k !== "effective" && k !== "review_by" && of[k] !== nf[k]);
  if (changed.length === 1) { const k = changed[0]; return { old: of[k] ?? "(none)", new: nf[k] }; }
  return { old: "(previous)", new: "(updated)" };
}

export function applyChange(req, content, approvedBy) {
  const { lines, entries } = parseStandard(content);
  const today = new Date().toISOString().slice(0, 10);
  const newLine = req.proposed_line.trim().replace(/effective=[^|]*/, "effective=" + today);
  let oldLine = "(new entry)";
  let fullOldLine = "";
  if (req.target_entry === "new") {
    lines.splice(sectionEndIndex(lines, req.section), 0, newLine);
  } else {
    oldLine = entries[req.target_entry].line;
    fullOldLine = oldLine;
    lines[entries[req.target_entry].idx] = newLine;
  }
  const entryId = req.target_entry === "new" ? parseLine(newLine).entryId : req.target_entry;
  const s = summarizeChange(oldLine, newLine);
  const clean = (x) => String(x).replace(/\|/g, "/").replace(/\n/g, " ");
  const chgLine = `- [${nextChgId(entries)}] date=${today} | entry=${entryId} | section=${req.section} | old=${clean(s.old)} | new=${clean(s.new)} | old_line=${escapeLine(fullOldLine)} | new_line=${escapeLine(newLine)} | requested_by=${req.source} | approved_by=${approvedBy} | reason=${clean(req.reason || "approved change")}`;
  lines.splice(sectionEndIndex(lines, "change-history"), 0, chgLine);
  return lines.join("\n");
}

// --- Restore (undo / redo) --------------------------------------------------
// Full entry lines are stored in history with pipes escaped so undo is exact.

const PIPE = "\u00A6"; // broken bar, stands in for | inside stored lines
export function escapeLine(s) { return String(s).replace(/\|/g, PIPE); }
export function unescapeLine(s) { return String(s).split(PIPE).join("|"); }
function chgNum(id) { const m = String(id).match(/^chg-(\d+)$/); return m ? parseInt(m[1], 10) : 0; }

export function planUndo(content, undoesId) {
  const { entries } = parseStandard(content);
  const X = entries[undoesId];
  if (!X || X.section !== "change-history") return { ok: false, reason: "Unknown change " + undoesId + "." };
  const f = X.fields;
  if (f.undone_by) return { ok: false, reason: undoesId + " was already undone by " + f.undone_by + "." };
  if (f.new_line === undefined) return { ok: false, reason: "Can't undo: no full record." };
  const entryId = f.entry;
  const siblings = Object.entries(entries)
    .filter(([id, e]) => e.section === "change-history" && e.fields.entry === entryId && !e.fields.undone_by)
    .map(([id, e]) => ({ id, fields: e.fields }))
    .sort((a, b) => chgNum(a.id) - chgNum(b.id));
  const latest = siblings[siblings.length - 1];
  if (latest && latest.id !== undoesId) return { ok: false, reason: "undo " + latest.id + " first" };
  const restoreLine = unescapeLine(f.old_line || "");
  return {
    ok: true, entryId, restoreLine, removeEntry: restoreLine === "",
    currentLine: entries[entryId] ? entries[entryId].line : null,
    section: entries[entryId] ? entries[entryId].section : (f.section || ""),
  };
}

export function applyUndo(content, undoesId) {
  const plan = planUndo(content, undoesId);
  if (!plan.ok) return plan;
  const { lines, entries } = parseStandard(content);
  const today = new Date().toISOString().slice(0, 10);
  const yId = nextChgId(entries);
  const entryId = plan.entryId;
  const curLine = plan.currentLine || "";
  if (plan.removeEntry) {
    lines.splice(entries[entryId].idx, 1);
  } else if (entries[entryId]) {
    lines[entries[entryId].idx] = plan.restoreLine.replace(/effective=[^|]*/, "effective=" + today);
  } else {
    lines.splice(sectionEndIndex(lines, plan.section), 0, plan.restoreLine.replace(/effective=[^|]*/, "effective=" + today));
  }
  const p2 = parseStandard(lines.join("\n"));
  const xEntry = p2.entries[undoesId];
  lines[xEntry.idx] = xEntry.line + " | undone_by=" + yId;
  const clean = (x) => String(x).replace(/\|/g, "/").replace(/\n/g, " ");
  const yNew = plan.removeEntry ? "" : plan.restoreLine;
  const s = plan.removeEntry ? { old: entryId, new: "(removed)" } : summarizeChange(curLine, yNew);
  const yLine = `- [${yId}] date=${today} | entry=${entryId} | section=${plan.section} | old=${clean(s.old)} | new=${clean(s.new)} | old_line=${escapeLine(curLine)} | new_line=${escapeLine(yNew)} | undoes=${undoesId} | requested_by=founder-undo | approved_by=founder | reason=undid ${undoesId}`;
  lines.splice(sectionEndIndex(lines, "change-history"), 0, yLine);
  return { ok: true, content: lines.join("\n"), newChg: yId, entryId, removed: plan.removeEntry, restoreLine: plan.restoreLine, section: plan.section };
}

// --- Founder "Add a fact": free text -> a valid entry line ------------------

function slug(s) {
  return String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 24) || "fact";
}
function addDays(dateStr, days) {
  const d = new Date(dateStr + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
function freshId(entries, base) {
  let id = base, n = 2;
  while (entries[id]) id = base + "-" + n++;
  return id;
}

export function buildFounderAddLine(section, text, effective, entries) {
  const eff = /^\d{4}-\d{2}-\d{2}$/.test(effective || "") ? effective : new Date().toISOString().slice(0, 10);
  const review = addDays(eff, 90);
  const t = String(text).trim();
  const tail = ` | effective=${eff} | review_by=${review}`;
  if (section === "prices") {
    const money = t.match(/S?\$\s?([\d,]+(?:\.\d+)?)/);
    const amount = money ? money[1].replace(/,/g, "") : "";
    const item = t.split(",")[0].replace(/S?\$\s?[\d,]+(?:\.\d+)?/, "").trim() || t;
    const note = t.slice(t.indexOf(",") + 1).replace(/S?\$\s?[\d,]+(?:\.\d+)?/, "").replace(/^[\s,]+|[\s,]+$/g, "").trim();
    const id = freshId(entries, "price-" + slug(item || t));
    return `- [${id}] item=${item} | amount=${amount} | currency=SGD${tail} | note=${note || "added by founder"}`;
  }
  const prefix = { services: "svc", claims: "claim", voice: "voice", clients: "client", authority: "auth", away: "away", "lead-times": "lead", meta: "meta" }[section] || "fact";
  const id = freshId(entries, prefix + "-" + slug(t));
  const mainKey = { services: "offers", claims: "claim", voice: "rule", "lead-times": "item" }[section] || "note";
  const extra = section === "claims" ? " | evidence=Founder statement" : "";
  return `- [${id}] ${mainKey}=${t.replace(/\|/g, "/")}${extra}${tail}`;
}