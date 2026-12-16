"""Compare trusted source archives and this candidate with one offline scorer."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from support_copilot.config import DEFAULT_EVAL_PATH, PROJECT_ROOT, Settings
from support_copilot.evaluate import export_human_review_template, score_predictions
from support_copilot.reporting import text_sha256
from support_copilot.run_batch import (
    CONFIRMATION_PATH, HOLDOUT_PATH, RC3_PATH, RC4_PATH, WEEK5_PATH, WEEK6_PATH, WEEK7_PATH,
    PHRASES_PATH, WEEK8_PATH, RECHECK_PATH, load_eval_questions, run_batch_predictions,
)

# v0.1 expects the category and family for display and only times generation.
# Keep the archive untouched and time the same service boundary in its own process.
LEGACY = """
import json, sys, time
from pathlib import Path
from support_copilot import run_batch as batch
from support_copilot.config import Settings
assert Path(batch.__file__).resolve().parent.parent == Path.cwd()
loader = batch.load_eval_questions
batch.load_eval_questions = lambda *a, **kw: [
    dict(q, category="blind", question_family="blind") for q in loader(*a, **kw)
]
ask = batch.SupportCopilotService.ask
times = []
def timed(*a, **kw):
    start = time.perf_counter()
    draft = ask(*a, **kw)
    times.append(round((time.perf_counter()-start)*1000, 3))
    return draft
batch.SupportCopilotService.ask = timed
bundle = batch.run_batch_predictions(settings=Settings(data_dir=Path(sys.argv[1])),
                                     split=sys.argv[2], eval_path=Path(sys.argv[3]))
for row, elapsed in zip(bundle["predictions"], times, strict=True):
    row["request_latency_ms"] = elapsed
print(json.dumps(bundle))
"""


def fingerprint(root):
    files = sorted(p for p in (root / "support_copilot").rglob("*")
                   if p.suffix in {".py", ".css", ".html", ".js"})
    manifest = {p.relative_to(root).as_posix(): text_sha256(p) for p in files}
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def compare(baseline: Path, out: Path, rc1: Path | None = None, rc2: Path | None = None,
            *, baseline_name: str = "v01"):
    roots = {baseline_name: baseline, "rc": PROJECT_ROOT}
    archives = {name: path for name, path in (("rc1", rc1), ("rc2", rc2)) if path is not None}
    if baseline_name in {"rc3", "rc4"}:
        archives[baseline_name] = baseline
    roots.update(archives)
    for version, root in roots.items():
        for name in ("corpus.json", "orders.json", "eval/questions.jsonl"):
            if text_sha256(root / "data" / name) != text_sha256(PROJECT_ROOT / "data" / name):
                raise ValueError(f"{version} inputs differ: {name}")
    hashes = {version: fingerprint(root) for version, root in roots.items()}
    for version in archives:
        week = {"rc1": "week5", "rc2": "week6", "rc3": "week6", "rc4": "week7"}[version]
        previous = PROJECT_ROOT / "reports" / week / "comparison.json"
        if hashes[version] != json.loads(previous.read_text(encoding="utf-8"))["sources_sha256"]["rc"]:
            raise ValueError(f"{version} source differs from the {week} report")
    out.mkdir(parents=True, exist_ok=False)
    report = {"python": platform.python_version(), "platform": platform.system(),
              "sources_sha256": hashes, "scoring_phrases_sha256": text_sha256(PHRASES_PATH), "runs": {}}
    for group, path in (("dev", DEFAULT_EVAL_PATH), ("test", DEFAULT_EVAL_PATH),
                        ("regression", HOLDOUT_PATH), ("week5", WEEK5_PATH),
                        ("week6", WEEK6_PATH), ("v4", RC3_PATH), ("v5", WEEK7_PATH),
                        ("v6", RC4_PATH), ("v7", WEEK8_PATH), ("v8", RECHECK_PATH),
                        ("confirmation", CONFIRMATION_PATH)):
        split = group if path == DEFAULT_EVAL_PATH else "all"
        with TemporaryDirectory() as temp:
            root = Path(temp)
            bundles = {}
            if baseline_name == "v01":
                legacy = subprocess.check_output(
                    [sys.executable, "-E", "-X", "utf8", "-c", LEGACY,
                     str(root / "v01"), split, str(path)], cwd=baseline, encoding="utf-8")
                bundles["v01"] = json.loads(legacy)
            for version, archive in archives.items():
                # Run the archived CLI without importing it into the current interpreter.
                prediction = root / f"{version}.json"
                subprocess.run(
                    [sys.executable, "-E", "-X", "utf8", "-m", "support_copilot.run_batch",
                     "--provider", "extractive", "--retrieval", "lexical", "--split", split,
                     "--data-dir", str(root / version), "--eval-path", str(path),
                     "--output", str(prediction)], cwd=archive, check=True, stdout=subprocess.DEVNULL)
                bundles[version] = json.loads(prediction.read_text(encoding="utf-8"))
            bundles["rc"] = run_batch_predictions(
                settings=Settings(data_dir=root / "rc"), split=split, eval_path=path)
        gold = load_eval_questions(path, split)
        report["runs"][group] = {}
        for version, data in bundles.items():
            meta = data["metadata"]
            if (meta["provider"], meta["business_date"], meta["top_k"],
                    meta["requested_retrieval_mode"]) != ("extractive", "2026-12-13", 4, "lexical"):
                raise ValueError("Unexpected benchmark configuration")
            rows = data["predictions"]
            if [r["id"] for r in rows] != [q["id"] for q in gold]:
                raise ValueError("Prediction IDs differ from frozen inputs")
            prefix = out / f"{group}-{version}"
            write_json(prefix.with_suffix(".json"), data)
            export_human_review_template(gold_questions=gold, prediction_bundle=data,
                                         output_csv=prefix.with_suffix(".csv"))
            score = score_predictions(gold_questions=gold, prediction_bundle=data)
            write_json(out / f"{prefix.name}-scores.json", score)
            ms = sorted(r["request_latency_ms"] for r in rows)
            result = {"request_ms": {"median": statistics.median(ms), "p95": ms[math.ceil(.95 * len(ms))-1]},
                      "summary": score["summary"], "scorer": score["scorer_version"]}
            if version != "v01":
                result["metadata"] = meta
            report["runs"][group][version] = result
            print(prefix.name, score["summary"]["status_routing"]["correct"], "/", len(rows),
                  result["request_ms"])
    if any(fingerprint(root) != hashes[version] for version, root in roots.items()):
        raise RuntimeError("Source changed during the benchmark")
    write_json(out / "comparison.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Trusted baseline source directory")
    parser.add_argument("--baseline-name", choices=("v01", "rc3", "rc4"), default="v01",
                        help="Use the v0.1 adapter or a pinned English release candidate CLI")
    parser.add_argument("--rc1", type=Path, help="Optional trusted week 5 source directory")
    parser.add_argument("--rc2", type=Path, help="Optional trusted week 6 source directory")
    parser.add_argument("out", type=Path, help="New output directory for raw local results")
    args = parser.parse_args()
    compare(args.baseline.resolve(), args.out.resolve(),
            args.rc1.resolve() if args.rc1 else None, args.rc2.resolve() if args.rc2 else None,
            baseline_name=args.baseline_name)
