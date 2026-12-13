"use strict";

const state = {
  contextId: "alice",
  currentDraft: null,
  lastHandoffExpectedRev: null,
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
  draftText: document.getElementById("draft-text"),
  btnToggleOriginal: document.getElementById("btn-toggle-original"),
  originalTextBox: document.getElementById("original-text-box"),
  reviewReason: document.getElementById("review-reason"),
  btnSaveReview: document.getElementById("btn-save-review"),
  handoffQueue: document.getElementById("handoff-queue"),
  handoffNote: document.getElementById("handoff-note"),
  btnApprove: document.getElementById("btn-approve"),
  btnHandoff: document.getElementById("btn-handoff"),
  btnHandoffReplay: document.getElementById("btn-handoff-replay"),
  ticketBox: document.getElementById("ticket-box"),
  ticketDetails: document.getElementById("ticket-details"),
  auditList: document.getElementById("audit-list"),
  orderSnapshotBox: document.getElementById("order-snapshot-box"),
  claimsList: document.getElementById("claims-list"),
  liveSourceViewer: document.getElementById("live-source-viewer"),
  liveSourceTitle: document.getElementById("live-source-title"),
  liveSourceMeta: document.getElementById("live-source-meta"),
  liveSourceText: document.getElementById("live-source-text"),
  draftsList: document.getElementById("drafts-list"),
  knowledgeList: document.getElementById("knowledge-list"),
};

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

function showAlert(message, kind = "info") {
  if (!message) {
    els.alertBox.className = "alert hidden";
    els.alertBox.textContent = "";
    return;
  }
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

function renderOrderSnapshot(snapshot) {
  clearChildren(els.orderSnapshotBox);
  if (!snapshot) {
    addTextEl(els.orderSnapshotBox, "p", "Chưa có dữ liệu đơn hàng.", "muted");
    return;
  }
  const dl = document.createElement("dl");
  dl.className = "kv-list";
  const rows = [
    ["order_id", snapshot.order_id],
    ["status", snapshot.status],
    ["total", `${snapshot.total} ${snapshot.currency}`],
    ["tracking", snapshot.tracking || "Chưa cấp"],
    ["eta (dự kiến)", snapshot.eta ? `${snapshot.eta} (ước tính, không cam kết)` : "Chưa có"],
    ["updated_at", snapshot.updated_at],
    ["observed_at", snapshot.observed_at],
  ];
  for (const [k, v] of rows) {
    addTextEl(dl, "dt", k);
    addTextEl(dl, "dd", String(v));
  }
  els.orderSnapshotBox.appendChild(dl);

  const itemsTitle = addTextEl(els.orderSnapshotBox, "p", "Sản phẩm:", "hint");
  itemsTitle.style.marginTop = "8px";
  const ul = document.createElement("ul");
  ul.style.margin = "4px 0 0";
  ul.style.paddingLeft = "18px";
  ul.style.fontSize = "0.82rem";
  for (const item of snapshot.items || []) {
    addTextEl(ul, "li", `${item.name} (${item.sku}) x${item.qty} — ${item.unit_price} ${snapshot.currency}`);
  }
  els.orderSnapshotBox.appendChild(ul);
}

async function inspectSourceChunk(chunkId) {
  els.liveSourceViewer.classList.remove("hidden");
  els.liveSourceTitle.textContent = `Đang kiểm tra nguồn: ${chunkId}`;
  els.liveSourceMeta.textContent = "";
  els.liveSourceText.textContent = "";

  if (chunkId.startsWith("order:")) {
    const orderId = chunkId.slice("order:".length);
    try {
      const order = await apiRequest(`/api/orders/${encodeURIComponent(orderId)}`);
      els.liveSourceTitle.textContent = `Nguồn đơn hàng hợp lệ: ${order.order_id}`;
      els.liveSourceMeta.textContent = `Trạng thái: ${order.status} | Đối chiếu lúc: ${order.observed_at}`;
      els.liveSourceText.textContent = JSON.stringify(order, null, 2);
    } catch (err) {
      els.liveSourceTitle.textContent = `Không truy cập được nguồn ${chunkId}`;
      els.liveSourceMeta.textContent = err.message;
    }
    return;
  }

  try {
    const chunk = await apiRequest(`/api/sources/${encodeURIComponent(chunkId)}`);
    els.liveSourceTitle.textContent = `${chunk.title} (v${chunk.version})`;
    els.liveSourceMeta.textContent = `doc_id=${chunk.doc_id} | tenant=${chunk.tenant_id} | hiệu lực: ${chunk.effective_from}..${chunk.effective_to || "nay"} | hash=${chunk.content_hash}`;
    els.liveSourceText.textContent = chunk.text;
  } catch (err) {
    els.liveSourceTitle.textContent = `Nguồn không còn hiệu lực: ${chunkId}`;
    els.liveSourceMeta.textContent = err.message;
    els.liveSourceText.textContent = "Chunk ID này đã bị thu hồi, thay đổi nội dung (đổi hash) hoặc ngoài phạm vi cửa hàng.";
  }
}

function renderClaimsAndSources(draft) {
  clearChildren(els.claimsList);
  els.liveSourceViewer.classList.add("hidden");

  if (!draft) {
    addTextEl(els.claimsList, "p", "Chưa có claims.", "muted");
    return;
  }

  const claims = draft.claims || [];
  if (claims.length === 0) {
    addTextEl(els.claimsList, "p", "Bản nháp không có claim trích dẫn.", "muted");
  } else {
    for (const claim of claims) {
      const box = document.createElement("div");
      box.className = "claim-item";
      addTextEl(box, "div", claim.text);
      const srcWrap = document.createElement("div");
      for (const sid of claim.source_ids || []) {
        const btn = addTextEl(srcWrap, "button", sid, "source-btn");
        btn.type = "button";
        btn.addEventListener("click", () => inspectSourceChunk(sid));
      }
      box.appendChild(srcWrap);
      els.claimsList.appendChild(box);
    }
  }

  if ((draft.sources || []).length > 0) {
    addTextEl(els.claimsList, "p", "Top đoạn nguồn đã truy xuất:", "hint");
    for (const src of draft.sources) {
      const box = document.createElement("div");
      box.className = "claim-item";
      const header = addTextEl(
        box,
        "div",
        `${src.title} (v${src.version}) — score=${src.score ?? "-"}`
      );
      header.style.fontWeight = "600";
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
    addTextEl(els.auditList, "p", "Chưa có nhật ký kiểm toán.", "muted");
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
      addTextEl(item, "div", `Lý do: ${evt.reason}`);
    }
    if (evt.before_text && evt.after_text && evt.before_text !== evt.after_text) {
      addTextEl(item, "div", `Trước: ${evt.before_text}`, "muted");
      addTextEl(item, "div", `Sau: ${evt.after_text}`);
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
    ["idempotent_replay", ticket.idempotent_replay ? "true (trả lại ticket đã có)" : "false (tạo mới)"],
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

function renderDraft(draft) {
  state.currentDraft = draft;
  if (!draft) {
    els.draftStatusBadge.textContent = "Chưa có nháp";
    els.draftStatusBadge.className = "badge";
    els.workflowStateBadge.textContent = "-";
    els.workflowStateBadge.className = "badge";
    els.draftRevisionPill.textContent = "rev: -";
    els.draftKbRevPill.textContent = "kb_rev: -";
    els.draftRetrievalPill.textContent = "retrieval: -";
    els.draftIdLabel.textContent = "draft_id: -";
    els.editedWarning.classList.add("hidden");
    els.draftText.value = "";
    els.draftText.disabled = true;
    els.originalTextBox.textContent = "";
    els.originalTextBox.classList.add("hidden");
    els.reviewReason.value = "";
    els.reviewReason.disabled = true;
    els.handoffQueue.disabled = true;
    els.handoffNote.disabled = true;
    els.btnSaveReview.disabled = true;
    els.btnApprove.disabled = true;
    els.btnHandoff.disabled = true;
    els.btnHandoffReplay.disabled = true;
    renderTicket(null);
    renderOrderSnapshot(null);
    renderClaimsAndSources(null);
    renderAuditTrail([]);
    return;
  }

  els.draftStatusBadge.textContent = draft.status;
  els.draftStatusBadge.className = `badge badge-${draft.status}`;
  els.workflowStateBadge.textContent = draft.workflow_state;
  els.workflowStateBadge.className = `badge badge-${draft.workflow_state}`;
  els.draftRevisionPill.textContent = `rev: ${draft.revision}`;
  els.draftKbRevPill.textContent = `kb_rev: ${draft.kb_revision}`;
  els.draftRetrievalPill.textContent = draft.retrieval_fallback_reason
    ? `retrieval: ${draft.retrieval_mode} (fallback)`
    : `retrieval: ${draft.retrieval_mode}`;
  els.draftIdLabel.textContent = `draft_id: ${draft.draft_id}`;

  els.editedWarning.classList.toggle("hidden", !draft.edited);
  els.draftText.value = draft.current_text || "";
  els.originalTextBox.textContent = draft.original_text || "";

  const isDraftState = draft.workflow_state === "draft";
  const isApprovedState = draft.workflow_state === "approved";
  const isHandedOff = draft.workflow_state === "handed_off";

  els.draftText.disabled = !isDraftState;
  els.reviewReason.disabled = !isDraftState;
  els.reviewReason.value = draft.review_reason || "";
  els.btnSaveReview.disabled = !isDraftState;
  els.btnApprove.disabled = !(isDraftState && draft.status !== "provider_error");
  els.handoffQueue.disabled = !isApprovedState;
  els.handoffNote.disabled = !isApprovedState;
  els.btnHandoff.disabled = !isApprovedState;
  els.btnHandoffReplay.disabled = !isHandedOff;

  if (isApprovedState) {
    state.lastHandoffExpectedRev = draft.revision;
  }

  renderTicket(draft.ticket);
  renderOrderSnapshot(draft.order_snapshot);
  renderClaimsAndSources(draft);
  renderAuditTrail(draft.audit_trail);
}

async function refreshHealth() {
  const health = await apiRequest("/api/health");
  els.metaBusinessDate.textContent = `Ngày nghiệp vụ: ${health.business_date}`;
  els.metaKbRev.textContent = `KB rev: ${health.kb_revision}`;
  els.metaProvider.textContent = `Provider: ${health.provider} (${health.retrieval_mode})`;
}

async function refreshContextLists() {
  const [drafts, docs] = await Promise.all([
    apiRequest("/api/drafts"),
    apiRequest("/api/knowledge"),
  ]);

  clearChildren(els.draftsList);
  if (drafts.length === 0) {
    addTextEl(els.draftsList, "p", "Chưa có bản nháp trong phiên này.", "muted");
  } else {
    for (const d of drafts) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "side-item-btn";
      btn.textContent = `[${d.workflow_state} | ${d.status} | rev=${d.revision}] ${d.question}`;
      btn.addEventListener("click", () => renderDraft(d));
      els.draftsList.appendChild(btn);
    }
  }

  clearChildren(els.knowledgeList);
  for (const doc of docs) {
    const item = document.createElement("div");
    item.className = "side-item";
    const title = addTextEl(item, "div", `${doc.title} (${doc.doc_id} v${doc.version})`);
    title.style.fontWeight = "600";
    addTextEl(
      item,
      "div",
      `tenant=${doc.tenant_id} | hiệu lực: ${doc.effective_from}..${doc.effective_to || "nay"} | hash=${doc.content_hash}`,
      "muted"
    );
    els.knowledgeList.appendChild(item);
  }
}

async function init() {
  const contexts = await apiRequest("/api/demo-contexts");
  clearChildren(els.contextSelect);
  for (const ctx of contexts) {
    const opt = document.createElement("option");
    opt.value = ctx.context_id;
    opt.textContent = ctx.display_name;
    els.contextSelect.appendChild(opt);
  }
  els.contextSelect.value = state.contextId;
  await refreshHealth();
  await refreshContextLists();
  renderDraft(null);
}

els.contextSelect.addEventListener("change", async () => {
  state.contextId = els.contextSelect.value;
  state.lastHandoffExpectedRev = null;
  showAlert("");
  renderDraft(null);
  await refreshHealth();
  await refreshContextLists();
});

document.getElementById("quick-prompts").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-q]");
  if (!btn) return;
  els.questionInput.value = btn.getAttribute("data-q") || "";
  els.orderIdInput.value = btn.getAttribute("data-order") || "";
});

els.askForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showAlert("");
  const question = els.questionInput.value.trim();
  if (!question) return;

  els.btnAsk.disabled = true;
  try {
    const orderId = els.orderIdInput.value.trim() || null;
    const retrievalMode = els.retrievalSelect.value;
    const draft = await apiRequest("/api/ask", {
      method: "POST",
      body: JSON.stringify({
        question,
        order_id: orderId,
        retrieval_mode: retrievalMode,
      }),
    });
    renderDraft(draft);
    await refreshHealth();
    await refreshContextLists();
    if (draft.retrieval_fallback_reason) {
      showAlert(`Hybrid fallback sang lexical: ${draft.retrieval_fallback_reason}`, "info");
    }
  } catch (err) {
    showAlert(err.message, "error");
  } finally {
    els.btnAsk.disabled = false;
  }
});

els.btnLookupOrder.addEventListener("click", async () => {
  showAlert("");
  const orderId = els.orderIdInput.value.trim();
  if (!orderId) {
    showAlert("Vui lòng nhập mã đơn (VD: ORD-1001) để tra đơn trực tiếp.", "error");
    return;
  }
  try {
    const snapshot = await apiRequest(`/api/orders/${encodeURIComponent(orderId)}`);
    renderOrderSnapshot(snapshot);
    showAlert(`Đã tải dữ liệu đơn ${snapshot.order_id} lúc ${snapshot.observed_at}.`, "info");
  } catch (err) {
    renderOrderSnapshot(null);
    showAlert(err.message, "error");
  }
});

els.btnToggleOriginal.addEventListener("click", () => {
  els.originalTextBox.classList.toggle("hidden");
});

els.btnSaveReview.addEventListener("click", async () => {
  if (!state.currentDraft) return;
  showAlert("");
  try {
    const updated = await apiRequest(`/api/drafts/${encodeURIComponent(state.currentDraft.draft_id)}/review`, {
      method: "PATCH",
      body: JSON.stringify({
        edited_text: els.draftText.value,
        reason: els.reviewReason.value,
        expected_revision: state.currentDraft.revision,
      }),
    });
    renderDraft(updated);
    await refreshContextLists();
    showAlert("Đã lưu chỉnh sửa và ghi nhật ký audit.", "info");
  } catch (err) {
    showAlert(err.message, "error");
  }
});

els.btnApprove.addEventListener("click", async () => {
  if (!state.currentDraft) return;
  showAlert("");
  try {
    const updated = await apiRequest(`/api/drafts/${encodeURIComponent(state.currentDraft.draft_id)}/approve`, {
      method: "POST",
      body: JSON.stringify({
        expected_revision: state.currentDraft.revision,
      }),
    });
    renderDraft(updated);
    await refreshHealth();
    await refreshContextLists();
    showAlert("Đã duyệt bản nháp (approved).", "info");
  } catch (err) {
    showAlert(err.message, "error");
  }
});

async function submitHandoff(expectedRev) {
  if (!state.currentDraft) return;
  showAlert("");
  try {
    const updated = await apiRequest(`/api/drafts/${encodeURIComponent(state.currentDraft.draft_id)}/handoff`, {
      method: "POST",
      body: JSON.stringify({
        expected_revision: expectedRev,
        target_queue: els.handoffQueue.value.trim() || "tier2-support",
        note: els.handoffNote.value.trim() || null,
      }),
    });
    renderDraft(updated);
    await refreshHealth();
    await refreshContextLists();
    const isReplay = updated.ticket && updated.ticket.idempotent_replay;
    showAlert(
      isReplay
        ? `Idempotent replay: trả lại ticket ${updated.ticket.ticket_id} (không tạo trùng).`
        : `Đã tạo phiếu ${updated.ticket.ticket_id}.`,
      "info"
    );
  } catch (err) {
    showAlert(err.message, "error");
  }
}

els.btnHandoff.addEventListener("click", () => {
  if (!state.currentDraft) return;
  state.lastHandoffExpectedRev = state.currentDraft.revision;
  submitHandoff(state.currentDraft.revision);
});

els.btnHandoffReplay.addEventListener("click", () => {
  if (!state.currentDraft) return;
  const staleRev = state.lastHandoffExpectedRev || Math.max(1, state.currentDraft.revision - 1);
  submitHandoff(staleRev);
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
  showAlert(`Lỗi khởi tạo giao diện: ${err.message}`, "error");
});
