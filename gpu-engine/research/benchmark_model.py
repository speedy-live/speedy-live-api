"""Synthetic local benchmark for the research generator; no customer media is used."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import torch

from conditional_generator import ConditionalImageGenerator


def benchmark(model, *, device: torch.device, size: int = 256, batch_size: int = 1,
              warmup: int = 5, iterations: int = 30) -> dict:
    if size < 64 or size > 1024 or size % 16:
        raise ValueError("size must be between 64 and 1024 and divisible by 16")
    if batch_size < 1 or warmup < 0 or iterations < 1:
        raise ValueError("batch_size and iterations must be positive; warmup cannot be negative")
    model = model.to(device).eval()
    source = torch.randn(batch_size, 3, size, size, device=device)
    identity = torch.randn(batch_size, 3, size, size, device=device)

    def run_once():
        with torch.inference_mode():
            return model(source, identity)

    for _ in range(warmup):
        run_once()
    if device.type == "cuda":
        torch.cuda.synchronize(device)
        torch.cuda.reset_peak_memory_stats(device)
    samples = []
    for _ in range(iterations):
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        started = time.perf_counter()
        output = run_once()
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        samples.append((time.perf_counter() - started) * 1000)
        if output.shape != source.shape:
            raise RuntimeError("Generator output shape differs from input frame shape")

    ordered = sorted(samples)
    p95_index = min(len(ordered) - 1, max(0, int(0.95 * len(ordered)) - 1))
    mean_ms = statistics.fmean(samples)
    result = {
        "benchmark": "synthetic_research_generator",
        "device": str(device),
        "torch_version": torch.__version__,
        "input_size": [size, size],
        "batch_size": batch_size,
        "warmup_iterations": warmup,
        "measured_iterations": iterations,
        "latency_ms": {
            "mean": mean_ms,
            "median": statistics.median(samples),
            "p95": ordered[p95_index],
            "minimum": min(samples),
            "maximum": max(samples),
        },
        "throughput_frames_per_second": (batch_size * 1000.0 / mean_ms) if mean_ms else None,
        "peak_cuda_memory_bytes": (
            torch.cuda.max_memory_allocated(device) if device.type == "cuda" else None
        ),
        "qualification": "not_qualified_synthetic_inputs_only",
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA was requested but is not available.")
    device = torch.device(
        "cuda" if args.device == "cuda" or (args.device == "auto" and torch.cuda.is_available())
        else "cpu"
    )
    model = ConditionalImageGenerator()
    checkpoint_kind = "random_initialization_diagnostic_only"
    if args.checkpoint:
        try:
            payload = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
            if payload.get("architecture") != "SPEEDY LIVE ConditionalImageGenerator":
                parser.error("Checkpoint architecture is not supported.")
            model.load_state_dict(payload["model_state_dict"], strict=True)
            checkpoint_kind = "research_checkpoint_not_qualified"
        except (OSError, RuntimeError, KeyError, TypeError, ValueError) as exc:
            parser.error(f"Could not load research checkpoint: {exc}")

    result = benchmark(model, device=device, size=args.size, batch_size=args.batch_size,
                       warmup=args.warmup, iterations=args.iterations)
    result["checkpoint_status"] = checkpoint_kind
    encoded = json.dumps(result, indent=2)
    print(encoded)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(encoded + "\\n", encoding="utf-8")
        temporary.replace(args.output)


if __name__ == "__main__":
    main()
