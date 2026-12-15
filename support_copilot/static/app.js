"use strict";

const state = {
  contextId: "alice",
  currentDraft: null,
  requests: new Map(),
  busy: false,
  conflict: null,
};

const els = {
  contextSelect: document.getElementById("context-select"),
  metaBusinessDate: document.getElementById("meta-business-date"),
  metaKbRev: document.getElementById("meta-kb-rev"),
  metaProvider: document.getElementById("meta-provider"),
  askForm: document.getElementById("ask-form"),
  questionInput: document.getElementById("question-input"),
  orderIdInput: document.getElementById("order-id-input"),
  retrievalSelect: document.getElementById("retrieval-select"),
  btnAsk: document.getElementById("btn-ask"),
  btnLookupOrder: document.getElementById("btn-lookup-order"),
  alertBox: document.getElementById("alert-box"),
  draftStatusBadge: document.getElementById("draft-status-badge"),
  workflowStateBadge: document.getElementById("workflow-state-badge"),
  draftRevisionPill: document.getElementById("draft-revision-pill"),
  draftKbRevPill: document.getElementById("draft-kbrev-pill"),
  draftRetrievalPill: document.getElementById("draft-retrieval-pill"),
  draftIdLabel: document.getElementById("draft-id-label"),
  editedWarning: document.getElementById("edited-warning"),
  nextStep: document.getElementById("next-step"),
  draftText: document.getElementById("draft-text"),
  btnToggleOriginal: document.getElementById("btn-toggle-original"),
  originalTextBox: document.getElementById("original-text-box"),
  reviewReason: document.getElementById("review-reason"),
  btnSaveReview: document.getElementById("btn-save-review"),
  btnDiscardReview: document.getElementById("btn-discard-review"),
  draftChange: document.getElementById("draft-change"),
  conflictBox: document.getElementById("conflict-box"),
  conflictMessage: document.getElementById("conflict-message"),
  conflictText: document.getElementById("conflict-text"),
  btnReloadDraft: document.getElementById("btn-reload-draft"),
  btnRecreate: document.getElementById("btn-recreate"),
  handoffQueue: document.getElementById("handoff-queue"),
  handoffNote: document.getElementById("handoff-note"),
  btnApprove: document.getElementById("btn-approve"),
  btnHandoff: document.getElementById("btn-handoff"),
  btnHandoffReplay: document.getElementById("btn-handoff-replay"),
  ticketBox: document.getElementById("ticket-box"),
  ticketDetails: document.getElementById("ticket-details"),
  auditList: document.getElementById("audit-list"),
  orderSnapshotBox: document.getElementById("order-snapshot-box"),
  manualOrderCard: document.getElementById("manual-order-card"),
  manualOrderBox: document.getElementById("manual-order-box"),
  claimsList: document.getElementById("claims-list"),
  liveSourceViewer: document.getElementById("live-source-viewer"),
  liveSourceTitle: document.getElementById("live-source-title"),
  liveSourceMeta: document.getElementById("live-source-meta"),
  liveSourceText: document.getElementById("live-source-text"),
  sourceWarning: document.getElementById("source-warning"),
  draftsList: document.getElementById("drafts-list"),
  knowledgeList: document.getElementById("knowledge-list"),
};

// Only the newest request for a given panel may write to it. Clearing the
// tokens on a context switch also covers Alice -> Carol -> Alice.
function beginRequest(panel) {
  const token = Symbol(panel);
  state.requests.set(panel, token);
  return () => state.requests.get(panel) === token;
}

function clearChildren(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function addTextEl(parent, tag, text, className = "") {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.textContent = text;
  parent.appendChild(el);
  return el;
}

function showAlert(message, kind = "info", action = "") {
  if (!message) {
    els.alertBox.className = "alert hidden";
    els.alertBox.textContent = "";
    return;
  }
  const local = {review: els.btnSaveReview, approve: els.btnApprove, handoff: els.btnHandoff}[action];
  if (local) local.closest(".workflow-block").appendChild(els.alertBox);
  else document.getElementById("draft-card").before(els.alertBox);
  els.alertBox.setAttribute("role", kind === "error" ? "alert" : "status");
  els.alertBox.className = kind === "error" ? "alert alert-error" : "alert alert-info";
  els.alertBox.textContent = message;
}

async function apiRequest(path, options = {}) {
  const headers = {
    "X-Demo-Context": state.contextId,
    ...(options.headers || {}),
  };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(path, { ...options, headers });
  const payload = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const detail = payload.detail;
    const msg =
      (detail && typeof detail === "object" && (detail.message || detail.error)) ||
      (typeof detail === "string" ? detail : `HTTP ${resp.status}`);
    const code = detail && typeof detail === "object" ? detail.error : "HTTP_ERROR";
    const err = new Error(code ? `${code}: ${msg}` : msg);
    err.status = resp.status;
    err.code = code;
    throw err;
  }
  return payload;
}

function renderOrderSnapshot(snapshot, box = els.orderSnapshotBox) {
  clearChildren(box);
  if (!snapshot) {
    addTextEl(box, "p", "No order data attached.", "muted");
    return;
  }
  const dl = document.createElement("dl");
  dl.className = "kv-list";
  const rows = [
    ["order_id", snapshot.order_id],
    ["status", snapshot.status],
    ["total", `${snapshot.total} ${snapshot.currency}`],
    ["tracking", snapshot.tracking || "Not recorded"],
    ["eta (estimated)", snapshot.eta ? `${snapshot.eta} (estimated, not guaranteed)` : "Not available"],
    ["updated_at", snapshot.updated_at],
    ["observed_at", snapshot.observed_at],
  ];
  for (const [k, v] of rows) {
    addTextEl(dl, "dt", k);
    addTextEl(dl, "dd", String(v));
  }
  box.appendChild(dl);

  const itemsTitle = addTextEl(box, "p", "Items:", "hint");
  itemsTitle.style.marginTop = "8px";
  const ul = document.createElement("ul");
  ul.style.margin = "4px 0 0";
  ul.style.paddingLeft = "18px";
  ul.style.fontSize = "0.82rem";
  for (const item of snapshot.items || []) {
    addTextEl(ul, "li", `${item.name} (${item.sku}) x${item.qty} — ${item.unit_price} ${snapshot.currency}`);
  }
  box.appendChild(ul);
}

function clearManualOrder() {
  state.requests.delete("manual");
  els.manualOrderBox.replaceChildren();
  els.manualOrderCard.classList.add("hidden");
}

function clearSource() {
  state.requests.delete("source");
  els.liveSourceViewer.classList.add("hidden");
  els.sourceWarning.classList.add("hidden");
  els.liveSourceTitle.textContent = "";
  els.liveSourceMeta.textContent = "";
  els.liveSourceText.textContent = "";
}

async function inspectSourceChunk(chunkId) {
  clearSource();
  const current = beginRequest("source");
  els.liveSourceViewer.classList.remove("hidden");
  els.liveSourceTitle.textContent = `Inspecting source: ${chunkId}`;
  els.liveSourceMeta.textContent = "";
  els.liveSourceText.textContent = "";

  if (chunkId.startsWith("order:")) {
    const orderId = chunkId.slice("order:".length);
    try {
      const order = await apiRequest(`/api/orders/${encodeURIComponent(orderId)}`);
      if (!current()) return;
      els.liveSourceTitle.textContent = `Authorized order source: ${order.order_id}`;
      els.liveSourceMeta.textContent = `Status: ${order.status} | Verified at: ${order.observed_at}`;
      els.liveSourceText.textContent = JSON.stringify(order, null, 2);
    } catch (err) {
      if (!current()) return;
      els.liveSourceTitle.textContent = `Unable to access source ${chunkId}`;
      els.liveSourceMeta.textContent = err.message;
    }
    return;
  }

  try {
    const chunk = await apiRequest(`/api/sources/${encodeURIComponent(chunkId)}`);
    if (!current()) return;
    els.sourceWarning.classList.remove("hidden");
    els.liveSourceTitle.textContent = `${chunk.title} (v${chunk.version})`;
    els.liveSourceMeta.textContent = `doc_id=${chunk.doc_id} | tenant=${chunk.tenant_id} | effective: ${chunk.effective_from}..${chunk.effective_to || "present"} | hash=${chunk.content_hash}`;
    els.liveSourceText.textContent = chunk.text;
  } catch (err) {
    if (!current()) return;
    els.liveSourceTitle.textContent = `Source is no longer active: ${chunkId}`;
    els.liveSourceMeta.textContent = err.message;
    els.liveSourceText.textContent = "This chunk ID was revoked, its content changed (hash mismatch), or it is outside the current store scope.";
  }
}

function renderClaimsAndSources(draft) {
  clearChildren(els.claimsList);
  clearSource();

  if (!draft) {
    addTextEl(els.claimsList, "p", "No draft yet.", "muted");
    return;
  }

  const claims = draft.claims || [];
  const sources = new Map((draft.sources || []).map(src => [src.chunk_id, src]));
  if (claims.length === 0) {
    addTextEl(els.claimsList, "p", "This draft has no cited claims yet.", "muted");
  } else {
    addTextEl(els.claimsList, "p", "Claims in original draft", "hint");
    for (const claim of claims) {
      const box = document.createElement("div");
      box.className = "claim-item answer-claim";
      addTextEl(box, "div", claim.text);
      const srcWrap = document.createElement("div");
      for (const sid of claim.source_ids || []) {
        const src = sources.get(sid);
        const order = draft.order_snapshot;
        const label = src ? `${src.title} (v${src.version})`
          : order?.source_id === sid ? `Order ${order.order_id} · ${order.observed_at}` : sid;
        const btn = addTextEl(srcWrap, "button", label, "source-btn");
        btn.title = sid;
        btn.type = "button";
        btn.addEventListener("click", () => inspectSourceChunk(sid));
        const excerpt = claim.excerpts?.[sid];
        if (excerpt === claim.text) {
          addTextEl(srcWrap, "span", src ? "Verbatim quote" : "Snapshot at lookup", "hint");
        } else if (excerpt) {
          addTextEl(srcWrap, "blockquote", excerpt, "claim-excerpt");
        }
      }
      box.appendChild(srcWrap);
      els.claimsList.appendChild(box);
    }
  }

  if ((draft.sources || []).length > 0) {
    addTextEl(els.claimsList, "p", "All retrieved documents, including uncited hits", "hint");
    for (const src of draft.sources) {
      const box = document.createElement("div");
      box.className = "claim-item";
      const header = addTextEl(
        box,
        "div",
        `${src.title} (v${src.version})${src.is_excerpt ? " · Suspect note trimmed for review" : ""}`
      );
      header.style.fontWeight = "600";
      if (src.is_excerpt) addTextEl(box, "p", src.text);
      const btn = addTextEl(box, "button", src.chunk_id, "source-btn");
      btn.type = "button";
      btn.addEventListener("click", () => inspectSourceChunk(src.chunk_id));
      els.claimsList.appendChild(box);
    }
  }
}

function renderAuditTrail(auditTrail) {
  clearChildren(els.auditList);
  if (!auditTrail || auditTrail.length === 0) {
    addTextEl(els.auditList, "p", "No audit events yet.", "muted");
    return;
  }
  for (const evt of auditTrail) {
    const item = document.createElement("div");
    item.className = "audit-item";
    const head = addTextEl(
      item,
      "div",
      `${evt.event_type} | rev=${evt.revision} | kb_rev=${evt.kb_revision} | actor=${evt.actor_id} | ${evt.created_at}`
    );
    head.style.fontWeight = "600";
    if (evt.reason) {
      addTextEl(item, "div", `Reason: ${evt.reason}`);
    }
    if (evt.before_text && evt.after_text && evt.before_text !== evt.after_text) {
      addTextEl(item, "div", `Before: ${evt.before_text}`, "muted");
      addTextEl(item, "div", `After: ${evt.after_text}`);
    }
    els.auditList.appendChild(item);
  }
}

function renderTicket(ticket) {
  clearChildren(els.ticketDetails);
  if (!ticket) {
    els.ticketBox.classList.add("hidden");
    return;
  }
  els.ticketBox.classList.remove("hidden");
  const fields = [
    ["ticket_id", ticket.ticket_id],
    ["draft_id", ticket.draft_id],
    ["target_queue", ticket.target_queue],
    ["idempotent_replay", ticket.idempotent_replay ? "true (returned existing ticket)" : "false (newly created)"],
    ["kb_revision", String(ticket.kb_revision)],
    ["note", ticket.note || "-"],
    ["created_at", ticket.created_at],
    ["approved_text", ticket.approved_text],
  ];
  for (const [k, v] of fields) {
    addTextEl(els.ticketDetails, "dt", k);
    addTextEl(els.ticketDetails, "dd", v);
  }
}

function hasUnsavedText() {
  const draft = state.currentDraft;
  return draft?.workflow_state === "draft" && els.draftText.value !== draft.current_text;
}

function updateControls() {
  const draft = state.currentDraft;
  const dirty = hasUnsavedText();
  els.editedWarning.classList.toggle("hidden", !(dirty || draft?.edited));
  const editable = draft?.workflow_state === "draft" && !state.busy && !state.conflict;
  const approved = draft?.workflow_state === "approved" && !state.busy && !state.conflict;
  els.draftText.disabled = !draft;
  els.draftText.readOnly = !editable;
  els.reviewReason.disabled = !editable;
  els.btnAsk.disabled = state.busy || dirty;
  els.btnToggleOriginal.disabled = !draft;
  els.btnDiscardReview.disabled = !editable || !dirty;
  els.btnSaveReview.disabled = !editable || !dirty || !els.draftText.value.trim() || !els.reviewReason.value.trim();
  els.btnApprove.disabled = !editable || dirty || draft.status === "provider_error";
  els.handoffQueue.disabled = !approved;
  els.handoffNote.disabled = !approved;
  els.btnHandoff.disabled = !approved;
  els.btnHandoffReplay.disabled = state.busy || draft?.workflow_state !== "handed_off";
  els.btnRecreate.disabled = state.busy;
  els.btnReloadDraft.disabled = state.busy;
  els.draftChange.textContent = dirty && !state.conflict
    ? "Unsaved edits present. Enter a reason to save or discard changes before approving."
    : "";
}

const nextSteps = {
  MISSING_TRANSACTION: "Escalate to accounting to reconcile the transaction. Order status alone does not confirm refund settlement.",
  MISSING_POLICY: "Verify active policy documents or escalate to a specialist team.",
  MISSING_EVIDENCE: "Verify the missing details and escalate to a specialist if needed.",
  MORE_DETAILS: "Ask the customer for the missing details before retrying lookup.",
  MISSING_ORDER_FIELD: "Escalate to an authorized specialist to verify the missing order field.",
  UNSAFE_EVIDENCE: "Inspect the original document and notify the knowledge base maintainer.",
  ORDER_ID_REQUIRED: "Ask the customer to confirm a single valid order ID.",
  ORDER_UNAVAILABLE: "Verify the active support session and order ID with the customer.",
  KB_CHANGED: "Regenerate the draft from the latest knowledge base.",
};

function renderDraft(draft) {
  if (state.currentDraft?.draft_id !== draft?.draft_id) clearManualOrder();
  state.currentDraft = draft;
  state.conflict = null;
  els.conflictBox.classList.add("hidden");
  els.conflictMessage.textContent = "";
  els.conflictText.textContent = "";
  els.draftStatusBadge.textContent = draft?.status ?? "No draft yet";
  els.draftStatusBadge.className = draft ? `badge badge-${draft.status}` : "badge";
  els.workflowStateBadge.textContent = draft?.workflow_state ?? "-";
  els.workflowStateBadge.className = draft ? `badge badge-${draft.workflow_state}` : "badge";
  els.draftRevisionPill.textContent = `rev: ${draft?.revision ?? "-"}`;
  els.draftKbRevPill.textContent = `kb_rev: ${draft?.kb_revision ?? "-"}`;
  els.draftRetrievalPill.textContent = draft?.retrieval_mode === "lexical_fallback"
    ? "Hybrid → lexical fallback (lexical_fallback)"
    : `retrieval: ${draft?.retrieval_mode ?? "-"}`;
  els.draftIdLabel.textContent = `draft_id: ${draft?.draft_id ?? "-"}`;
  els.nextStep.classList.toggle("alert-error", draft?.status === "provider_error");
  els.nextStep.textContent = nextSteps[draft?.reason_code]
    || (draft?.status === "provider_error" ? "Regenerate the draft before approving." : "");
  els.nextStep.classList.toggle("hidden", !els.nextStep.textContent);
  els.draftText.value = draft?.current_text ?? "";
  els.originalTextBox.textContent = draft?.original_text ?? "";
  els.originalTextBox.classList.add("hidden");
  els.reviewReason.value = "";
  els.handoffQueue.value = draft?.ticket?.target_queue ?? "tier2-support";
  els.handoffNote.value = draft?.ticket?.note ?? "";
  renderTicket(draft?.ticket);
  renderOrderSnapshot(draft?.order_snapshot);
  renderClaimsAndSources(draft);
  renderAuditTrail(draft?.audit_trail);
  updateControls();
}

function draftPath(draft) {
  return `/api/drafts/${encodeURIComponent(draft.draft_id)}`;
}

async function refreshContext() {
  const current = beginRequest("lists");
  try {
    const [health, drafts, docs] = await Promise.all([
      apiRequest("/api/health"), apiRequest("/api/drafts"), apiRequest("/api/knowledge"),
    ]);
    if (!current()) return;
    els.metaBusinessDate.textContent = `Business date: ${health.business_date}`;
    els.metaKbRev.textContent = `KB rev: ${health.kb_revision}`;
    els.metaProvider.textContent = `Provider: ${health.provider} (${health.retrieval_mode})`;
    els.draftsList.replaceChildren();
    if (!drafts.length) addTextEl(els.draftsList, "p", "No drafts in this session yet.", "muted");
    for (const d of drafts) {
      const btn = addTextEl(els.draftsList, "button",
        `[${d.workflow_state} | ${d.status} | rev=${d.revision}] ${d.question}`, "side-item-btn");
      btn.type = "button";
      btn.addEventListener("click", () => {
        if (hasUnsavedText()) {
          showAlert("Save or discard your edits before opening another draft.", "error");
          return;
        }
        changeDraft(draftPath(d));
      });
    }
    els.knowledgeList.replaceChildren();
    for (const doc of docs) {
      const item = addTextEl(els.knowledgeList, "div", "", "side-item");
      addTextEl(item, "strong", `${doc.title} (${doc.doc_id} v${doc.version})`);
      addTextEl(item, "div",
        `tenant=${doc.tenant_id} | effective: ${doc.effective_from}..${doc.effective_to || "present"} | hash=${doc.content_hash}`,
        "muted");
    }
  } catch (err) {
    if (current()) showAlert(`Failed to load session lists. ${err.message}`, "error");
  }
}

function activateContext() {
  state.requests.clear();
  state.contextId = els.contextSelect.value;
  state.busy = false;
  els.askForm.reset();
  els.draftsList.replaceChildren();
  els.knowledgeList.replaceChildren();
  document.getElementById("quick-prompts").classList.toggle("hidden", state.contextId !== "alice");
  clearManualOrder();
  renderDraft(null);
  showAlert("");
  refreshContext();
}

async function init() {
  els.btnAsk.disabled = true;
  els.btnLookupOrder.disabled = true;
  const contexts = await apiRequest("/api/demo-contexts");
  for (const ctx of contexts) {
    const opt = addTextEl(els.contextSelect, "option", ctx.display_name);
    opt.value = ctx.context_id;
  }
  els.contextSelect.value = state.contextId;
  els.btnLookupOrder.disabled = false;
  activateContext();
}

async function showConflict(err, current) {
  const recreate = ["KB_CHANGED", "UNSAFE_CONTENT"].includes(err.code);
  state.conflict = { recreate, latest: null };
  els.conflictBox.classList.remove("hidden");
  els.btnReloadDraft.classList.toggle("hidden", recreate);
  els.btnRecreate.classList.toggle("hidden", !recreate);
  els.conflictText.classList.add("hidden");
  els.conflictMessage.textContent = err.message;
  if (recreate) return;

  try {
    const latest = await apiRequest(draftPath(state.currentDraft));
    if (!current()) return;
    state.conflict.latest = latest;
    els.conflictMessage.textContent =
      `The server version (rev ${latest.revision}) has changed. Compare with your local edits before replacing.`;
    els.conflictText.textContent = latest.current_text;
    els.conflictText.classList.remove("hidden");
    els.btnReloadDraft.textContent = "Use Server Version";
  } catch (loadError) {
    if (!current()) return;
    els.conflictMessage.textContent = `Could not fetch saved version for comparison. ${loadError.message}`;
    els.btnReloadDraft.textContent = "Retry Comparison";
  }
}

// Reads and writes that replace the editor share one request slot. A delayed
// response (including an error or finally block) cannot affect another draft.
async function changeDraft(path, options = {}, action = "open") {
  const current = beginRequest("draft");
  state.busy = true;
  updateControls();
  showAlert("");
  try {
    const draft = await apiRequest(path, options);
    if (!current()) return;
    renderDraft(draft);
    if (action === "review") showAlert("Saved edits and review reason.");
    if (action === "approve") showAlert("Approved reviewed draft.");
    if (action === "handoff") {
      showAlert(draft.ticket.idempotent_replay
        ? `Existing ticket ${draft.ticket.ticket_id} returned. No duplicate created.`
        : `Created ticket ${draft.ticket.ticket_id}.`);
    }
    if (action === "ask" && draft.retrieval_fallback_reason) {
      const missingIndex = draft.retrieval_fallback_reason.startsWith("Missing cached embedding");
      showAlert(missingIndex
        ? "Semantic embedding index is incomplete. Switched to lexical keyword search."
        : "Hybrid retrieval is unavailable. Switched to lexical keyword search.");
    }
    if (draft.original_answer?.error_detail?.startsWith("KB_CHANGED")) {
      await showConflict({code: "KB_CHANGED", message: draft.original_text}, current);
    }
    if (action !== "open") refreshContext();
  } catch (err) {
    if (!current()) return;
    if (err.status === 409 && state.currentDraft && err.code !== "UNSAFE_HANDOFF") {
      await showConflict(err, current);
    } else {
      showAlert(err.message, "error", action);
    }
  } finally {
    if (current()) {
      state.busy = false;
      updateControls();
    }
  }
}

els.contextSelect.addEventListener("change", activateContext);
els.orderIdInput.addEventListener("input", clearManualOrder);
document.getElementById("quick-prompts").addEventListener("click", (event) => {
  const btn = event.target.closest("button[data-q]");
  if (!btn) return;
  clearManualOrder();
  els.questionInput.value = btn.dataset.q;
  els.orderIdInput.value = btn.dataset.order;
});

els.askForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = els.questionInput.value.trim();
  if (!question || state.busy || hasUnsavedText()) return;
  changeDraft("/api/ask", {
    method: "POST",
    body: JSON.stringify({
      question,
      order_id: els.orderIdInput.value.trim() || null,
      retrieval_mode: els.retrievalSelect.value,
    }),
  }, "ask");
});

els.btnLookupOrder.addEventListener("click", async () => {
  clearManualOrder();
  showAlert("");
  const orderId = els.orderIdInput.value.trim();
  if (!orderId) {
    showAlert("Please enter an order ID to look up.", "error");
    return;
  }
  const current = beginRequest("manual");
  try {
    const snapshot = await apiRequest(`/api/orders/${encodeURIComponent(orderId)}`);
    if (!current()) return;
    renderOrderSnapshot(snapshot, els.manualOrderBox);
    els.manualOrderCard.classList.remove("hidden");
  } catch (err) {
    if (current()) showAlert(err.message, "error");
  }
});

els.btnToggleOriginal.addEventListener("click", () => els.originalTextBox.classList.toggle("hidden"));
els.draftText.addEventListener("input", updateControls);
els.reviewReason.addEventListener("input", updateControls);
els.btnDiscardReview.addEventListener("click", () => {
  els.draftText.value = state.currentDraft.current_text;
  els.reviewReason.value = "";
  showAlert("");
  updateControls();
});

els.btnReloadDraft.addEventListener("click", async () => {
  if (state.conflict?.latest) {
    renderDraft(state.conflict.latest);
    refreshContext();
  } else {
    const current = beginRequest("draft");
    els.btnReloadDraft.disabled = true;
    await showConflict({code: "REVISION_CONFLICT", message: "Comparing versions…"}, current);
    if (current()) updateControls();
  }
});

els.btnRecreate.addEventListener("click", () => {
  const draft = state.currentDraft;
  if (!draft || !state.conflict?.recreate) return;
  clearManualOrder();
  els.questionInput.value = draft.question;
  els.orderIdInput.value = draft.requested_order_id ?? "";
  els.retrievalSelect.value = draft.requested_retrieval_mode;
  els.askForm.requestSubmit();
});

function submitAction(action, fields) {
  const draft = state.currentDraft;
  if (!draft || state.busy || state.conflict) return;
  changeDraft(`${draftPath(draft)}/${action}`, {
    method: action === "review" ? "PATCH" : "POST",
    body: JSON.stringify({expected_revision: draft.revision, ...fields}),
  }, action);
}

els.btnSaveReview.addEventListener("click", () => {
  if (els.btnSaveReview.disabled) return;
  submitAction("review", {edited_text: els.draftText.value, reason: els.reviewReason.value});
});

els.btnApprove.addEventListener("click", () => {
  updateControls();
  if (els.btnApprove.disabled) return;
  submitAction("approve", {expected_text: els.draftText.value});
});

els.btnHandoff.addEventListener("click", () => {
  submitAction("handoff", {
    target_queue: els.handoffQueue.value.trim() || "tier2-support",
    note: els.handoffNote.value.trim() || null,
  });
});

els.btnHandoffReplay.addEventListener("click", () => {
  submitAction("handoff", {expected_revision: state.currentDraft.revision - 1});
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.getAttribute("data-tab");
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${target}`).classList.add("active");
  });
});

init().catch((err) => {
  showAlert(`UI initialization error: ${err.message}`, "error");
});
