"""Score two frozen local checkpoints on the same original and new messages."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from support_copilot.eval_extraction import ROOT, evaluate, folded, read_data, sha

DATA = ROOT / "data/extraction"
MODELS = ROOT / "artifacts/extraction"


def span_match(gold, predicted):
    overlaps = [p for p in predicted if p["start"] < gold["end"] and gold["start"] < p["end"]]
    same = [p for p in overlaps if p["label"] == gold["label"]]
    if any(p["start"] == gold["start"] and p["end"] == gold["end"] for p in same):
        return "correct", same
    if same:
        return "boundary", same
    return ("wrong_label", overlaps) if overlaps else ("missed", [])


def span_errors(details):
    """Classify each gold span once, preferring same-label overlaps."""
    counts = defaultdict(Counter)
    for row in details:
        for span in row["gold"]:
            category, _ = span_match(span, row["predicted"])
            counts[span["label"]][category] += 1
    return counts


def follow_product_boundaries(versions, output):
    """Follow the original boundary errors even when a later model misses the span."""
    transitions = defaultdict(Counter)
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        names = ["id", "gold", "start", "end", "v2_overlaps", "v3_overlaps", "v3_outcome", "v3_exact_ticket"]
        writer = csv.DictWriter(handle, fieldnames=names)
        writer.writeheader()
        for old, new in zip(versions["v2"], versions["v3"], strict=True):
            if old["id"] != new["id"]:
                raise ValueError("Mismatched sample IDs")
            for span in old["gold"]:
                if span["label"] != "product":
                    continue
                before, v2_spans = span_match(span, old["predicted"])
                after, v3_spans = span_match(span, new["predicted"])
                transitions[before][after] += 1
                if before == "boundary":
                    writer.writerow({"id": old["id"], "gold": span["text"], "start": span["start"], "end": span["end"],
                                     "v2_overlaps": json.dumps(v2_spans, ensure_ascii=False),
                                     "v3_overlaps": json.dumps(v3_spans, ensure_ascii=False),
                                     "v3_outcome": after, "v3_exact_ticket": new["exact"]})
    return transitions


def validate_partitions(partitions):
    used = {}
    for name, rows in partitions.items():
        for key in ("id", "text", "group"):
            values = {r[key] for r in rows}
            if key == "text":
                values = {" ".join(folded(s).split()) for s in values}
            for value in values:
                if (key, value) in used:
                    raise ValueError(f"Shared {key} between {name} and {used[key, value]}: {value}")
                used[key, value] = name


def follow_shifted_spans(archived_csv, versions, output):
    """Revisit products v2 started and ended too early, including later misses."""
    by_id = {v: {row["id"]: row for row in rows} for v, rows in versions.items()}
    outcomes = Counter()
    with archived_csv.open(encoding="utf-8-sig", newline="") as src, output.open(
            "w", encoding="utf-8-sig", newline="") as dst:
        fields = ["id", "gold", "start", "end", "v2_overlaps", "v3_overlaps", "v4_overlaps",
                  "v3_outcome", "v4_outcome", "v3_exact_ticket", "v4_exact_ticket"]
        writer = csv.DictWriter(dst, fields)
        writer.writeheader()
        for entry in csv.DictReader(src):
            start, end = int(entry["start"]), int(entry["end"])
            if not any(s["start"] < start and s["end"] < end
                       for s in json.loads(entry["v2_overlaps"])):
                continue
            for v in ("v3", "v4"):
                row = by_id[v][entry["id"]]
                gold = next(span for span in row["gold"] if span["label"] == "product" and
                            (span["start"], span["end"], span["text"]) == (start, end, entry["gold"]))
                outcome, spans = span_match(gold, row["predicted"])
                entry[f"{v}_outcome"] = outcome
                entry[f"{v}_overlaps"] = json.dumps(spans, ensure_ascii=False)
                entry[f"{v}_exact_ticket"] = row["exact"]
            outcomes[entry["v4_outcome"]] += 1
            writer.writerow(entry)
    return outcomes


def follow_reason_regressions(archived_csv, versions, output):
    """Follow previously lost gold reasons and tickets on the same messages."""
    recovered_reasons = Counter()
    recovered_tickets = {}
    with archived_csv.open(encoding="utf-8-sig", newline="") as src, (
            output / "reason-followup.csv").open("w", encoding="utf-8-sig", newline="") as dst:
        fields = ["id", "reason", "start", "end", "v3_outcome", "v4_outcome", "v5_outcome",
                  "v4_overlaps", "v5_overlaps"]
        writer = csv.DictWriter(dst, fields)
        writer.writeheader()
        for old, v4, v5 in zip(csv.DictReader(src), versions["v4"], versions["v5"], strict=True):
            if (old["id"] != v4["id"] or v4["id"] != v5["id"] or json.loads(old["gold"]) != v4["gold"]
                    or json.loads(old["v4_spans"]) != v4["predicted"] or old["v4_intent"] != v4["predicted_intent"]):
                raise ValueError("The paired v4 predictions must reproduce the historical messages")
            if old["v3_exact"] == "True" and not v4["exact"]:
                recovered_tickets[v4["id"]] = v5["exact"]
            for span in v4["gold"]:
                if span["label"] != "reason":
                    continue
                before, _ = span_match(span, json.loads(old["v3_spans"]))
                baseline, v4_spans = span_match(span, v4["predicted"])
                after, v5_spans = span_match(span, v5["predicted"])
                if before == "correct" and baseline != "correct":
                    recovered_reasons[after] += 1
                writer.writerow({"id": v4["id"], "reason": span["text"], "start": span["start"], "end": span["end"],
                                 "v3_outcome": before, "v4_outcome": baseline, "v5_outcome": after,
                                 "v4_overlaps": json.dumps(v4_spans, ensure_ascii=False),
                                 "v5_overlaps": json.dumps(v5_spans, ensure_ascii=False)})
    return {"previously_lost_reasons": recovered_reasons, "previously_regressed_tickets": recovered_tickets}


def run(output, candidate="v2"):
    from support_copilot.extraction_model import load_extractor

    files = {"original": DATA / "messages.jsonl", "extra": DATA / "v2/train-extra.jsonl",
             "blind": DATA / "v2/blind.jsonl"}
    reference = f"v{int(candidate[1:]) - 1}"
    test_splits = ["dev", "test", "blind"]
    for v in range(3, int(candidate[1:]) + 1):
        files[f"extra_v{v}"] = DATA / f"v{v}/train-extra.jsonl"
        files[f"blind_v{v}"] = DATA / f"v{v}/blind.jsonl"
        test_splits.append(f"blind_v{v}")
    original = read_data(files["original"])
    partitions = {s: [r for r in original if r["split"] == s] for s in ("train", "dev", "test")}
    for name, path in files.items():
        if name == "original":
            continue
        rows = read_data(path)
        split = "train" if name.startswith("extra") else "test"
        if not rows or any(r["split"] != split for r in rows):
            raise ValueError(f"Expected {path} to contain only {split} rows")
        partitions[name] = rows
    validate_partitions(partitions)
    scores = {"data_sha256": {name: sha(path) for name, path in files.items()},
              "data_rows": {k: len(v) for k, v in partitions.items()},
              "scorer_sha256": sha(ROOT / "support_copilot/eval_extraction.py"),
              "checkpoint_sha256": {}, "samples": {}}
    predictions = defaultdict(dict)
    for version in (reference, candidate):
        path = MODELS / "model" if version == "v1" else MODELS / version / "model"
        scores["checkpoint_sha256"][version] = {p.name: sha(p) for p in sorted(path.iterdir()) if p.is_file()}
        manifest = json.loads((path / "extraction.json").read_text(encoding="utf-8"))
        if manifest["weight_sha256"] != scores["checkpoint_sha256"][version]["model.safetensors"]:
            raise ValueError(f"Weight checksum differs from {version} training manifest")
        if manifest["data_sha256"] != scores["data_sha256"]["original"]:
            raise ValueError(f"Original dataset differs from the {version} training manifest")
        if version == "v2" and manifest["extra_train_sha256"] != scores["data_sha256"]["extra"]:
            raise ValueError("Supplementary training dataset differs from the v2 training manifest")
        if int(version[1:]) >= 3:
            number = int(version[1:])
            sources = [s["sha256"] for s in manifest["training_augmentations"]]
            keys = ["extra"] + [f"extra_v{n}" for n in range(3, number + 1)]
            expected = [scores["data_sha256"][s] for s in keys]
            parent = MODELS / f"v{number - 1}/model/extraction.json"
            parent_sha = json.loads(parent.read_text(encoding="utf-8"))["weight_sha256"]
            if sources != expected or manifest["warm_start_sha256"] != parent_sha:
                raise ValueError(f"{version} training corpus or parent checkpoint mismatch")
        predictor = load_extractor(path)
        for split in test_splits:
            sample = partitions[split]
            metrics, details = evaluate(sample, predictor)
            metrics["span_errors"] = span_errors(details)
            scores["samples"].setdefault(split, {})[version] = metrics
            predictions[split][version] = details
        del predictor

    archive = ROOT / "reports/extraction"
    if candidate == "v2":
        previous = json.loads((archive / "test-scores.json").read_text(encoding="utf-8"))
        reference_scores = {"test": previous["model"]}
        checkpoint_hashes = previous["checkpoint_files_sha256"]
        data_hashes = {"original": previous["data_sha256"]}
    else:
        previous = json.loads((archive / reference / "comparison.json").read_text(encoding="utf-8"))
        reference_scores = {s: pair[reference] for s, pair in previous["samples"].items()}
        checkpoint_hashes = previous["checkpoint_sha256"][reference]
        data_hashes = previous["data_sha256"]
    if any(scores["data_sha256"][s] != fingerprint for s, fingerprint in data_hashes.items()):
        raise RuntimeError("Reference dataset checksum mismatch")
    if scores["checkpoint_sha256"][reference] != checkpoint_hashes:
        raise RuntimeError(f"Reference checkpoint differs from archived {reference}")
    for split, recorded in reference_scores.items():
        for metric in ("fields", "confusion", "exact"):
            if scores["samples"][split][reference][metric] != recorded[metric]:
                raise RuntimeError(f"{split} {metric} does not reproduce archived {reference}")

    output.mkdir(parents=True, exist_ok=True)
    for split, versions in predictions.items():
        transitions = Counter()
        with (output / f"{split}-paired.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            names = ["id", "group", "text", "gold_intent", "gold"]
            names.extend(f"{v}_{k}" for v in (reference, candidate) for k in ("intent", "spans", "exact"))
            writer = csv.DictWriter(stream, fieldnames=names)
            writer.writeheader()
            for old, new in zip(versions[reference], versions[candidate], strict=True):
                if old["id"] != new["id"]:
                    raise ValueError("Mismatched sample IDs")
                record = {"id": old["id"], "group": old["group"], "text": old["text"],
                          "gold_intent": old["intent"], "gold": json.dumps(old["gold"], ensure_ascii=False)}
                for v, r in ((reference, old), (candidate, new)):
                    record[f"{v}_intent"] = r["predicted_intent"]
                    record[f"{v}_spans"] = json.dumps(r["predicted"], ensure_ascii=False)
                    record[f"{v}_exact"] = r["exact"]
                writer.writerow(record)
                transitions[(old["exact"], new["exact"])] += 1
        sample_scores = scores["samples"][split]
        sample_scores["paired_exact"] = {
            "both_correct": transitions[True, True], "fixed": transitions[False, True],
            "regressed": transitions[True, False], "both_wrong": transitions[False, False],
        }
        before, after = sample_scores[reference], sample_scores[candidate]
        sample_scores["delta"] = {
            "field_f1_percentage_points": {
                field: 100 * (after["fields"][field]["f1"] - before["fields"][field]["f1"])
                for field in before["fields"]
            },
            "exact_tickets": after["exact"] - before["exact"],
            "exact_percentage_points": 100 * (after["exact"] - before["exact"]) / before["n"],
        }
    if candidate == "v3":
        scores["diagnostic_product_transitions"] = follow_product_boundaries(predictions["blind"], output / "boundary-followup.csv")
    if candidate == "v4":
        scores["four_shifted_products"] = follow_shifted_spans(
            archive / "v3/boundary-followup.csv", predictions["blind"], output / "four-case-followup.csv")
    if candidate == "v5":
        scores["reason_followup"] = follow_reason_regressions(
            archive / "v4/blind_v3-paired.csv", predictions["blind_v3"], output)
    (output / "comparison.json").write_text(json.dumps(scores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, sample in scores["samples"].items():
        print(name, "fixed", sample["paired_exact"]["fixed"], "regressed", sample["paired_exact"]["regressed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/runtime/extraction-comparison")
    parser.add_argument("--candidate", choices=("v2", "v3", "v4", "v5"), default="v2")
    args = parser.parse_args()
    run(args.output, args.candidate)
