"""Check paired evaluation and isolation of the extraction corpora."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from support_copilot.eval_extraction import read_data
from tools.compare_extraction import (
    DATA, follow_product_boundaries, follow_reason_regressions, follow_shifted_spans, span_errors, validate_partitions,
)


class TestExtractionComparison(unittest.TestCase):
    def test_data_is_disjoint_across_all_training_and_evaluation_sets(self):
        original = read_data(DATA / "messages.jsonl")
        splits = {s: [r for r in original if r["split"] == s] for s in ("train", "dev", "test")}
        for v in ("v2", "v3", "v4", "v5"):
            train = read_data(DATA / v / "train-extra.jsonl")
            test = read_data(DATA / v / "blind.jsonl")
            self.assertEqual({r["split"] for r in train}, {"train"})
            self.assertEqual({r["split"] for r in test}, {"test"})
            self.assertEqual(len(test), 64)
            splits[v + "_train"] = train
            splits[v + "_test"] = test
        validate_partitions(splits)

    def test_followup_selects_original_double_boundary_errors(self):
        reports = DATA.parents[1] / "reports/extraction/v3"
        with (reports / "blind-paired.csv").open(encoding="utf-8-sig", newline="") as handle:
            v3 = [{"id": r["id"], "gold": json.loads(r["gold"]), "predicted": json.loads(r["v3_spans"]),
                   "exact": r["v3_exact"] == "True"} for r in csv.DictReader(handle)]
        v4 = [{**r, "predicted": [], "exact": False} for r in v3]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "four.csv"
            outcomes = follow_shifted_spans(reports / "boundary-followup.csv", {"v3": v3, "v4": v4}, path)
            self.assertEqual(outcomes, {"missed": 4})
            with path.open(encoding="utf-8-sig") as handle:
                ids = {r["id"] for r in csv.DictReader(handle)}
            self.assertEqual(ids, {"blind2-003", "blind2-004", "blind2-007", "blind2-051"})

    def test_losing_a_boundary_span_is_not_a_fix(self):
        gold = {"start": 0, "end": 8, "label": "product", "text": "sách ảnh"}
        old = {"id": "a", "gold": [gold], "predicted": [{**gold, "end": 4, "text": "sách"}]}
        new = {"id": "a", "gold": [gold], "predicted": [], "exact": False}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "follow.csv"
            transitions = follow_product_boundaries({"v2": [old], "v3": [new]}, path)
            self.assertEqual(transitions["boundary"], {"missed": 1})
            with path.open(encoding="utf-8-sig") as handle:
                self.assertEqual(next(csv.DictReader(handle))["v3_outcome"], "missed")

    def test_followup_selects_the_six_lost_reasons_and_three_regressed_tickets(self):
        archive = DATA.parents[1] / "reports/extraction/v4/blind_v3-paired.csv"
        with archive.open(encoding="utf-8-sig", newline="") as handle:
            v4 = [{"id": r["id"], "gold": json.loads(r["gold"]), "predicted": json.loads(r["v4_spans"]),
                   "predicted_intent": r["v4_intent"], "exact": r["v4_exact"] == "True"} for r in csv.DictReader(handle)]
        v5 = [{**r, "predicted": r["gold"], "exact": True} for r in v4]
        with tempfile.TemporaryDirectory() as folder:
            result = follow_reason_regressions(archive, {"v4": v4, "v5": v5}, Path(folder))
            self.assertEqual(result["previously_lost_reasons"], {"correct": 6})
            self.assertEqual(result["previously_regressed_tickets"], dict.fromkeys(("b3-015", "b3-023", "b3-036"), True))

    def test_error_types_are_exclusive_for_each_gold_span(self):
        def span(label, start, end):
            return {"label": label, "start": start, "end": end}

        actual = span_errors([{
            "gold": [span("product", 0, 6), span("reason", 7, 11),
                     span("reason", 12, 14), span("product", 20, 24)],
            "predicted": [span("product", 0, 6), span("reason", 7, 10), span("product", 12, 14)],
        }])
        self.assertEqual(actual["product"], {"correct": 1, "missed": 1})
        self.assertEqual(actual["reason"], {"boundary": 1, "wrong_label": 1})
