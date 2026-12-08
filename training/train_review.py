"""LoRA fine-tuning of the project-review agents (bug finder and finding checker).

    python training/train_review.py --model-dir MODEL --records RECORDS --out DIR
        [--epochs 2] [--lr 1e-4] [--rank 16] [--alpha 32] [--max-length 2048]
        [--batch 4] [--grad-accum 4] [--load-in-4bit] [--eval-records 300]

Records come from training/review_data/build.py: chat messages made by the review's own
prompt functions plus the answer. The training text is the model's chat template with the
assistant turn opened (exactly what inference sends) followed by the answer and the
template's end-of-turn token; only the answer tokens are trained. Before training, the
script checks for one record that this equals the template's own rendering of the whole
conversation. Records longer than --max-length are left out and counted. Only split
"train" is trained on; "validation" gives the evaluation loss and, after training, a
greedy-generation check: for bug-finder records, whether the answer names the planted line
(bugs) or reports nothing (clean code), and for checker records whether the verdict is
right. Records given with --external (an outside test such as HumanEvalFix, never
trained on) are all checked the same way, before training (with --base-eval) and after;
a bug counts as found when a reported line is one of the record's accept_lines. Results go
to DIR/train-report.json and the adapter to DIR/adapter.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainingArguments,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from refactor_ai.project import agents  # noqa: E402

END = "<|im_end|>"


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def encode(tokenizer, record: dict) -> tuple[list[int], list[int]]:
    prefix = tokenizer.apply_chat_template(
        record["messages"], tokenize=False, add_generation_prompt=True
    )
    prefix_ids = tokenizer(prefix, add_special_tokens=False)["input_ids"]
    target_ids = tokenizer(record["completion"] + END, add_special_tokens=False)["input_ids"]
    return prefix_ids + target_ids, [-100] * len(prefix_ids) + target_ids


def check_template(tokenizer, record: dict) -> None:
    """The training text must equal the template's rendering of the full conversation."""
    full = tokenizer.apply_chat_template(
        record["messages"] + [{"role": "assistant", "content": record["completion"]}],
        tokenize=False,
    )
    prefix = tokenizer.apply_chat_template(
        record["messages"], tokenize=False, add_generation_prompt=True
    )
    ours = prefix + record["completion"] + END
    if not full.startswith(ours):
        raise SystemExit("the training text differs from the chat template's rendering")


class Collator:
    def __init__(self, pad_id: int) -> None:
        self.pad_id = pad_id

    def __call__(self, batch: list[dict]) -> dict:
        width = max(len(item["input_ids"]) for item in batch)
        ids, labels, mask = [], [], []
        for item in batch:
            pad = width - len(item["input_ids"])
            ids.append(item["input_ids"] + [self.pad_id] * pad)
            labels.append(item["labels"] + [-100] * pad)
            mask.append([1] * len(item["input_ids"]) + [0] * pad)
        return {
            "input_ids": torch.tensor(ids),
            "labels": torch.tensor(labels),
            "attention_mask": torch.tensor(mask),
        }


def score(record: dict, text: str) -> dict:
    """Did the generated answer get this record right?"""
    expected = json.loads(record["completion"])
    prefix = "external-" if record["split"] == "external" else ""
    if record["role"] == "bug_finder":
        parsed = agents.parse_findings(text)
        lines = {item["line"] for item in parsed.items}
        if expected["findings"]:
            accept = set(record.get("accept_lines") or [expected["findings"][0]["line"]])
            return {
                "kind": f"{prefix}bug",
                "ok": bool(lines & accept),
                "parsed": parsed.error is None,
            }
        return {
            "kind": f"{prefix}clean",
            "ok": not parsed.items and parsed.error is None,
            "parsed": parsed.error is None,
        }
    parsed = agents.parse_verdict(text, ("real", "not_a_problem", "unsure"))
    verdict = None if parsed.error else parsed.extra["verdict"]
    return {
        "kind": f"check-{expected['verdict']}",
        "ok": verdict == expected["verdict"],
        "parsed": parsed.error is None,
    }


@torch.no_grad()
def generate_eval(model, tokenizer, records: list[dict], batch: int = 8) -> dict:
    model.eval()
    tokenizer.padding_side = "left"
    results = []
    for start in range(0, len(records), batch):
        chunk = records[start : start + batch]
        prompts = [
            tokenizer.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=True)
            for r in chunk
        ]
        inputs = tokenizer(prompts, return_tensors="pt", padding=True, add_special_tokens=False)
        inputs = {k: v.to(model.device) for k, v in inputs.items()}
        out = model.generate(
            **inputs, max_new_tokens=320, do_sample=False, pad_token_id=tokenizer.pad_token_id
        )
        for record, ids in zip(chunk, out[:, inputs["input_ids"].shape[1] :], strict=True):
            text = tokenizer.decode(ids, skip_special_tokens=True)
            results.append({"id": record["id"], **score(record, text), "output": text[:600]})
    summary = {}
    for kind in sorted({r["kind"] for r in results}):
        rows = [r for r in results if r["kind"] == kind]
        summary[kind] = {
            "n": len(rows),
            "correct": sum(r["ok"] for r in rows),
            "rate": round(sum(r["ok"] for r in rows) / len(rows), 4),
            "parsed": sum(r["parsed"] for r in rows),
        }
    return {"summary": summary, "results": results}


def memory_probe(model, items: list[dict], dtype) -> dict:
    """One forward and backward pass on the longest training record: the peak memory."""
    longest = max(items, key=lambda item: len(item["input_ids"]))
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model.train()
    batch = {
        "input_ids": torch.tensor([longest["input_ids"]], device=model.device),
        "labels": torch.tensor([longest["labels"]], device=model.device),
    }
    with torch.autocast(device_type="cuda", dtype=dtype):
        loss = model(**batch).loss
    loss.backward()
    model.zero_grad(set_to_none=True)
    peak = torch.cuda.max_memory_allocated() / 2**30
    total = torch.cuda.get_device_properties(0).total_memory / 2**30
    torch.cuda.empty_cache()
    return {
        "tokens": len(longest["input_ids"]),
        "peak_gib": round(peak, 2),
        "total_gib": round(total, 2),
    }


def write_report(out: Path, report: dict) -> None:
    (out / "train-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def write_results(path: Path, results: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=float, default=2)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--alpha", type=int, default=32)
    parser.add_argument("--max-length", type=int, default=2048)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--grad-accum", type=int, default=4)
    parser.add_argument("--load-in-4bit", action="store_true")
    parser.add_argument("--eval-records", type=int, default=300)
    parser.add_argument(
        "--base-eval",
        action="store_true",
        help="also run the generation check on the untrained model first",
    )
    parser.add_argument("--external", type=Path, nargs="*", default=[])
    parser.add_argument("--max-steps", type=int, default=-1, help="stop early (smoke tests)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    report: dict = {"args": {k: str(v) for k, v in vars(args).items()}}

    tokenizer = AutoTokenizer.from_pretrained(args.model_dir)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    records = load(args.records)
    check_template(tokenizer, records[0])
    train, validation, too_long = [], [], 0
    for record in records:
        ids, labels = encode(tokenizer, record)
        if len(ids) > args.max_length:
            too_long += 1
            continue
        item = {"input_ids": ids, "labels": labels}
        (train if record["split"] == "train" else validation).append((record, item))
    report["records"] = {
        "train": len(train),
        "validation": len(validation),
        "left_out_too_long": too_long,
    }
    external = [r for path in args.external for r in load(path)]
    if any(r["split"] != "external" for r in external):
        raise SystemExit("--external records must have split 'external'")
    report["records"]["external"] = len(external)
    print(json.dumps(report["records"]), flush=True)

    cuda = torch.cuda.is_available()  # without CUDA only for a CPU smoke test
    # bfloat16 only where the GPU has it natively (compute capability 8+); torch reports
    # it as supported on a T4 too, where it is only emulated.
    bf16 = cuda and torch.cuda.get_device_capability(0)[0] >= 8
    fp16 = cuda and not bf16
    dtype = torch.float16 if fp16 else torch.bfloat16 if bf16 else torch.float32
    quantization = None
    if args.load_in_4bit:
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype,
        )
    model = AutoModelForCausalLM.from_pretrained(
        args.model_dir,
        dtype=dtype,
        quantization_config=quantization,
        device_map={"": 0 if cuda else "cpu"},
        attn_implementation="sdpa",
    )
    rng = random.Random(args.seed)
    eval_sample = [r for r, _ in validation]
    rng.shuffle(eval_sample)
    eval_sample = eval_sample[: args.eval_records]
    if args.base_eval:
        started = time.time()
        base = generate_eval(model, tokenizer, eval_sample + external)
        report["base_generation"] = base["summary"]
        write_results(args.out / "base-generation-eval.jsonl", base["results"])
        report["base_generation_seconds"] = round(time.time() - started, 1)
        print("base:", json.dumps(report["base_generation"]), flush=True)
        write_report(args.out, report)  # kept even if training fails later
    if args.load_in_4bit:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            r=args.rank,
            lora_alpha=args.alpha,
            lora_dropout=0.05,
            target_modules="all-linear",
            task_type="CAUSAL_LM",
        ),
    )
    for parameter in model.parameters():  # fp16 AMP needs fp32 trainable weights
        if parameter.requires_grad:
            parameter.data = parameter.data.float()
    model.print_trainable_parameters()
    # Checkpointing on the wrapped model as well: without it a 3B model holds every
    # layer's activations and ran out of a T4's memory at its first step.
    model.config.use_cache = False
    model.base_model.model.gradient_checkpointing_enable(
        gradient_checkpointing_kwargs={"use_reentrant": False}
    )
    report["precision"] = "fp16" if fp16 else "bf16" if bf16 else "fp32"
    report["load_in_4bit"] = args.load_in_4bit
    report["gradient_checkpointing"] = bool(
        getattr(model.base_model.model, "is_gradient_checkpointing", False)
    )
    if cuda:
        report["memory_probe"] = memory_probe(model, [item for _, item in train], dtype)
        print("memory probe:", json.dumps(report["memory_probe"]), flush=True)
        write_report(args.out, report)
    tokenizer.padding_side = "right"
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(args.out / "checkpoints"),
            num_train_epochs=args.epochs,
            learning_rate=args.lr,
            per_device_train_batch_size=args.batch,
            per_device_eval_batch_size=args.batch,
            gradient_accumulation_steps=args.grad_accum,
            warmup_steps=0.03,  # a float below 1 is a share of the steps
            lr_scheduler_type="cosine",
            logging_steps=10,
            eval_strategy="epoch",
            save_strategy="no",
            fp16=fp16,
            bf16=bf16,
            max_steps=args.max_steps,
            report_to="none",
            seed=args.seed,
            remove_unused_columns=False,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
        ),
        train_dataset=[item for _, item in train],
        eval_dataset=[item for _, item in validation],
        data_collator=Collator(tokenizer.pad_token_id),
    )
    started = time.time()
    result = trainer.train()
    report["train_seconds"] = round(time.time() - started, 1)
    report["train_loss"] = result.training_loss
    report["log_history"] = trainer.state.log_history
    model.save_pretrained(args.out / "adapter")
    tokenizer.save_pretrained(args.out / "adapter")
    model.config.use_cache = True
    started = time.time()
    evaluation = generate_eval(model, tokenizer, eval_sample + external)
    report["generation"] = evaluation["summary"]
    report["generation_seconds"] = round(time.time() - started, 1)
    print("trained:", json.dumps(report["generation"]), flush=True)
    write_results(args.out / "generation-eval.jsonl", evaluation["results"])
    write_report(args.out, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
