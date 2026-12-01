"""Merge a LoRA adapter into its base model, one weight file at a time, and make a GGUF.

    python training/merge_to_gguf.py --base-dir BASE --adapter-dir ADAPTER --out-dir OUT
        [--llama-cpp DIR --quant Q4_K_M]

For every *.safetensors file of the base model, each weight W that the adapter changes
becomes W + (B @ A) * lora_alpha / r, computed in float32 and stored back in W's own
dtype; every other tensor is copied unchanged. Only one file is in memory at a time, so a
14B model merges in a few GB of RAM. The config and tokenizer files are copied, and the
result is a normal Hugging Face model folder in OUT/merged.

With --llama-cpp (a llama.cpp checkout with llama-quantize built in build/bin), the merged
folder is converted with convert_hf_to_gguf.py to OUT/model-f16.gguf and quantized to
OUT/model-<QUANT>.gguf; the f16 file and the merged folder are then deleted to save disk.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import torch
from safetensors.torch import load_file, save_file

COPY = (
    "config.json",
    "generation_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
    "special_tokens_map.json",
    "added_tokens.json",
    "model.safetensors.index.json",
)


def lora_pairs(adapter_dir: Path) -> tuple[dict[str, tuple[torch.Tensor, torch.Tensor]], float]:
    config = json.loads((adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
    if config.get("use_rslora") or config.get("use_dora"):
        raise SystemExit("rsLoRA and DoRA adapters are not supported")
    scale = config["lora_alpha"] / config["r"]
    tensors = load_file(str(adapter_dir / "adapter_model.safetensors"))
    pairs: dict[str, list] = {}
    for key, tensor in tensors.items():
        for part, index in ((".lora_A.weight", 0), (".lora_B.weight", 1)):
            if key.endswith(part):
                module = key[: -len(part)].removeprefix("base_model.model.")
                pairs.setdefault(module + ".weight", [None, None])[index] = tensor
    unknown = [k for k in tensors if ".lora_A." not in k and ".lora_B." not in k]
    if unknown:
        raise SystemExit(f"adapter has tensors that are not LoRA pairs: {unknown[:5]}")
    incomplete = [k for k, (a, b) in pairs.items() if a is None or b is None]
    if incomplete:
        raise SystemExit(f"incomplete LoRA pairs: {incomplete[:5]}")
    return {k: (a, b) for k, (a, b) in pairs.items()}, scale


def merge(base_dir: Path, adapter_dir: Path, merged: Path) -> dict:
    pairs, scale = lora_pairs(adapter_dir)
    merged.mkdir(parents=True, exist_ok=True)
    used = set()
    shards = sorted(base_dir.glob("*.safetensors"))
    if not shards:
        raise SystemExit(f"no safetensors files in {base_dir}")
    for shard in shards:
        tensors = load_file(str(shard))
        for key in list(tensors):
            if key in pairs:
                a, b = pairs[key]
                weight = tensors[key]
                delta = (b.float() @ a.float()) * scale
                if delta.shape != weight.shape:
                    raise SystemExit(f"{key}: delta {tuple(delta.shape)} != {tuple(weight.shape)}")
                tensors[key] = (weight.float() + delta).to(weight.dtype).contiguous()
                used.add(key)
        save_file(tensors, str(merged / shard.name), metadata={"format": "pt"})
        print(f"merged {shard.name}", flush=True)
        del tensors
    missing = sorted(set(pairs) - used)
    if missing:
        raise SystemExit(f"adapter weights with no base weight: {missing[:5]}")
    for name in COPY:
        if (base_dir / name).exists():
            shutil.copy(base_dir / name, merged / name)
    return {"merged_weights": len(used), "scale": scale, "shards": len(shards)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-dir", type=Path, required=True)
    parser.add_argument("--adapter-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--llama-cpp", type=Path)
    parser.add_argument("--quant", default="Q4_K_M")
    args = parser.parse_args()
    merged = args.out_dir / "merged"
    info = merge(args.base_dir, args.adapter_dir, merged)
    print(json.dumps(info), flush=True)
    if args.llama_cpp:
        f16 = args.out_dir / "model-f16.gguf"
        subprocess.run(
            [
                sys.executable,
                str(args.llama_cpp / "convert_hf_to_gguf.py"),
                str(merged),
                "--outtype",
                "f16",
                "--outfile",
                str(f16),
            ],
            check=True,
        )
        shutil.rmtree(merged)
        quantized = args.out_dir / f"model-{args.quant}.gguf"
        subprocess.run(
            [
                str(args.llama_cpp / "build" / "bin" / "llama-quantize"),
                str(f16),
                str(quantized),
                args.quant,
            ],
            check=True,
        )
        f16.unlink()
        info["gguf"] = quantized.name
    (args.out_dir / "merge-report.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
