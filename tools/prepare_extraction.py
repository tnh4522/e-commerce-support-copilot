"""Reconstruct the released v5 CPU checkpoint from the pinned base and fine-tuned tensors."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from safetensors import safe_open
from safetensors.torch import save_file

RELEASE = Path(__file__).resolve().parents[1] / "artifacts/extraction/v5"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(base=None, output=None):
    manifest = json.loads((RELEASE / "model/extraction.json").read_text(encoding="utf-8"))
    target = output or RELEASE / "model/model.safetensors"
    expected = manifest["weight_sha256"]
    if target.is_file() and sha256(target) == expected:
        return target
    if base is None:
        from huggingface_hub import hf_hub_download

        base_file = Path(hf_hub_download(manifest["base_model"], "model.safetensors",
                                         revision=manifest["base_revision"]))
    else:
        base_file = base / "model.safetensors"
    if sha256(base_file) != manifest["base_sha256"]:
        raise ValueError("Base weights differ from the release manifest")

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        staged = Path(directory) / target.name
        with safe_open(base_file, framework="pt", device="cpu") as source, safe_open(
                RELEASE / "fine-tuned.safetensors", framework="pt", device="cpu") as trained:
            tensors = {key: trained.get_tensor(key) for key in trained.keys()}
            for key in source.keys():
                if key.startswith("distilbert."):
                    name = "encoder." + key.removeprefix("distilbert.")
                    if name not in tensors:
                        tensors[name] = source.get_tensor(key)
            save_file(tensors, staged)
        if sha256(staged) != expected:
            raise ValueError("Reconstructed weights differ from the evaluated v5 checkpoint")
        staged.replace(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, help="Directory containing the pinned base model.safetensors")
    parser.add_argument("--output-file", type=Path, help="Alternative destination for the full weight file")
    args = parser.parse_args()
    print(f"Verified v5 checkpoint: {prepare(args.base, args.output_file)}")
