import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { SECTIONS, SECTION_DISPLAY, parseStandard, decideRequest, applyChange, buildFounderAddLine, planUndo, applyUndo } from "./gatekeeper.mjs";
import { stagedIncident, approvedIncident, takeoverIncident, releaseHeld, reportedIncident } from "./recovery.mjs";

const host = process.env.HOST;
const port = Number(process.env.PORT);

if (!host) {
  throw new Error("HOST is required");
}
if (!Number.isInteger(port) || port < 1 || port > 65_535) {
  throw new Error("PORT must be an integer between 1 and 65535");
}

const clientRoot = fileURLToPath(new URL("./dist/", import.meta.url));
const clientRootPrefix = clientRoot.endsWith(sep) ? clientRoot : `${clientRoot}${sep}`;
// The owner's dashboard HTML is served verbatim at /. It is copied byte-for-byte
// from public/ into dist/ by the build and must never be transformed.
const indexPath = resolve(clientRoot, "mintmark-dashboard.html");

const contentTypes = new Map([
  [".css", "text/css; charset=utf-8"],
  [".gif", "image/gif"],
  [".html", "text/html; charset=utf-8"],
  [".ico", "image/x-icon"],
  [".jpeg", "image/jpeg"],
  [".jpg", "image/jpeg"],
  [".js", "text/javascript; charset=utf-8"],
  [".json", "application/json; charset=utf-8"],
  [".png", "image/png"],
  [".svg", "image/svg+xml"],
  [".webp", "image/webp"],
  [".woff", "font/woff"],
  [".woff2", "font/woff2"],
]);

function send(response, status, body, contentType) {
  response.writeHead(status, {
    "content-type": contentType,
    "x-content-type-options": "nosniff",
  });
  response.end(body);
}

function isInsideClientRoot(path) {
  return path === clientRoot || path.startsWith(clientRootPrefix);
}

// --- Database (server-side only; dual-mode legacy gateway / Broker v2) ------
// Credentials are never logged, returned, or sent to the browser.

const BROKER_URL = "http://127.0.0.1:9001";
const BROKER_PLACEHOLDER_KEY = "qwenwork-runtime-broker";

class DatabaseUnavailableError extends Error {
  constructor() {
    super("Database service is unavailable");
    this.code = "DATABASE_UNAVAILABLE";
  }
}

let dbConfig;

function getDbConfig() {
  if (dbConfig) return dbConfig;
  const legacy = {
    url: process.env.SUPABASE_URL,
    key: process.env.SUPABASE_ANON_KEY,
    instanceId: process.env.SUPABASE_INSTANCE_ID,
  };
  const count = Object.values(legacy).filter(Boolean).length;
  if (count !== 0 && count !== 3) throw new DatabaseUnavailableError();
  dbConfig =
    count === 3
      ? { base: legacy.url, key: legacy.key, headers: { "X-Instance-ID": legacy.instanceId } }
      : { base: BROKER_URL, key: BROKER_PLACEHOLDER_KEY, headers: {} };
  return dbConfig;
}

async function dbRequest(path, { method = "GET", body, prefer } = {}) {
  const config = getDbConfig();
  const headers = {
    apikey: config.key,
    authorization: `Bearer ${config.key}`,
    "content-type": "application/json",
    ...config.headers,
  };
  if (prefer) headers.prefer = prefer;
  let response;
  try {
    response = await fetch(`${config.base}/rest/v1/${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new DatabaseUnavailableError();
  }
  if (!response.ok) {
    const error = new Error("Database operation failed");
    error.status = response.status;
    try {
      error.dbCode = (await response.json())?.code;
    } catch {
      error.dbCode = undefined;
    }
    throw error;
  }
  if (response.status === 204) return null;
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function sendDatabaseError(response, error) {
  const status = error instanceof DatabaseUnavailableError ? 503 : 502;
  const category =
    error instanceof DatabaseUnavailableError
      ? "unavailable"
      : error.status === 401 || error.status === 403
        ? "permission"
        : error.status >= 500
          ? "upstream"
          : "operation";
  console.error(`database error category=${category} status=${error.status ?? "-"} code=${error.dbCode ?? "-"}`);
  send(
    response,
    status,
    JSON.stringify({ error: status === 503 ? "database_unavailable" : "database_operation_failed" }),
    "application/json; charset=utf-8",
  );
}

const VERDICTS = new Set(["pass", "fix", "block", "returned"]);
const STATUSES = new Set(["open", "approved", "edited", "rejected"]);

function parseVerdictInput(payload) {
  if (typeof payload !== "object" || payload === null) return null;
  const { draft_id, agent, type, recipient, verdict, mintmarked, findings, verified, fixed_body, checked_at, draft_body, status, deleted_sentences, returned_reason, holding_sent_at, inbound, first_name } = payload;
  if (typeof draft_id !== "string" || draft_id.length === 0 || draft_id.length > 64) return null;
  if (!VERDICTS.has(verdict)) return null;
  if (findings !== undefined && !Array.isArray(findings)) return null;
  if (verified !== undefined && !Array.isArray(verified)) return null;
  const row = {
    draft_id,
    agent: typeof agent === "string" ? agent : null,
    type: typeof type === "string" ? type : null,
    recipient: typeof recipient === "string" ? recipient : null,
    verdict,
    mintmarked: verdict === "pass" || verdict === "fix",
    findings: findings ?? [],
    verified: verified ?? [],
    fixed_body: typeof fixed_body === "string" ? fixed_body : null,
    checked_at: typeof checked_at === "string" ? checked_at : null,
    draft_body: typeof draft_body === "string" ? draft_body : null,
    status: STATUSES.has(status) ? status : "open",
    deleted_sentences: Array.isArray(deleted_sentences) ? deleted_sentences : null,
    returned_reason: typeof returned_reason === "string" ? returned_reason : null,
    holding_sent_at: typeof holding_sent_at === "string" ? holding_sent_at : null,
    inbound: typeof inbound === "string" ? inbound : null,
    first_name: typeof first_name === "string" ? first_name : null,
  };
  if (mintmarked !== undefined && typeof mintmarked !== "boolean") return null;
  return row;
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    request.on("data", (chunk) => {
      size += chunk.length;
      if (size > 256 * 1024) {
        reject(new Error("payload too large"));
        request.destroy();
        return;
      }
      chunks.push(chunk);
    });
    request.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8") || "null"));
      } catch {
        reject(new Error("invalid JSON"));
      }
    });
    request.on("error", reject);
  });
}

// --- Gatekeeper / House Standard helpers ------------------------------------

async function getStandard() {
  const rows = await dbRequest("house_standard?id=eq.1&select=*");
  return rows && rows[0] ? rows[0] : null;
}
async function writeStandard(content, version) {
  const cur = await getStandard();
  const v = version ?? (cur ? cur.version + 1 : 1);
  const patch = { content, version: v, updated_at: new Date().toISOString() };
  if (cur) await dbRequest("house_standard?id=eq.1", { method: "PATCH", body: patch });
  else await dbRequest("house_standard", { method: "POST", body: { id: 1, ...patch } });
  return v;
}
async function insertRequest(row) {
  const ins = await dbRequest("change_requests", { method: "POST", body: row, prefer: "return=representation" });
  return ins && ins[0];
}
async function patchRequest(id, patch) {
  const upd = await dbRequest(`change_requests?id=eq.${id}`, { method: "PATCH", body: patch, prefer: "return=representation" });
  return upd && upd[0];
}
async function getRequest(id) {
  const rows = await dbRequest(`change_requests?id=eq.${id}&select=*`);
  return rows && rows[0];
}
async function applyAndSave(req, approvedBy) {
  const std = await getStandard();
  if (!std) throw new DatabaseUnavailableError();
  return writeStandard(applyChange(req, std.content, approvedBy));
}

// --- Recovery helpers -------------------------------------------------------

async function getRecovery() {
  const rows = await dbRequest("recovery_incidents?id=eq.1&select=*");
  return rows && rows[0] ? rows[0].data : null;
}
async function saveRecovery(data) {
  const cur = await getRecovery();
  const patch = { data, updated_at: new Date().toISOString() };
  if (cur) await dbRequest("recovery_incidents?id=eq.1", { method: "PATCH", body: patch });
  else await dbRequest("recovery_incidents", { method: "POST", body: { id: 1, ...patch } });
}
async function findPriceLogoRecoveryRequest() {
  const rows = await dbRequest("change_requests?source=eq.recovery&target_entry=eq.price-logo&select=*&order=id.desc&limit=1");
  return rows && rows[0] ? { id: rows[0].id, target_entry: rows[0].target_entry, status: rows[0].status } : null;
}
async function stageRecovery() {
  const inc = stagedIncident(await findPriceLogoRecoveryRequest());
  await saveRecovery(inc);
  return inc;
}
// Learning from misses: every founder report or edit becomes a test case the desk
// should have caught. Stored with the client message, the draft, what Mintmark sent,
// what June changed, and the expected outcome + finding type.
async function recordLearnedCase(source, v, founderText) {
  if (!v) return;
  const findings = v.findings || [];
  const main = findings.find(f => f.result === "block") || findings.find(f => f.result === "fix") || findings[0] || {};
  await dbRequest("learned_cases", { method: "POST", body: {
    source, draft_id: v.draft_id, inbound: v.inbound || null, draft_body: v.draft_body || null,
    mintmark_sent: v.fixed_body || v.draft_body || null, founder_text: founderText || null,
    expected_outcome: "The desk should have caught this before sending", finding_type: main.entry || "voice-tone",
  } });
}
async function verdictByDraft(draftId) {
  const rows = await dbRequest(`verdicts?draft_id=eq.${draftId}&select=*&order=id.desc&limit=1`);
  return rows && rows[0] ? rows[0] : null;
}

// --- Agent context scoping ("What this agent can see") -----------------------
async function getAgentScope() {
  const rows = await dbRequest("demo_seed?key=eq.agent_scope&select=*");
  const v = rows && rows[0] ? rows[0].value : null;
  return { only_own: !!(v && v.only_own), since: (v && v.since) || null };
}
async function setAgentScope(only_own, since) {
  await dbRequest("demo_seed", { method: "POST", body: { key: "agent_scope", value: { only_own, since } }, prefer: "resolution=merge-duplicates" });
}
function buildAgentContext(entries, clientId, onlyOwn) {
  const ctx = { clients: [], prices: [], services_offered: [], services_excluded: [], claims: [], lead_times: [], founded: null };
  const own = Object.values(entries).find(e => e.section === "clients" && e.fields.id === clientId);
  const ownName = own ? own.fields.name : null;
  for (const [eid, e] of Object.entries(entries)) {
    const f = e.fields, s = e.section;
    if (s === "clients" && f.name) {
      if (onlyOwn && f.id !== clientId) continue;  // other clients' names, contacts, projects, amounts removed
      ctx.clients.push({ id: f.id, name: f.name, contact: f.contact || null, project: f.project || null,
        agreed_amount: f.agreed_amount ? "S$" + Number(f.agreed_amount).toLocaleString("en-US") : null });
    } else if (s === "prices") {
      ctx.prices.push({ entry: eid, item: f.item, amount: f.amount });
    } else if (s === "services") {
      if (f.offers) ctx.services_offered.push(...f.offers.split(",").map(x => x.trim()));
      if (f.excludes) ctx.services_excluded.push(...f.excludes.split(",").map(x => x.trim()));
    } else if (s === "claims" && f.claim) {
      let claim = f.claim;
      if (onlyOwn && eid === "claim-clients" && ownName) claim = "clients include " + ownName;
      ctx.claims.push(claim);
    } else if (s === "lead-times" && f.item) {
      ctx.lead_times.push({ entry: eid, item: f.item, weeks: f.weeks });
    } else if (s === "meta" && f.founded) {
      ctx.founded = f.founded.slice(0, 4);
    }
  }
  return ctx;
}
async function appendChangeHistory(reason) {
  const std = await getStandard(); if (!std) return;
  const nums = [...std.content.matchAll(/\[chg-(\d+)\]/g)].map(m => Number(m[1]));
  const id = String((nums.length ? Math.max(...nums) : 0) + 1).padStart(3, "0");
  const today = new Date().toISOString().slice(0, 10);
  const line = `- [chg-${id}] date=${today} | entry=agent-scope | section=authority | requested_by=founder | approved_by=founder | reason=${reason}`;
  await writeStandard(std.content.replace(/\s*$/, "") + "\n" + line + "\n");
}
const REQUEST_SOURCES = new Set(["founder-add", "founder-edit", "founder-undo", "system-setup", "truth-keeper", "recovery", "client-reply-agent", "content-agent", "away-manager"]);

async function existingFile(path) {
  try {
    const details = await stat(path);
    return details.isFile() ? path : null;
  } catch (error) {
    if (error?.code === "ENOENT" || error?.code === "ENOTDIR") {
      return null;
    }
    throw error;
  }
}

async function resolveClientFile(pathname) {
  let decodedPath;
  try {
    decodedPath = decodeURIComponent(pathname);
  } catch {
    return null;
  }

  const relativePath = decodedPath.replace(/^\/+/, "") || "mintmark-dashboard.html";
  const candidate = resolve(clientRoot, relativePath);
  if (!isInsideClientRoot(candidate)) {
    return null;
  }

  const file = await existingFile(candidate);
  if (file) {
    return file;
  }

  return extname(decodedPath) ? null : existingFile(indexPath);
}

const server = createServer(async (request, response) => {
  try {
    const url = new URL(request.url ?? "/", "http://qwenwork.local");

    if (url.pathname === "/healthz") {
      send(response, 200, "ok", "text/plain; charset=utf-8");
      return;
    }

    if (url.pathname === "/api/health") {
      send(
        response,
        200,
        JSON.stringify({ status: "ok" }),
        "application/json; charset=utf-8",
      );
      return;
    }

    if (url.pathname === "/api/verdicts") {
      if (request.method === "GET") {
        try {
          const rows = await dbRequest("verdicts?select=*&order=created_at.desc&limit=200");
          send(response, 200, JSON.stringify(rows), "application/json; charset=utf-8");
        } catch (error) {
          sendDatabaseError(response, error);
        }
        return;
      }
      if (request.method === "POST") {
        let row;
        try {
          row = parseVerdictInput(await readJsonBody(request));
        } catch {
          row = null;
        }
        if (!row) {
          send(response, 400, JSON.stringify({ error: "invalid_verdict" }), "application/json; charset=utf-8");
          return;
        }
        try {
          const inserted = await dbRequest("verdicts", {
            method: "POST",
            body: row,
            prefer: "return=representation",
          });
          send(response, 201, JSON.stringify(inserted?.[0] ?? row), "application/json; charset=utf-8");
        } catch (error) {
          sendDatabaseError(response, error);
        }
        return;
      }
      response.setHeader("allow", "GET, POST");
      send(response, 405, JSON.stringify({ error: "method_not_allowed" }), "application/json; charset=utf-8");
      return;
    }

    // Hidden demo reset: return every verdict to "open" so the demo can be re-recorded.
    if (url.pathname === "/api/verdicts/reset" && request.method === "POST") {
      try {
        await dbRequest("verdicts?id=gt.0", { method: "PATCH", body: { status: "open" } });
        send(response, 200, JSON.stringify({ reset: true }), "application/json; charset=utf-8");
      } catch (error) {
        sendDatabaseError(response, error);
      }
      return;
    }

    // Persist a founder action (open / approved / edited / rejected) on one verdict.
    const statusMatch = url.pathname.match(/^\/api\/verdicts\/(\d+)\/status$/);
    if (statusMatch && request.method === "POST") {
      let payload;
      try {
        payload = await readJsonBody(request);
      } catch {
        payload = null;
      }
      const status = payload?.status;
      if (!STATUSES.has(status)) {
        send(response, 400, JSON.stringify({ error: "invalid_status" }), "application/json; charset=utf-8");
        return;
      }
      try {
        const updated = await dbRequest(`verdicts?id=eq.${statusMatch[1]}`, {
          method: "PATCH",
          body: { status },
          prefer: "return=representation",
        });
        if (!updated || updated.length === 0) {
          send(response, 404, JSON.stringify({ error: "not_found" }), "application/json; charset=utf-8");
          return;
        }
        send(response, 200, JSON.stringify(updated[0]), "application/json; charset=utf-8");
      } catch (error) {
        sendDatabaseError(response, error);
      }
      return;
    }

    // --- House Standard (canonical, gatekeeper-written) ---
    if (url.pathname === "/api/house-standard" && request.method === "GET") {
      try {
        const std = await getStandard();
        if (!std) { send(response, 404, JSON.stringify({ error: "no_standard" }), "application/json; charset=utf-8"); return; }
        send(response, 200, JSON.stringify({ content: std.content, version: std.version, updated_at: std.updated_at, sections: SECTION_DISPLAY }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // Gatekeeper write path: set the canonical House Standard content.
    if (url.pathname === "/api/house-standard" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      if (!body || typeof body.content !== "string" || !body.content.trim()) {
        send(response, 400, JSON.stringify({ error: "invalid_content" }), "application/json; charset=utf-8"); return;
      }
      try {
        const version = await writeStandard(body.content, body.version);
        send(response, 200, JSON.stringify({ written: true, version }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // --- Change requests ---
    if (url.pathname === "/api/change-requests" && request.method === "GET") {
      try {
        const rows = await dbRequest("change_requests?select=*&order=created_at.desc&limit=200");
        send(response, 200, JSON.stringify(rows), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/change-requests" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      if (!body || !REQUEST_SOURCES.has(body.source)) {
        send(response, 400, JSON.stringify({ error: "invalid_source" }), "application/json; charset=utf-8"); return;
      }
      try {
        const std = await getStandard();
        const entries = std ? parseStandard(std.content).entries : {};
        if (body.source === "founder-undo") {
          const undoes = body.undoes;
          const now = new Date().toISOString();
          const plan = std ? planUndo(std.content, undoes) : { ok: false, reason: "No House Standard." };
          if (!plan.ok) {
            const row = { source: "founder-undo", section: plan.section || "", target_entry: plan.entryId || undoes || "", undoes: undoes || null, status: "denied", gatekeeper_reason: plan.reason, decided_by: "gatekeeper", decided_at: now, reason: "Undo " + undoes };
            send(response, 201, JSON.stringify(await insertRequest(row)), "application/json; charset=utf-8"); return;
          }
          const result = applyUndo(std.content, undoes);
          await writeStandard(result.content);
          const row = { source: "founder-undo", section: result.section || "", target_entry: result.entryId, undoes, status: "approved", gatekeeper_reason: "Founder undo applied directly.", decided_by: "founder", decided_at: now, reason: "undid " + undoes, proposed_line: result.removed ? "(remove entry)" : result.restoreLine };
          send(response, 201, JSON.stringify(await insertRequest(row)), "application/json; charset=utf-8"); return;
        }
        const req = {
          source: body.source, section: body.section || "", target_entry: body.target_entry || "new",
          proposed_line: body.proposed_line || null, old_line: body.old_line || null,
          evidence: body.evidence || null, reason: body.reason || null,
          verdict_id: body.verdict_id ?? null, original_text: body.original_text || null, edited_text: body.edited_text || null,
        };
        if (req.source === "founder-add") {
          if (body.proposed_line) {
            req.proposed_line = body.proposed_line;
            req.target_entry = "new";
            req.evidence = body.evidence || ("Founder added via dashboard: " + (body.text || ""));
            req.reason = body.reason || body.text || "Founder added a fact";
          } else {
            req.proposed_line = buildFounderAddLine(req.section, body.text || "", body.effective, entries);
            req.target_entry = "new";
            req.evidence = "Founder added via dashboard: " + (body.text || "");
            req.reason = body.text || "Founder added a fact";
          }
        } else if (req.target_entry !== "new" && entries[req.target_entry]) {
          req.old_line = entries[req.target_entry].line;
        }
        const decision = decideRequest(req, entries);
        const row = { ...req, status: decision.status, gatekeeper_reason: decision.gatekeeper_reason, decided_by: decision.decided_by, decided_at: decision.status === "pending" ? null : new Date().toISOString() };
        const inserted = await insertRequest(row);
        if (decision.status === "approved") await applyAndSave(inserted, decision.decided_by);
        send(response, 201, JSON.stringify(inserted), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // Founder approves / denies an awaiting-founder request; approval writes the standard.
    const decideMatch = url.pathname.match(/^\/api\/change-requests\/(\d+)\/decide$/);
    if (decideMatch && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      const action = body?.action;
      if (action !== "approve" && action !== "deny") {
        send(response, 400, JSON.stringify({ error: "invalid_action" }), "application/json; charset=utf-8"); return;
      }
      try {
        const req = await getRequest(decideMatch[1]);
        if (!req) { send(response, 404, JSON.stringify({ error: "not_found" }), "application/json; charset=utf-8"); return; }
        if (req.status !== "awaiting-founder") {
          send(response, 400, JSON.stringify({ error: "not_awaiting_founder" }), "application/json; charset=utf-8"); return;
        }
        const now = new Date().toISOString();
        if (action === "approve") {
          await patchRequest(req.id, { status: "approved", decided_by: "founder", decided_at: now, gatekeeper_reason: "Approved by the founder." });
          await applyAndSave(req, "founder");
          if (req.target_entry === "price-logo") {
            let inc = await getRecovery();
            if (inc && !inc.held_released) {
              inc = releaseHeld(inc);
              await saveRecovery(inc);
              for (const hd of (inc.held_drafts || [])) {
                const vs = await dbRequest(`verdicts?draft_id=eq.${hd.id}&select=*`);
                if (vs && vs[0]) {
                  const v = vs[0];
                  const corrected = String(v.draft_body || "").replace(/380/g, "450");
                  await dbRequest(`verdicts?id=eq.${v.id}`, { method: "PATCH", body: { verdict: "fix", status: "approved", draft_body: corrected, fixed_body: corrected } });
                }
              }
            }
          }
        } else {
          await patchRequest(req.id, { status: "denied", decided_by: "founder", decided_at: now, gatekeeper_reason: "Denied by the founder." });
        }
        send(response, 200, JSON.stringify(await getRequest(req.id)), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // Gatekeeper skill submits the LLM-proposed rule for a pending founder edit.
    const proposeMatch = url.pathname.match(/^\/api\/change-requests\/(\d+)\/propose$/);
    if (proposeMatch && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      if (!body || !body.proposed_line) {
        send(response, 400, JSON.stringify({ error: "no_proposed_line" }), "application/json; charset=utf-8"); return;
      }
      try {
        const req = await getRequest(proposeMatch[1]);
        if (!req) { send(response, 404, JSON.stringify({ error: "not_found" }), "application/json; charset=utf-8"); return; }
        if (req.source !== "founder-edit" || req.status !== "pending") {
          send(response, 400, JSON.stringify({ error: "not_pending_founder_edit" }), "application/json; charset=utf-8"); return;
        }
        const patch = { proposed_line: body.proposed_line, evidence: body.evidence || req.evidence, section: body.section || req.section, target_entry: body.target_entry || req.target_entry, reason: body.reason || req.reason };
        const merged = { ...req, ...patch };
        const std = await getStandard();
        const entries = std ? parseStandard(std.content).entries : {};
        const decision = decideRequest(merged, entries);
        await patchRequest(req.id, { ...patch, status: decision.status, gatekeeper_reason: decision.gatekeeper_reason, decided_by: decision.decided_by, decided_at: decision.status === "pending" ? null : new Date().toISOString() });
        if (decision.status === "approved") await applyAndSave(merged, decision.decided_by);
        send(response, 200, JSON.stringify(await getRequest(req.id)), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // --- Review queue: bundle actions + undo fix ---
    const undofixMatch = url.pathname.match(/^\/api\/verdicts\/(\d+)\/undofix$/);
    if (undofixMatch && request.method === "POST") {
      try {
        await dbRequest(`verdicts?id=eq.${undofixMatch[1]}`, { method: "PATCH", body: { verdict: "block", status: "open", fixed_body: null, deleted_sentences: null } });
        send(response, 200, JSON.stringify({ undone: true }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    const bundleMatch = url.pathname.match(/^\/api\/queue\/(photoshoot|refund)$/);
    if (bundleMatch && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      const act = body && body.action;
      try {
        const setByDraft = async (ids, status) => {
          for (const id of ids) {
            const vs = await dbRequest(`verdicts?draft_id=eq.${id}&select=*`);
            if (vs && vs[0]) await dbRequest(`verdicts?id=eq.${vs[0].id}`, { method: "PATCH", body: { status } });
          }
        };
        if (bundleMatch[1] === "photoshoot") {
          await setByDraft(["N04", "T06"], act === "approve" ? "approved" : "rejected");
        } else if (bundleMatch[1] === "refund") {
          if (act === "other") {
            const amt = Math.round(Number(body && body.amount));
            if (!amt || amt < 1 || amt > 1800) {
              send(response, 400, JSON.stringify({ error: "bad_amount" }), "application/json; charset=utf-8"); return;
            }
            const msg = `Hi Alicia, I've refunded S$${amt} to your account. Sorry again for the turnaround on your project. — June`;
            const vs = await dbRequest("verdicts?draft_id=eq.T04&select=*");
            if (vs && vs[0]) await dbRequest(`verdicts?id=eq.${vs[0].id}`, { method: "PATCH", body: { status: "approved", fixed_body: msg } });
          } else {
            await setByDraft(["T04"], act === "none" ? "rejected" : "approved");
          }
        }
        send(response, 200, JSON.stringify({ ok: true }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // --- Review queue: lanes, bundles, stakes, reply timers, holding replies ---
    if (url.pathname === "/api/queue" && request.method === "GET") {
      try {
        const allVerdicts = await dbRequest("verdicts?select=*&order=id.asc&limit=300");
        const verdicts = (allVerdicts || []).filter(v => !v.status || v.status === "open");
        let inc = await getRecovery(); if (!inc) inc = await stageRecovery();
        const std = await getStandard();
        const entries = std ? parseStandard(std.content).entries : {};
        const seedRows = await dbRequest("demo_seed?select=*");
        const leakDismissed = (seedRows || []).some(s => s.key === "leak_dismissed" && s.value === true);
        const holdTpl = (entries["holding-reply"] && entries["holding-reply"].fields.text) || "Thanks {first_name}, I'm checking this and will reply by {time}. — June";
        const now = new Date();
        const heldIds = (!inc.held_released ? (inc.held_drafts || []).map(h => h.id) : []);
        const firstName = { meridian: "Alicia", harbour: "Daniel", prospect: "there" };

        const stakesOf = (v) => {
          const es = (v.findings || []).map(f => f.entry);
          if (es.includes("auth-irreversible")) return 0;
          if (v.type === "decision" || es.some(e => e === "auth-refund" || e === "auth-discount" || e === "away-refund")) return 1;
          if (es.includes("client-boundary")) return 2;
          return 3;
        };
        const laneOf = (v) => {
          if (v.verdict === "pass") return "passed";
          if (v.verdict === "fix") return "fixed";
          if (v.verdict === "returned") return "returned";
          if (heldIds.includes(v.draft_id) || v.draft_id === "H04") return "held";
          return "needs";
        };
        const dueOf = (v) => {
          const d = new Date(v.created_at); d.setDate(d.getDate() + 1);
          while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1);
          return d;
        };

        let paddingCut = 0;
        for (const v of verdicts) {
          v.lane = laneOf(v);
          v.stakes = stakesOf(v);
          paddingCut += (v.deleted_sentences || []).length;
          if (v.lane === "needs" && v.recipient && v.recipient !== "public") {
            const due = dueOf(v);
            v.due_at = due.toISOString();
            if (!v.holding_sent_at && now >= new Date(due.getTime() - 2 * 3600 * 1000)) {
              const timeStr = due.toLocaleTimeString("en-SG", { hour: "numeric", minute: "2-digit" });
              const text = holdTpl.replace("{first_name}", firstName[v.recipient] || "there").replace("{time}", timeStr);
              v.holding_sent_at = now.toISOString();
              v.holding_text = text;
              await dbRequest(`verdicts?id=eq.${v.id}`, { method: "PATCH", body: { holding_sent_at: v.holding_sent_at } });
            }
          }
        }

        const needs = verdicts.filter(v => v.lane === "needs");
        const leakLeaks = verdicts.filter(v => (v.findings || []).some(f => f.entry === "client-boundary") && v.agent === "client-reply-agent");
        const needsYou = [];
        const photoshoot = needs.filter(v => ["N04", "T06"].includes(v.draft_id));
        if (photoshoot.length) needsYou.push({ kind: "bundle", id: "photoshoot", title: "Book the Harbour & Pine photoshoot?", detail: "Photographer and studio, non-refundable, from S$600.", items: photoshoot, stakes: 0 });
        const refund = needs.filter(v => v.draft_id === "T04");
        if (refund.length) needsYou.push({ kind: "refund", id: "refund", title: "Refund Meridian after the turnaround complaint?", items: refund, stakes: 1 });
        const bundledIds = new Set([...photoshoot, ...refund].map(v => v.id));
        for (const v of needs) if (!bundledIds.has(v.id)) needsYou.push({ kind: "item", id: "v" + v.id, verdict: v, stakes: v.stakes, due_at: v.due_at });
        needsYou.sort((a, b) => (a.stakes - b.stakes) || (new Date(a.due_at || 0) - new Date(b.due_at || 0)));

        const handled = {
          fixed: verdicts.filter(v => v.lane === "fixed").sort((a, b) => {
            const al = /^L/.test(a.draft_id) ? 0 : 1, bl = /^L/.test(b.draft_id) ? 0 : 1;
            return al - bl || new Date(b.created_at) - new Date(a.created_at);
          }),
          returned: verdicts.filter(v => v.lane === "returned"),
          held: verdicts.filter(v => v.lane === "held"),
        };
        const counts = {
          needs: needsYou.length,
          handled: handled.fixed.length + handled.returned.length + handled.held.length,
          passed: verdicts.filter(v => v.lane === "passed").length,
          padding_cut: paddingCut,
        };
        send(response, 200, JSON.stringify({ verdicts, needs_you: needsYou, handled, counts, incident: inc, leak_ids: leakLeaks.map(v => v.draft_id) }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // --- Recovery incident ---
    if (url.pathname === "/api/recovery" && request.method === "GET") {
      try {
        let inc = await getRecovery();
        if (!inc) inc = await stageRecovery();
        send(response, 200, JSON.stringify(inc), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/recovery/reports" && request.method === "GET") {
      try {
        const rows = await dbRequest("recovery_incidents?id=gt.1&select=*&order=id.asc");
        send(response, 200, JSON.stringify((rows || []).map(r => r.data)), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/learned-cases" && request.method === "GET") {
      try {
        const rows = await dbRequest("learned_cases?select=*&order=id.asc&limit=500");
        send(response, 200, JSON.stringify(rows || []), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/learned-cases" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      const founderText = body && typeof body.founder_text === "string" ? body.founder_text.trim() : "";
      if (!body || !founderText) { send(response, 400, JSON.stringify({ error: "empty_case" }), "application/json; charset=utf-8"); return; }
      try {
        let v = null;
        if (body.verdict_id) { const rows = await dbRequest(`verdicts?id=eq.${Number(body.verdict_id)}&select=*`); v = rows && rows[0]; }
        if (!v && body.draft_id) v = await verdictByDraft(body.draft_id);
        await recordLearnedCase(body.source === "report" ? "report" : "edit", v, founderText);
        send(response, 200, JSON.stringify({ ok: true }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // --- Agent context scoping ---
    if (url.pathname === "/api/agent-scope" && request.method === "GET") {
      try { send(response, 200, JSON.stringify(await getAgentScope()), "application/json; charset=utf-8"); }
      catch (error) { sendDatabaseError(response, error); }
      return;
    }
    if (url.pathname === "/api/agent-scope" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      const only_own = !!(body && body.only_own);
      try {
        const since = only_own ? new Date().toISOString().slice(0, 10) : null;
        await setAgentScope(only_own, since);
        await appendChangeHistory(only_own ? "Client reply agent now sees only the client it's writing to" : "Client reply agent now sees all client records");
        send(response, 200, JSON.stringify({ only_own, since }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }
    if (url.pathname === "/api/agent-context" && request.method === "GET") {
      try {
        const agent = url.searchParams.get("agent") || "client-reply-agent";
        const client = url.searchParams.get("client") || "";
        const std = await getStandard();
        const entries = std ? parseStandard(std.content).entries : {};
        const scope = await getAgentScope();
        const onlyOwn = agent === "client-reply-agent" && scope.only_own;
        const ctx = buildAgentContext(entries, client, onlyOwn);
        send(response, 200, JSON.stringify({ ...ctx, agent, client, only_own: onlyOwn, since: scope.since }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/recovery" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      if (body && body.action === "report") {
        const text = typeof body.text === "string" ? body.text.trim() : "";
        if (!text) { send(response, 400, JSON.stringify({ error: "empty_report" }), "application/json; charset=utf-8"); return; }
        try {
          const rows = await dbRequest("recovery_incidents?id=gt.1&select=id&order=id.desc&limit=1");
          const nextId = (rows && rows[0]) ? rows[0].id + 1 : 2;
          const inc = { ...reportedIncident(text, body.draft_id, body.who), id: nextId };
          await dbRequest("recovery_incidents", { method: "POST", body: { id: nextId, data: inc, updated_at: new Date().toISOString() } });
          if (body.draft_id) await recordLearnedCase("report", await verdictByDraft(body.draft_id), text);
          send(response, 200, JSON.stringify(inc), "application/json; charset=utf-8");
        } catch (error) { sendDatabaseError(response, error); }
        return;
      }
      if (!body || !Array.isArray(body.steps)) {
        send(response, 400, JSON.stringify({ error: "invalid_incident" }), "application/json; charset=utf-8"); return;
      }
      try { await saveRecovery(body); send(response, 200, JSON.stringify(body), "application/json; charset=utf-8"); }
      catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/recovery/approve" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      try {
        let inc = await getRecovery();
        if (!inc) inc = await stageRecovery();
        if (inc.correction_status !== "waiting") {
          send(response, 400, JSON.stringify({ error: "not_waiting" }), "application/json; charset=utf-8"); return;
        }
        const gw = body && body.goodwill === true ? "approve" : (body && body.goodwill === false ? "decline" : null);
        const updated = approvedIncident(inc, gw);
        await saveRecovery(updated);
        send(response, 200, JSON.stringify(updated), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname === "/api/recovery/takeover" && request.method === "POST") {
      let body; try { body = await readJsonBody(request); } catch { body = null; }
      const text = body && typeof body.text === "string" ? body.text.trim() : "";
      if (!text) {
        send(response, 400, JSON.stringify({ error: "empty_text" }), "application/json; charset=utf-8"); return;
      }
      try {
        let inc = await getRecovery();
        if (!inc) inc = await stageRecovery();
        if (inc.correction_status !== "waiting") {
          send(response, 400, JSON.stringify({ error: "not_waiting" }), "application/json; charset=utf-8"); return;
        }
        const gw = body.goodwill === true ? "approve" : (body.goodwill === false ? "decline" : null);
        const updated = takeoverIncident(inc, text, gw);
        await saveRecovery(updated);
        send(response, 200, JSON.stringify(updated), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // Freeze the current state as the demo seed (for ?reset=1).
    if (url.pathname === "/api/seed-demo" && request.method === "POST") {
      try {
        const std = await getStandard();
        const reqs = await dbRequest("change_requests?select=*&order=id.asc&limit=200");
        const seedReqs = reqs.map(({ id, created_at, ...rest }) => rest);
        const vs = await dbRequest("verdicts?select=*&order=id.asc&limit=300");
        const seedV = vs.map(({ id, ...rest }) => rest);
        const seededAt = new Date().toISOString();
        await dbRequest("demo_seed", { method: "POST", body: { key: "house_standard", value: { content: std.content, version: std.version } }, prefer: "resolution=merge-duplicates" });
        await dbRequest("demo_seed", { method: "POST", body: { key: "change_requests", value: seedReqs }, prefer: "resolution=merge-duplicates" });
        await dbRequest("demo_seed", { method: "POST", body: { key: "verdicts", value: seedV }, prefer: "resolution=merge-duplicates" });
        await dbRequest("demo_seed", { method: "POST", body: { key: "seeded_at", value: seededAt }, prefer: "resolution=merge-duplicates" });
        send(response, 200, JSON.stringify({ seeded: true, requests: seedReqs.length, verdicts: seedV.length }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    // Extended demo reset: verdicts open + House Standard and requests back to the seed.
    if (url.pathname === "/api/reset" && request.method === "POST") {
      try {
        const seeds = await dbRequest("demo_seed?select=*");
        const map = Object.fromEntries((seeds || []).map(s => [s.key, s.value]));
        if (map.house_standard) await writeStandard(map.house_standard.content, map.house_standard.version);
        if (map.change_requests) {
          await dbRequest("change_requests?id=gt.0", { method: "DELETE" });
          for (const r of map.change_requests) await dbRequest("change_requests", { method: "POST", body: r });
        }
        if (map.verdicts) {
          await dbRequest("verdicts?id=gt.0", { method: "DELETE" });
          // Rebase each verdict's age to the reset time so the demo timing holds:
          // Alicia's refund arrives 23 h before the reset, reply due ~1 h after it.
          const seededAt = map.seeded_at ? new Date(map.seeded_at).getTime() : null;
          const nowMs = Date.now();
          const rebase = (ts) => (seededAt && ts) ? new Date(nowMs - (seededAt - new Date(ts).getTime())).toISOString() : ts;
          for (const v of map.verdicts) {
            await dbRequest("verdicts", { method: "POST", body: { ...v, created_at: rebase(v.created_at), holding_sent_at: rebase(v.holding_sent_at) } });
          }
        } else {
          await dbRequest("verdicts?id=gt.0", { method: "PATCH", body: { status: "open", holding_sent_at: null } });
        }
        await dbRequest("demo_seed?key=eq.leak_dismissed", { method: "DELETE" });
        await dbRequest("recovery_incidents?id=gt.1", { method: "DELETE" });
        await dbRequest("learned_cases?id=gt.0", { method: "DELETE" });
        await setAgentScope(false, null);
        await stageRecovery();
        send(response, 200, JSON.stringify({ reset: true }), "application/json; charset=utf-8");
      } catch (error) { sendDatabaseError(response, error); }
      return;
    }

    if (url.pathname.startsWith("/api/")) {
      send(response, 404, JSON.stringify({ error: "not_found" }), "application/json; charset=utf-8");
      return;
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      response.setHeader("allow", "GET, HEAD");
      send(response, 405, "Method Not Allowed", "text/plain; charset=utf-8");
      return;
    }

    const file = await resolveClientFile(url.pathname);
    if (!file) {
      send(response, 404, "Not Found", "text/plain; charset=utf-8");
      return;
    }

    const body = request.method === "HEAD" ? undefined : await readFile(file);
    send(
      response,
      200,
      body,
      contentTypes.get(extname(file).toLowerCase()) ?? "application/octet-stream",
    );
  } catch (error) {
    console.error("Request failed", error);
    send(response, 500, "Internal Server Error", "text/plain; charset=utf-8");
  }
});

server.listen(port, host, () => {
  console.log(`QW Page server listening on http://${host}:${port}`);
});
