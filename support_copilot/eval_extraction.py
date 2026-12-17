"""Evaluate the frozen local extractor and a train-only lexical baseline."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

from .reporting import git_metadata

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("order_id", "product", "reason")
INTENTS = ("tracking", "return_exchange", "refund", "other_review")


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
                   if not unicodedata.combining(c))


class LexicalBaseline:
    """Match training entity strings and fixed intent cues, retaining original spans."""

    order = re.compile(r"(?<!\w)(?:[A-ZĐ]{1,8}[-_]?)\d{3,12}(?!\w)", re.IGNORECASE)
    cues = {
        "tracking": r"giao|van don|ship|den dau|khi nao nhan|theo doi|chua nhan duoc hang",
        "return_exchange": r"doi|tra hang|gui tra|gui lai",
        "refund": r"hoan tien|hoan lai|hoan xu|refund|tra tien|hoan phi",
    }

    def __init__(self, train):
        self.patterns = {}
        for label in ("product", "reason"):
            values = {e["text"].lower() for row in train for e in row["entities"] if e["label"] == label}
            expression = "|".join(re.escape(s) for s in sorted(values, key=lambda s: (-len(s), s)))
            if expression:
                self.patterns[label] = re.compile(r"(?<!\w)(?:" + expression + r")(?!\w)", re.IGNORECASE)

    def predict(self, text):
        candidates = []
        for label, pattern in {"order_id": self.order, **self.patterns}.items():
            for match in pattern.finditer(text):
                candidates.append(dict(label=label, start=match.start(), end=match.end(), text=match.group()))
        entities = []
        for entity in sorted(candidates, key=lambda e: (e["start"], -e["end"])):
            if not entities or entity["start"] >= entities[-1]["end"]:
                entities.append(entity)
        message = folded(text)
        hits = []
        for key, pattern in self.cues.items():
            # Folding accents makes "theo dõi" and "chờ đợi" look like requests to "đổi".
            cue_text = re.sub(r"\b(?:theo|cho) doi\b", "", message) if key == "return_exchange" else message
            if re.search(r"\b(?:" + pattern + r")\b", cue_text):
                hits.append(key)
        return {"entities": entities, "intent": hits[0] if len(hits) == 1 else "other_review"}


def entity_set(row):
    return {(e["label"], e["start"], e["end"]) for e in row["entities"]}


def read_data(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids, texts, groups = set(), set(), {}
    for row in rows:
        if row["id"] in ids or row["text"] in texts or row["intent"] not in INTENTS:
            raise ValueError(f"Duplicate message or invalid intent: {row['id']}")
        ids.add(row["id"])
        texts.add(row["text"])
        split = row["split"]
        if split not in ("train", "dev", "test") or groups.setdefault(row["group"], split) != split:
            raise ValueError(f"Invalid split or shared group: {row['group']}")
        cursor = 0
        for e in sorted(row["entities"], key=lambda e: e["start"]):
            if (e["label"] not in LABELS or not cursor <= e["start"] < e["end"] <= len(row["text"])
                    or row["text"][e["start"]:e["end"]] != e["text"]):
                raise ValueError(f"Invalid span: {row['id']}")
            cursor = e["end"]
    return rows


def prf(tp, fp, fn):
    def ratio(a, b):
        return a / b if b else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "support": tp + fn,
            "precision": ratio(tp, tp+fp), "recall": ratio(tp, tp+fn), "f1": ratio(2*tp, 2*tp+fp+fn)}


def evaluate(rows, predictor):
    predictor.predict("Tin nhắn khởi động.")  # Exclude a separate warm-up from latency.
    confusion = {k: {j: 0 for j in INTENTS} for k in INTENTS}
    counts = {label: Counter() for label in LABELS}
    details, latencies = [], []
    for row in rows:
        start = time.perf_counter()
        result = predictor.predict(row["text"])
        latencies.append((time.perf_counter() - start) * 1000)
        gold, pred = entity_set(row), entity_set(result)
        for key, items in (("tp", gold & pred), ("fp", pred - gold), ("fn", gold - pred)):
            for label, _, _ in items:
                counts[label][key] += 1
        confusion[row["intent"]][result["intent"]] += 1
        n_orders = len({e["text"] for e in row["entities"] if e["label"] == "order_id"})
        slices = [("missing_order" if n_orders == 0 else "one_order" if n_orders == 1 else "multiple_orders")]
        if row["text"].lower() == folded(row["text"]):
            slices.append("unaccented")
        if re.search(r"\b(khong|ko|chua|chang|dung)\b", folded(row["text"])):
            slices.append("negation_cue")
        details.append(dict(id=row["id"], group=row["group"], text=row["text"], intent=row["intent"],
                            predicted_intent=result["intent"], slices=slices,
                            confidence=result.get("confidence"), needs_review=result.get("needs_review"),
                            gold=row["entities"], predicted=result["entities"],
                            exact=gold == pred and row["intent"] == result["intent"],
                            missed=len(gold - pred), extra=len(pred - gold), latency_ms=latencies[-1]))
    metrics = {k: prf(c["tp"], c["fp"], c["fn"]) for k, c in counts.items()}
    metrics["micro"] = prf(*(sum(c[k] for c in counts.values()) for k in ("tp", "fp", "fn")))
    intent_f1 = []
    for label in INTENTS:
        tp = confusion[label][label]
        intent_f1.append(prf(tp, sum(row[label] for row in confusion.values())-tp,
                             sum(confusion[label].values())-tp)["f1"])
    direct = [r for r in details if r["predicted_intent"] != "other_review"]
    unflagged = [r for r in details if r["needs_review"] is False]
    flagged = sum(r["needs_review"] is True for r in details)
    latencies.sort()
    return {"n": len(rows), "fields": metrics, "intent_macro_f1": sum(intent_f1)/len(INTENTS),
            "confusion": confusion, "exact": sum(r["exact"] for r in details),
            "review_intent_count": len(rows)-len(direct), "direct_route_exact": sum(r["exact"] for r in direct),
            "direct_route_count": len(direct),
            "review_policy": {"flagged": flagged, "unflagged": len(unflagged),
                              "unflagged_exact": sum(r["exact"] for r in unflagged)} if flagged or unflagged else None,
            "slices": {s: {"n": sum(s in r["slices"] for r in details),
                           "exact": sum(s in r["slices"] and r["exact"] for r in details)}
                       for s in ("missing_order", "one_order", "multiple_orders", "unaccented", "negation_cue")},
            "latency_ms": {f"p{q}": latencies[math.ceil(len(rows)*q/100)-1] for q in (50, 95)}}, details


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_markdown(summary, path):
    split = summary["split"]
    model = summary["model"]
    baseline = summary["baseline"]
    lines = [
        f"# Extraction tiếng Việt · {split}", "",
        f"Đánh giá {model['n']} tin tự tạo. Một đoạn đúng khi khớp loại trường và cả hai vị trí ký tự.",
        "", "| Trường | Số nhãn | F1 baseline | Precision model | Recall model | F1 model | TP / FP / FN model |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label in (*LABELS, "micro"):
        m = model["fields"][label]
        b = baseline["fields"][label]
        lines.append(f"| {label} | {m['support']} | {b['f1']:.1%} | {m['precision']:.1%} | "
                     f"{m['recall']:.1%} | {m['f1']:.1%} | {m['tp']} / {m['fp']} / {m['fn']} |")
    lines.extend(["", "| Chỉ số | Baseline | Model |", "|---|---:|---:|",
                  f"| Macro-F1 ý định | {baseline['intent_macro_f1']:.1%} | {model['intent_macro_f1']:.1%} |",
                  f"| Phiếu đúng toàn bộ | {baseline['exact']}/{model['n']} | {model['exact']}/{model['n']} |",
                  f"| p50 mỗi tin, ms | {baseline['latency_ms']['p50']:.2f} | {model['latency_ms']['p50']:.2f} |",
                  f"| p95 mỗi tin, ms | {baseline['latency_ms']['p95']:.2f} | {model['latency_ms']['p95']:.2f} |",
                  "", "Độ trễ đo trên CPU, từng tin riêng lẻ sau một tin khởi động."])
    policy = model["review_policy"]
    if policy:
        lines.extend(["", f"Hệ thống đánh dấu {policy['flagged']}/{model['n']} phiếu cần kiểm tra kỹ. "
                      f"Trong {policy['unflagged']} phiếu còn lại, {policy['unflagged_exact']} phiếu đúng toàn bộ."])
    lines.extend(["", "## Ma trận ý định", "", "Hàng là nhãn chuẩn, cột là nhãn model dự đoán.", "",
                  "| Nhãn chuẩn | " + " | ".join(INTENTS) + " |", "|---|---:|---:|---:|---:|"])
    for intent in INTENTS:
        lines.append(f"| {intent} | " + " | ".join(str(model["confusion"][intent][k]) for k in INTENTS) + " |")
    lines.extend(["", f"[Chỉ số chi tiết]({split}-scores.json) · [Dự đoán từng tin]({split}-predictions.csv)", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/extraction/messages.jsonl")
    parser.add_argument("--model", type=Path, default=ROOT / "artifacts/extraction/model")
    parser.add_argument("--output", type=Path, default=ROOT / "data/runtime/eval-extraction")
    parser.add_argument("--split", choices=("dev", "test"), default="test")
    args = parser.parse_args()
    from .extraction_model import load_extractor

    rows = read_data(args.data)
    sample = [r for r in rows if r["split"] == args.split]
    if not sample:
        raise ValueError("Empty evaluation split")
    baseline = LexicalBaseline([r for r in rows if r["split"] == "train"])
    model = load_extractor(args.model)
    summary = {"split": args.split, "splits": dict(Counter(r["split"] for r in rows)),
               "data_sha256": sha(args.data), "checkpoint_files_sha256": {
                   p.relative_to(args.model).as_posix(): sha(p) for p in sorted(args.model.rglob("*")) if p.is_file()},
               "cpu": platform.processor(), "python": platform.python_version(),
               "scorer_sha256": sha(Path(__file__)), **git_metadata()}
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / f"{args.split}-predictions.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = None
        for name, predictor in (("baseline", baseline), ("model", model)):
            summary[name], details = evaluate(sample, predictor)
            for row in details:
                for key in ("gold", "predicted", "slices"):
                    row[key] = json.dumps(row[key], ensure_ascii=False)
                record = {"system": name, **row}
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=list(record))
                    writer.writeheader()
                writer.writerow(record)
    (args.output / f"{args.split}-scores.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                                            encoding="utf-8")
    write_markdown(summary, args.output / f"{args.split}.md")
    for name in ("baseline", "model"):
        print(name, "micro-F1", round(summary[name]["fields"]["micro"]["f1"], 4), "exact", summary[name]["exact"])


if __name__ == "__main__":
    main()
