"""Kaggle kernel: train the review agents' LoRA and build a GGUF (made by training/kaggle/lane.py).

lane.py replaces the JOB line with the job and pushes this file as a private script kernel.
On Kaggle it:

1. records the hardware and finds the private bundle, verifying every file against
   bundle-manifest.json and the bundle hash the job expects;
2. installs the pinned transformers/peft/accelerate/safetensors/tokenizers/huggingface-hub
   from training/requirements-cuda.txt (Kaggle's torch is kept), plus bitsandbytes for a
   4-bit run, and removes torchao (peft fails with Kaggle's old torchao);
3. downloads the base model at its pinned revision and records the SHA-256 of its weights;
4. runs training/train_review.py on the job's records file in datasets/review_train/v1/
   (it must have the SHA-256 the job names);
5. builds llama.cpp at the commit that llama-cpp-python 0.3.4 bundles (the version the
   review runs with), merges the adapter into the base weights with
   training/merge_to_gguf.py and writes a Q4_K_M GGUF; the converter runs in its own
   virtual environment with transformers 4.46.3, which that llama.cpp commit expects;
6. writes logs, status.json and outputs-manifest.json (SHA-256 of every output file).
"""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback
import zipfile
from datetime import UTC, datetime
from pathlib import Path

JOB = {}  # replaced by lane.py

BASES = {
    "3b": ("Qwen/Qwen2.5-Coder-3B-Instruct", "488639f1ff808d1d3d0ba301aef8c11461451ec5"),
    "7b": ("Qwen/Qwen2.5-Coder-7B-Instruct", "c03e6d358207e414f1eca0bb1891e29f1db0e242"),
    "14b": ("Qwen/Qwen2.5-Coder-14B-Instruct", "aedcc2d42b622764e023cf882b6652e646b95671"),
}
LLAMA_CPP_COMMIT = "ce8784bdb153ff7794dde5a50b0ebfa51baa6171"  # vendored by llama-cpp-python 0.3.4
PINNED = ("transformers", "peft", "accelerate", "safetensors", "tokenizers", "huggingface-hub")
CORE_PINS = ("pydantic==2.14.1",)
WORK = Path("/kaggle/working")
TMP = Path("/tmp/grad")
REPO = TMP / "repo"
LOGS = WORK / "logs"
STATUS = {"job": JOB, "started_at": datetime.now(UTC).isoformat(timespec="seconds"), "steps": []}


def log(message: str) -> None:
    line = f"[{datetime.now(UTC):%H:%M:%S}] {message}"
    print(line, flush=True)
    with open(LOGS / "kernel.log", "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], name: str, cwd: Path | None = None) -> None:
    log(f"$ {' '.join(command)}")
    started = time.time()
    with open(LOGS / f"{name}.log", "w", encoding="utf-8") as handle:
        process = subprocess.run(
            command, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT, text=True
        )
    log(f"{name}: exit {process.returncode} after {time.time() - started:.1f} s")
    if process.returncode != 0:
        tail = (LOGS / f"{name}.log").read_text(encoding="utf-8", errors="replace")[-3000:]
        raise RuntimeError(f"{name} failed:\n{tail}")


class Step:
    def __init__(self, name: str) -> None:
        self.name = name

    def __enter__(self):
        self.started = time.time()
        log(f"== {self.name}")
        return self

    def __exit__(self, kind, value, tb):
        entry = {
            "step": self.name,
            "seconds": round(time.time() - self.started, 1),
            "ok": kind is None,
        }
        if kind is not None:
            entry["error"] = f"{kind.__name__}: {value}"[:3000]
            log("".join(traceback.format_exception(kind, value, tb))[-3000:])
        STATUS["steps"].append(entry)
        return False


def hardware() -> dict:
    smi = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        capture_output=True,
        text=True,
    )
    disk = shutil.disk_usage("/tmp")
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "nvidia_smi": smi.stdout.strip(),
        "tmp_free_gb": round(disk.free / 2**30, 1),
    }


def locate_bundle() -> None:
    zips = sorted(Path("/kaggle/input").rglob("bundle.zip"))
    manifests = sorted(Path("/kaggle/input").rglob("bundle-manifest.json"))
    if REPO.exists():
        shutil.rmtree(REPO)
    if manifests:
        shutil.copytree(manifests[0].parent, REPO)
    elif zips:
        REPO.mkdir(parents=True)
        with zipfile.ZipFile(zips[0]) as archive:
            archive.extractall(REPO)
    else:
        raise FileNotFoundError("no bundle under /kaggle/input")
    manifest = json.loads((REPO / "bundle-manifest.json").read_text(encoding="utf-8"))
    bad = [p for p, sha in manifest["files"].items() if sha256_file(REPO / p) != sha]
    if bad:
        raise ValueError(f"bundle files do not match the manifest: {bad[:10]}")
    if manifest["bundle_sha256"] != JOB["bundle_sha256"]:
        raise ValueError("the bundle is not the one the job expects; the dataset is stale")
    records = REPO / "datasets" / "review_train" / "v1" / JOB["records"]
    if sha256_file(records) != JOB["records_sha256"]:
        raise ValueError(f"{JOB['records']} is not the file the job names")
    STATUS["bundle"] = {k: manifest[k] for k in ("bundle_sha256", "git_head", "git_dirty")}


def install() -> None:
    lock = (REPO / "training" / "requirements-cuda.txt").read_text(encoding="utf-8")
    pins = [
        line.strip()
        for line in lock.splitlines()
        if line.strip() and not line.startswith("#") and line.split("==")[0] in PINNED
    ]
    if len(pins) != len(PINNED):
        raise ValueError(f"missing pins in the lock: {pins}")
    import torch

    constraints = TMP / "constraints.txt"
    constraints.write_text(f"torch=={torch.__version__}\n", encoding="utf-8")
    extra = ["bitsandbytes>=0.45,<1"]  # also for the 4-bit fallback of a run that runs out
    run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "-c",
            str(constraints),
            *pins,
            *CORE_PINS,
            *extra,
        ],
        "pip-install",
    )
    run(
        [sys.executable, "-m", "pip", "uninstall", "--yes", "--quiet", "torchao"],
        "pip-uninstall-torchao",
    )
    names = [*PINNED, "torch", "bitsandbytes"]
    check = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import json, importlib.metadata as m; print(json.dumps("
            "{n: m.version(n) for n in " + repr(names) + "}))",
        ],
        capture_output=True,
        text=True,
    )
    STATUS["packages"] = json.loads(check.stdout)


def download_base() -> Path:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    from huggingface_hub import snapshot_download

    repo, revision = BASES[JOB["size"]]
    folder = Path(
        snapshot_download(
            repo,
            revision=revision,
            local_dir=str(TMP / "base"),
            allow_patterns=["*.json", "*.safetensors", "merges.txt", "vocab.json"],
        )
    )
    weights = {p.name: sha256_file(p) for p in sorted(folder.glob("*.safetensors"))}
    STATUS["base"] = {"repo": repo, "revision": revision, "weights": weights}
    return folder


def train(base: Path) -> Path:
    out = WORK / "run"
    command = [
        sys.executable,
        str(REPO / "training" / "train_review.py"),
        "--model-dir",
        str(base),
        "--records",
        str(REPO / "datasets" / "review_train" / "v1" / JOB["records"]),
        "--out",
        str(out),
        "--epochs",
        str(JOB["epochs"]),
        "--lr",
        str(JOB["lr"]),
        "--rank",
        str(JOB["rank"]),
        "--alpha",
        str(JOB["alpha"]),
        "--max-length",
        str(JOB["max_length"]),
        "--batch",
        str(JOB["batch"]),
        "--grad-accum",
        str(JOB["grad_accum"]),
        "--eval-records",
        str(JOB["eval_records"]),
        "--external",
        str(REPO / "datasets" / "review_train" / "v1" / "external" / "humanevalfix.jsonl"),
    ]
    if JOB["base_eval"]:
        command.append("--base-eval")
    four_bit = bool(JOB["load_in_4bit"])
    try:
        run([*command, *(["--load-in-4bit"] if four_bit else [])], "train", cwd=REPO)
    except RuntimeError as error:
        # Out of GPU memory in 16-bit: train the same LoRA on the 4-bit base (QLoRA),
        # which needs about a third of the memory. Recorded in status.json.
        if four_bit or "out of memory" not in str(error).lower():
            raise
        four_bit = True
        log("out of GPU memory in 16-bit; training again with the base model in 4 bits")
        shutil.rmtree(out, ignore_errors=True)
        run([*command, "--load-in-4bit"], "train-4bit", cwd=REPO)
    report = json.loads((out / "train-report.json").read_text(encoding="utf-8"))
    STATUS["train"] = {
        k: report.get(k)
        for k in (
            "records",
            "precision",
            "load_in_4bit",
            "gradient_checkpointing",
            "memory_probe",
            "train_seconds",
            "train_loss",
            "base_generation",
            "generation",
        )
    }
    # the checkpoints folder is empty (save_strategy "no"); the adapter is what matters
    shutil.rmtree(out / "checkpoints", ignore_errors=True)
    return out / "adapter"


def build_llama_cpp() -> Path:
    folder = TMP / "llama.cpp"
    run(["git", "init", str(folder)], "llama-git-init")
    run(
        [
            "git",
            "-C",
            str(folder),
            "fetch",
            "--depth",
            "1",
            "https://github.com/ggerganov/llama.cpp",
            LLAMA_CPP_COMMIT,
        ],
        "llama-git-fetch",
    )
    run(["git", "-C", str(folder), "checkout", "FETCH_HEAD"], "llama-git-checkout")
    run(
        [
            "cmake",
            "-S",
            str(folder),
            "-B",
            str(folder / "build"),
            "-DGGML_CUDA=OFF",
            "-DLLAMA_CURL=OFF",
            "-DCMAKE_BUILD_TYPE=Release",
        ],
        "llama-cmake",
    )
    run(
        [
            "cmake",
            "--build",
            str(folder / "build"),
            "--target",
            "llama-quantize",
            "-j",
            str(os.cpu_count() or 2),
        ],
        "llama-build",
    )
    venv = TMP / "convert-venv"
    run([sys.executable, "-m", "venv", "--system-site-packages", str(venv)], "convert-venv")
    python = venv / "bin" / "python"
    run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--quiet",
            "transformers==4.46.3",
            "tokenizers==0.20.3",
            "sentencepiece==0.2.0",
            str(folder / "gguf-py"),
        ],
        "convert-pip",
    )
    STATUS["llama_cpp"] = {"commit": LLAMA_CPP_COMMIT, "converter_python": str(python)}
    return folder


def merge(base: Path, adapter: Path, llama: Path) -> None:
    out = TMP / "gguf"
    python = TMP / "convert-venv" / "bin" / "python"
    run(
        [
            str(python),
            str(REPO / "training" / "merge_to_gguf.py"),
            "--base-dir",
            str(base),
            "--adapter-dir",
            str(adapter),
            "--out-dir",
            str(out),
            "--llama-cpp",
            str(llama),
            "--quant",
            "Q4_K_M",
        ],
        "merge-gguf",
    )
    target = WORK / "gguf"
    target.mkdir(exist_ok=True)
    for path in out.iterdir():
        shutil.move(str(path), target / path.name)
    gguf = target / "model-Q4_K_M.gguf"
    STATUS["gguf"] = {
        "file": f"gguf/{gguf.name}",
        "sha256": sha256_file(gguf),
        "bytes": gguf.stat().st_size,
    }


def write_manifest() -> None:
    files = {}
    for path in sorted(WORK.rglob("*")):
        if path.is_file() and path.name != "outputs-manifest.json":
            files[path.relative_to(WORK).as_posix()] = sha256_file(path)
    (WORK / "outputs-manifest.json").write_text(json.dumps(files, indent=2), encoding="utf-8")


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    # The 3B run ran out of the T4's 15 GB at its first step with 4 sequences per batch
    # (the 151k-word output layer is large); fewer, growable blocks avoid fragmentation.
    os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    ok = True
    try:
        if JOB.get("size") not in BASES:
            raise ValueError(f"unknown size {JOB.get('size')!r}")
        with Step("hardware"):
            STATUS["hardware"] = hardware()
        with Step("bundle"):
            locate_bundle()
        with Step("install"):
            install()
        with Step("download-base"):
            base = download_base()
        with Step("train"):
            adapter = train(base)
        if JOB.get("gguf", True):
            with Step("llama-cpp"):
                llama = build_llama_cpp()
            with Step("merge-gguf"):
                merge(base, adapter, llama)
    except Exception:
        ok = False
    STATUS["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    STATUS["ok"] = ok
    (WORK / "status.json").write_text(json.dumps(STATUS, indent=2), encoding="utf-8")
    write_manifest()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
