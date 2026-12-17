"use strict";
const byId = id => document.getElementById(id);
const labels = {order_id: "Mã đơn", product: "Sản phẩm", reason: "Lý do"};
let draftId = null;

async function loadQueue() {
  const list = byId("saved");
  try {
    const response = await fetch("/api/extraction/queue");
    if (!response.ok) throw new Error();
    const tickets = await response.json();
    list.replaceChildren();
    for (const ticket of tickets) {
      const item = document.createElement("li");
      const details = ticket.reviewed;
      const group = Array.from(byId("intent").options).find(option => option.value === details.intent);
      item.textContent = [group.text, ...details.order_id, ...details.product, ...details.reason,
        new Date(ticket.confirmed_at).toLocaleString("vi-VN")].join(" · ");
      list.append(item);
    }
    if (!tickets.length) list.textContent = "Chưa có phiếu đã xác nhận.";
  } catch {
    list.textContent = "Không thể tải danh sách phiếu.";
  }
}

byId("queue").addEventListener("toggle", () => {
  if (byId("queue").open) loadQueue();
});

function showEvidence(message, entities) {
  // Python offsets count Unicode code points, including those outside the BMP.
  const chars = Array.from(message);
  const container = byId("evidence");
  container.replaceChildren();
  let cursor = 0;
  for (const entity of [...entities].sort((a, b) => a.start - b.start)) {
    container.append(chars.slice(cursor, entity.start).join(""));
    const mark = document.createElement("mark");
    mark.dataset.label = entity.label;
    mark.title = labels[entity.label];
    mark.textContent = chars.slice(entity.start, entity.end).join("");
    container.append(mark);
    cursor = entity.end;
  }
  container.append(chars.slice(cursor).join(""));
}

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Không thể xử lý phiếu.");
  return result;
}

byId("message").addEventListener("input", () => {
  draftId = null;
  byId("review").hidden = true;
  byId("status").textContent = "";
});

byId("extract").addEventListener("submit", async event => {
  event.preventDefault();
  const text = byId("message").value;
  draftId = null;
  byId("review").hidden = true;
  byId("message").readOnly = true;
  event.submitter.disabled = true;
  byId("status").textContent = "Đang trích xuất trên máy…";
  try {
    const result = await post("/api/extraction", {text});
    draftId = result.id;
    const prediction = result.prediction;
    showEvidence(text, prediction.entities);
    byId("intent").value = prediction.intent;
    for (const label of Object.keys(labels)) {
      byId(label).value = prediction.entities.filter(e => e.label === label).map(e => e.text).join("\n");
    }
    byId("fields").disabled = false;
    byId("review").hidden = false;
    byId("status").textContent = prediction.needs_review
      ? "Cần kiểm tra kỹ yêu cầu của khách và chọn nhóm tiếp nhận trước khi chuyển."
      : "Kiểm tra các trường trước khi xác nhận.";
  } catch (err) {
    byId("status").textContent = err.message;
  } finally {
    byId("message").readOnly = false;
    event.submitter.disabled = false;
  }
});

byId("review").addEventListener("submit", async event => {
  event.preventDefault();
  if (!draftId) return;
  byId("fields").disabled = true;
  byId("extract").querySelector("button").disabled = true;
  byId("message").readOnly = true;
  const body = {intent: byId("intent").value};
  for (const label of Object.keys(labels)) {
    body[label] = byId(label).value.split("\n").map(s => s.trim()).filter(Boolean);
  }
  try {
    const result = await post("/api/extraction/" + draftId + "/confirm", body);
    const queue = byId("intent").selectedOptions[0].text;
    byId("status").textContent = "Đã lưu phiếu " + result.id + " vào hàng đợi nội bộ • " + queue;
    if (byId("queue").open) await loadQueue();
  } catch (err) {
    byId("status").textContent = err.message;
    byId("fields").disabled = false;
  } finally {
    byId("extract").querySelector("button").disabled = false;
    byId("message").readOnly = false;
  }
});
