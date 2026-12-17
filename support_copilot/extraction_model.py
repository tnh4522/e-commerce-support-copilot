"""Local CPU inference for Vietnamese ticket extraction."""

import json
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import load_model
from torch import nn
from transformers import AutoTokenizer, DistilBertConfig, DistilBertModel

INTENTS = ("tracking", "return_exchange", "refund", "other_review")
FIELDS = ("order_id", "product", "reason")
TAGS = ("O", *(f"{prefix}-{field}" for field in FIELDS for prefix in ("B", "I")))
MAX_LENGTH = 128


class TicketModel(nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = encoder
        self.dropout = nn.Dropout(0.1)
        self.entities = nn.Linear(encoder.config.dim, len(TAGS))
        self.intents = nn.Linear(encoder.config.dim, len(INTENTS))

    def forward(self, input_ids, attention_mask):
        states = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        states = self.dropout(states)
        mask = attention_mask.unsqueeze(-1)
        pooled = (states * mask).sum(dim=1) / mask.sum(dim=1).clamp_min(1)
        return self.entities(states), self.intents(pooled)


def decode_entities(text, predictions):
    """Decode BIO across consecutive windows using original character offsets."""
    spans = []
    current = None
    for (start, end), tag_index in predictions:
        if start == end:
            continue
        tag = TAGS[tag_index]
        if tag == "O":
            current = None
            continue
        prefix, field = tag.split("-", 1)
        if prefix == "I" and current is not None and current["label"] == field:
            current["end"] = end
        else:
            current = {"label": field, "start": start, "end": end}
            spans.append(current)
    return [dict(span, text=text[span["start"]:span["end"]]) for span in spans]


def eligible_for_routing(prediction):
    order_ids = {span["text"].casefold() for span in prediction["entities"] if span["label"] == "order_id"}
    return prediction["intent"] != "other_review" and len(order_ids) <= 1


def decode_tags(scores, continuations, decoder):
    if not decoder or not len(scores):
        return scores.argmax(axis=1)
    transition = np.asarray(decoder["log_transition"]) * decoder["transition_weight"]
    adjusted = scores - decoder["prior_correction"] * np.asarray(decoder["log_loss_weights"])
    legal = np.ones(transition.shape, dtype=bool)
    within = np.zeros(transition.shape, dtype=bool)
    for previous, p in enumerate(TAGS):
        for current, c in enumerate(TAGS):
            extension = c.startswith("I-") and p != "O" and p[2:] == c[2:]
            legal[previous, current] = not c.startswith("I-") or extension
            within[previous, current] = (p == c == "O") or extension
    boundaries = np.where(legal, transition, -np.inf)
    subwords = np.where(within, transition, -np.inf)
    best = adjusted[0].copy()
    best[[tag.startswith("I-") for tag in TAGS]] = -np.inf
    paths = []
    for row, continuation in zip(adjusted[1:], continuations[1:]):
        options = best[:, None] + (subwords if continuation else boundaries)
        paths.append(options.argmax(axis=0))
        best = options.max(axis=0) + row
    tags = [int(best.argmax())]
    for choices in reversed(paths):
        tags.append(int(choices[tags[-1]]))
    return tags[::-1]


class TicketExtractor:
    def __init__(self, tokenizer, model, review_threshold=1.01, decoder=None):
        self.tokenizer = tokenizer
        self.model = model
        self.review_threshold = review_threshold
        self.decoder = decoder

    @torch.inference_mode()
    def predict(self, text):
        self.model.eval()
        windows = self.tokenizer(
            text, max_length=MAX_LENGTH, truncation=True,
            return_offsets_mapping=True, return_overflowing_tokens=True,
        )
        spans = []
        emissions = []
        continuations = []
        intent_sum = torch.zeros(len(INTENTS))
        token_count = 0
        for ids, offsets in zip(windows["input_ids"], windows["offset_mapping"]):
            inputs = torch.tensor([ids], dtype=torch.long)
            entity_scores, intent_scores = self.model(inputs, torch.ones_like(inputs))
            tokens = self.tokenizer.convert_ids_to_tokens(ids)
            for token, offset, logits in zip(tokens, offsets, entity_scores[0]):
                if offset[0] != offset[1]:
                    spans.append(offset)
                    emissions.append(logits.numpy())
                    continuations.append(token.startswith("##"))
            length = max(1, sum(start != end for start, end in offsets))
            intent_sum += intent_scores[0] * length
            token_count += length
        probabilities = (intent_sum / token_count).softmax(0)
        best = int(probabilities.argmax())
        scores = np.asarray(emissions).reshape(-1, len(TAGS))
        tags = decode_tags(scores, continuations, self.decoder)
        prediction = {
            "intent": INTENTS[best], "confidence": float(probabilities[best]),
            "entities": decode_entities(text, zip(spans, tags)),
        }
        prediction["needs_review"] = (
            not eligible_for_routing(prediction) or prediction["confidence"] < self.review_threshold
        )
        return prediction


def load_extractor(path):
    """Open a self-contained fine-tuned artifact, with zero Hub requests."""
    path = Path(path)
    manifest = json.loads((path / "extraction.json").read_text(encoding="utf-8"))
    if (manifest.get("intents") != list(INTENTS) or manifest.get("tags") != list(TAGS)
            or manifest.get("max_length") != MAX_LENGTH):
        raise ValueError("Checkpoint schema is incompatible with this extractor")
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    config = DistilBertConfig.from_json_file(str(path / "config.json"))
    model = TicketModel(DistilBertModel(config))
    load_model(model, str(path / "model.safetensors"), strict=True, device="cpu")
    tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True, use_fast=True)
    return TicketExtractor(tokenizer, model.eval(), manifest.get("review_threshold", 1.01),
                           manifest.get("decoder"))
