"""Fine-tune a pinned multilingual DistilBERT using only train/dev records."""

import argparse
import hashlib
import json
import platform
import random
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

import psutil
import numpy as np
import torch
import transformers
from safetensors.torch import save_model
from transformers import AutoTokenizer, DistilBertModel

from support_copilot.extraction_model import (
    INTENTS, MAX_LENGTH, TAGS, TicketExtractor, TicketModel, eligible_for_routing, load_extractor,
)

BASE = "distilbert/distilbert-base-multilingual-cased"
REVISION = "45c032ab32cc946ad88a166f7cb282f58c753c2e"
WEIGHTS_SHA = "fcf002be901b9ad708e0df430b8d18deaa4b3fe3519e24e9017a5ee17ca2c228"


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def encode(rows, tokenizer):
    samples = []
    for row in rows:
        encoding = tokenizer(row["text"], max_length=MAX_LENGTH, truncation=True,
                             return_overflowing_tokens=True, return_offsets_mapping=True)
        seen = set()
        entities = row["entities"]
        for ids, offsets in zip(encoding["input_ids"], encoding["offset_mapping"]):
            labels = []
            for start, end in offsets:
                label = -100 if start == end else 0
                for index, entity in enumerate(entities):
                    if start != end and start < entity["end"] and end > entity["start"]:
                        prefix = "I" if index in seen else "B"
                        label = TAGS.index(f"{prefix}-{entity['label']}")
                        seen.add(index)
                        break
                labels.append(label)
            samples.append((ids, labels, INTENTS.index(row["intent"])))
        if len(seen) != len(entities):
            raise ValueError(f"Could not tokenize all entity spans in {row['id']}")
    return samples


def collate(samples, pad_id):
    width = max(len(ids) for ids, _, _ in samples)
    ids = torch.full((len(samples), width), pad_id, dtype=torch.long)
    mask = torch.zeros_like(ids)
    labels = torch.full_like(ids, -100)
    intents = []
    for i, (sequence, tags, intent) in enumerate(samples):
        length = len(sequence)
        ids[i, :length] = torch.tensor(sequence)
        mask[i, :length] = 1
        labels[i, :length] = torch.tensor(tags)
        intents.append(intent)
    return ids, mask, labels, torch.tensor(intents)


def entity_training_loss(scores, gold, weights, boundary_weight):
    flat_scores = scores.flatten(0, 1)
    if boundary_weight == 1:
        return torch.nn.functional.cross_entropy(flat_scores, gold.flatten(), weight=weights)
    begin = gold == TAGS.index("B-product")
    inside = gold == TAGS.index("I-product")
    product = begin | inside
    next_inside = torch.nn.functional.pad(inside[:, 1:], (0, 1))
    previous_product = torch.nn.functional.pad(product[:, :-1], (1, 0))
    boundary = begin | (product & ~next_inside) | (previous_product & ~inside)
    multipliers = 1 + (boundary_weight - 1) * boundary
    losses = torch.nn.functional.cross_entropy(flat_scores, gold.flatten(), weight=weights, reduction="none")
    valid = gold != -100
    normalizer = (weights[gold[valid]] * multipliers[valid]).sum()
    return (losses.view_as(gold) * multipliers).sum() / normalizer


def measure_dev(extractor, rows, focus_spans=False):
    correct = Counter()
    guessed = Counter()
    gold = Counter()
    tp = fp = fn = 0
    expected_fields = Counter()
    predicted_fields = Counter()
    correct_fields = Counter()
    exact = 0
    for row in rows:
        result = extractor.predict(row["text"])
        intent = result["intent"]
        guessed[intent] += 1
        gold[row["intent"]] += 1
        correct[intent] += int(intent == row["intent"])
        expected = {(s["label"], s["start"], s["end"]) for s in row["entities"]}
        prediction = {(s["label"], s["start"], s["end"]) for s in result["entities"]}
        expected_fields.update(s[0] for s in expected)
        predicted_fields.update(s[0] for s in prediction)
        correct_fields.update(s[0] for s in expected & prediction)
        exact += intent == row["intent"] and expected == prediction
        tp += len(expected & prediction)
        fp += len(prediction - expected)
        fn += len(expected - prediction)
    entity_f1 = 2 * tp / max(1, 2 * tp + fp + fn)
    intent_f1 = sum(2 * correct[i] / max(1, guessed[i] + gold[i]) for i in INTENTS) / len(INTENTS)
    field_f1 = {f"{field}_f1": 2 * correct_fields[field] / max(1, predicted_fields[field] + expected_fields[field])
                for field in ("product", "reason", "order_id")}
    selection_score = (entity_f1 + intent_f1) / 2
    if focus_spans:
        selection_score = (field_f1["product_f1"] + field_f1["reason_f1"] + exact / len(rows)) / 3
    return {"entity_micro_f1": entity_f1, "intent_macro_f1": intent_f1, **field_f1,
            "exact_tickets": exact, "selection_score": selection_score}


def transition_prior(samples):
    transitions = np.ones((len(TAGS), len(TAGS)))
    tag_counts = np.zeros(len(TAGS))
    for _, labels, _ in samples:
        sequence = [i for i in labels if i >= 0]
        for tag in sequence:
            tag_counts[tag] += 1
        for left, right in zip(sequence, sequence[1:]):
            transitions[left, right] += 1
    log_probs = np.log(transitions / transitions.sum(axis=1, keepdims=True)).tolist()
    log_weights = (0.5 * np.log(tag_counts.max() / np.maximum(tag_counts, 1))).tolist()
    return {"log_transition": log_probs, "log_loss_weights": log_weights}


def calibrate_checkpoint(path, dev_rows, train_rows, focus_spans=False):
    started = time.perf_counter()
    if not dev_rows or any(row["split"] != "dev" for row in dev_rows):
        raise ValueError("Confidence calibration requires exclusively dev examples")
    extractor = load_extractor(path)
    if not train_rows or any(row["split"] != "train" for row in train_rows):
        raise ValueError("Transition estimation requires exclusively train examples")
    prior = transition_prior(encode(train_rows, extractor.tokenizer))
    selection_key = "selection_score" if focus_spans else "entity_micro_f1"
    extractor.decoder = None
    metrics = measure_dev(extractor, dev_rows, focus_spans)
    best_score = metrics[selection_key]
    trials = [{"method": "greedy", **metrics}]
    selected = None
    for weight, correction in [(0., 0.), (0.5, 0.), (1., 0.), (0.5, 1.), (1., 1.)]:
        extractor.decoder = {**prior, "transition_weight": weight, "prior_correction": correction}
        metrics = measure_dev(extractor, dev_rows, focus_spans)
        trials.append({"method": "viterbi", "transition_weight": weight,
                       "prior_correction": correction, **metrics})
        if metrics[selection_key] > best_score:
            best_score = metrics[selection_key]
            selected = extractor.decoder
    extractor.decoder = selected
    eligible = []
    for row in dev_rows:
        predicted = extractor.predict(row["text"])
        if eligible_for_routing(predicted):
            eligible.append((predicted["confidence"], predicted["intent"] == row["intent"]))
    candidates = []
    threshold = 1.01
    for cut in [n / 10 for n in range(10)] + [0.95, 1.0]:
        outcomes = [correct for confidence, correct in eligible if confidence >= cut]
        candidates.append({"threshold": cut, "correct": sum(outcomes), "total": len(outcomes)})
        if threshold > 1 and len(outcomes) >= 5 and sum(outcomes) / len(outcomes) >= 0.90:
            threshold = cut
    manifest_path = path / "extraction.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["review_threshold"] = threshold
    manifest["decoder"] = selected
    manifest["dev_decoder_trials"] = trials
    manifest["trainer_sha256"] = checksum(Path(__file__))
    manifest["inference_sha256"] = checksum(Path(__file__).parents[1] / "support_copilot/extraction_model.py")
    manifest["calibration"] = {"split": "dev", "rows": len(dev_rows), "eligible": len(eligible),
                               "min_support": 5, "min_intent_accuracy": 0.9, "candidates": candidates}
    manifest["calibration_seconds"] = time.perf_counter() - started
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def train(args):
    if args.product_boundary_weight <= 0 or not np.isfinite(args.product_boundary_weight):
        raise ValueError("The product boundary multiplier must be finite and positive")
    if args.reason_weight <= 0 or not np.isfinite(args.reason_weight):
        raise ValueError("The reason label multiplier must be finite and positive")
    if args.warm_start is not None and (args.extra_train is None or args.output.resolve() == args.warm_start.resolve()):
        raise ValueError("A warm-start run needs training augmentation and a separate output")
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    generator = random.Random(args.seed)
    started = time.perf_counter()
    if args.base:
        base = args.base
    else:
        from huggingface_hub import snapshot_download
        base = Path(snapshot_download(BASE, revision=REVISION, allow_patterns=[
            "model.safetensors", "config.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt"
        ]))
    if checksum(base / "model.safetensors") != WEIGHTS_SHA:
        raise ValueError("The base weights do not match the pinned pretrained model")
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines() if line.strip()]
    train_rows = [r for r in rows if r["split"] == "train"]
    dev_rows = [r for r in rows if r["split"] == "dev"]
    focus_spans = args.extra_train is not None
    augmentations = []
    if focus_spans:
        if args.output.resolve() == Path("artifacts/extraction/model").resolve():
            raise ValueError("Choose a separate --output directory for augmented training")
        for path in args.extra_train:
            extra_rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                          if line.strip()]
            if not extra_rows or any(r["split"] != "train" for r in extra_rows):
                raise ValueError("--extra-train must contain only training messages")
            train_rows.extend(extra_rows)
            augmentations.append({"path": path.as_posix(), "rows": len(extra_rows), "sha256": checksum(path)})
        for field in ("id", "text"):
            values = [r[field] for r in train_rows + dev_rows]
            if len(set(values)) != len(values):
                raise ValueError(f"Duplicate {field} in train or dev")
        if {r["group"] for r in train_rows} & {r["group"] for r in dev_rows}:
            raise ValueError("Shared train/dev group")
    if not train_rows or not dev_rows:
        raise ValueError("Expected train and dev splits")
    warm_sha = None
    if args.warm_start is None:
        tokenizer = AutoTokenizer.from_pretrained(str(base), local_files_only=True, use_fast=True)
        encoder = DistilBertModel.from_pretrained(str(base), local_files_only=True)
        model = TicketModel(encoder)
        encoder_lr, head_lr = 0.00008, 0.001
    else:
        parent = json.loads((args.warm_start / "extraction.json").read_text(encoding="utf-8"))
        warm_sha = checksum(args.warm_start / "model.safetensors")
        if parent["base_sha256"] != WEIGHTS_SHA or parent["weight_sha256"] != warm_sha:
            raise ValueError("Warm-start base or checkpoint fingerprint mismatch")
        warm = load_extractor(args.warm_start)
        tokenizer, model = warm.tokenizer, warm.model
        encoder = model.encoder
        encoder_lr, head_lr = 0.00002, 0.0002
    encoder.embeddings.requires_grad_(False)
    for layer in encoder.transformer.layer[:-2]:
        layer.requires_grad_(False)
    samples = encode(train_rows, tokenizer)
    counts = Counter(tag for _, tags, _ in samples for tag in tags if tag >= 0)
    weights = torch.tensor([(max(counts.values()) / max(1, counts[i])) ** 0.5 for i in range(len(TAGS))])
    for tag in ("B-reason", "I-reason"):
        weights[TAGS.index(tag)] *= args.reason_weight
    optimizer = torch.optim.AdamW([
        {"params": [p for p in encoder.parameters() if p.requires_grad], "lr": encoder_lr},
        {"params": [*model.intents.parameters(), *model.entities.parameters()], "lr": head_lr},
    ])
    extractor = TicketExtractor(tokenizer, model)
    if focus_spans:
        transition_weight = 1.0
        if len(augmentations) > 1 and args.warm_start and parent.get("decoder"):
            transition_weight = parent["decoder"]["transition_weight"]
        extractor.decoder = {**transition_prior(samples), "transition_weight": transition_weight, "prior_correction": 1.0}
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    tokenizer.save_pretrained(output)
    encoder.config.save_pretrained(output)
    history = []
    best = -1.0
    best_epoch = 0
    best_trainable = {}
    process = psutil.Process()
    peak_rss = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = list(range(len(samples)))
        generator.shuffle(order)
        loss_sum = 0.0
        epoch_start = time.perf_counter()
        for pos in range(0, len(order), args.batch_size):
            batch = [samples[i] for i in order[pos:pos+args.batch_size]]
            ids, mask, targets, intents = collate(batch, tokenizer.pad_token_id)
            optimizer.zero_grad(set_to_none=True)
            entity_scores, intent_scores = model(ids, mask)
            entity_loss = entity_training_loss(entity_scores, targets, weights, args.product_boundary_weight)
            intent_loss = torch.nn.functional.cross_entropy(intent_scores, intents)
            loss = entity_loss + intent_loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            loss_sum += loss.item() * len(batch)
        train_time = time.perf_counter() - epoch_start
        dev_start = time.perf_counter()
        metrics = measure_dev(extractor, dev_rows, focus_spans)
        record = dict(epoch=epoch, loss=loss_sum/len(samples), train_seconds=train_time,
                      dev_seconds=time.perf_counter()-dev_start, **metrics)
        history.append(record)
        if metrics["selection_score"] > best:
            best = metrics["selection_score"]
            best_epoch = epoch
            best_trainable = {name: p.detach().clone() for name, p in model.named_parameters()
                              if p.requires_grad}
        memory = process.memory_info()
        peak_rss = max(peak_rss, getattr(memory, "peak_wset", memory.rss))
        print(json.dumps(record), flush=True)
    model.load_state_dict(best_trainable, strict=False)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staged_weights = Path(temp) / "model.safetensors"
        save_model(model, str(staged_weights))
        staged_weights.replace(output / "model.safetensors")
    info = {
        "base_model": BASE, "base_revision": REVISION, "base_sha256": WEIGHTS_SHA,
        "data_sha256": checksum(args.data), "seed": args.seed, "device": "cpu",
        "cpu": platform.processor(), "platform": platform.platform(), "python": platform.python_version(),
        "torch": torch.__version__, "transformers": transformers.__version__, "threads": args.threads,
        "batch_size": args.batch_size, "epochs": args.epochs, "max_length": MAX_LENGTH,
        "intents": INTENTS, "tags": TAGS, "train_rows": len(train_rows), "dev_rows": len(dev_rows),
        "trainable_parameters": sum(p.numel() for p in model.parameters() if p.requires_grad),
        "total_parameters": sum(p.numel() for p in model.parameters()), "fine_tuned_encoder_layers": 2,
        "encoder_lr": encoder_lr, "head_lr": head_lr, "best_epoch": best_epoch,
        "reason_weight": args.reason_weight,
        "selection": "mean of strict entity micro-F1 and intent macro-F1 on dev",
        "history": history, "total_seconds": time.perf_counter()-started, "peak_rss_bytes": peak_rss,
        "weight_sha256": checksum(output / "model.safetensors"),
        "base_git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "trainer_sha256": checksum(Path(__file__)),
    }
    if focus_spans:
        info.update(training_augmentations=augmentations, extra_train_rows=sum(a["rows"] for a in augmentations),
                    product_boundary_weight=args.product_boundary_weight,
                    selection="mean of strict product F1, strict reason F1 and exact-ticket rate on dev")
        if len(augmentations) == 1:
            info["extra_train_sha256"] = augmentations[0]["sha256"]
    if warm_sha is not None:
        info["warm_start_sha256"] = warm_sha
    (output / "extraction.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    del model, encoder, extractor, optimizer
    calibrate_checkpoint(output, dev_rows, train_rows, focus_spans)
    print(f"Saved epoch {best_epoch} to {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/extraction/messages.jsonl"))
    parser.add_argument("--extra-train", type=Path, action="append", help="Train-only augmentation; repeat for multiple files")
    parser.add_argument("--product-boundary-weight", type=float, default=1.0,
                        help="Token loss multiplier for product starts, ends and the following token")
    parser.add_argument("--reason-weight", type=float, default=1.0,
                        help="Multiply the class weights for beginning and continuation of reason spans")
    parser.add_argument("--warm-start", type=Path, help="Continue from a local extractor using lower learning rates")
    parser.add_argument("--output", type=Path, default=Path("artifacts/extraction/model"))
    parser.add_argument("--base", type=Path, help="Directory with the pinned pretrained snapshot")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--threads", type=int, default=4)
    train(parser.parse_args())
