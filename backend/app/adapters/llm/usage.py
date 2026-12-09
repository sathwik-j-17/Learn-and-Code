"""Per-call LLM cost/usage logging and in-process totals (Phase E: basic cost metrics)."""

import logging
import threading
from dataclasses import dataclass, field

from app.domain.entities import LlmUsage

logger = logging.getLogger("app.llm.usage")


def estimate_cost(
    input_tokens: int, output_tokens: int, price_in_per_m: float, price_out_per_m: float
) -> float:
    return round(
        input_tokens * price_in_per_m / 1_000_000 + output_tokens * price_out_per_m / 1_000_000,
        8,
    )


@dataclass
class _Bucket:
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class UsageTracker:
    """Aggregates LLM usage since process start, keyed by provider/model/operation.

    Every call is also logged as one structured line, e.g.
    ``llm_call provider=hf_router model=google/gemma-3-4b-it op=summary ok=true
    in=812 out=344 cost_usd=0.00007500 latency_ms=1450``.
    """

    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, usage: LlmUsage, ok: bool = True, error: str = "") -> None:
        key = f"{usage.provider}|{usage.model}|{usage.operation}"
        with self._lock:
            bucket = self._buckets.setdefault(key, _Bucket())
            bucket.calls += 1
            if not ok:
                bucket.failures += 1
            bucket.input_tokens += usage.input_tokens
            bucket.output_tokens += usage.output_tokens
            bucket.cost_usd += usage.cost_usd
        logger.info(
            "llm_call provider=%s model=%s op=%s ok=%s in=%d out=%d cost_usd=%.8f "
            "latency_ms=%d%s",
            usage.provider,
            usage.model,
            usage.operation or "-",
            str(ok).lower(),
            usage.input_tokens,
            usage.output_tokens,
            usage.cost_usd,
            usage.latency_ms,
            f" error={error!r}" if error else "",
        )

    def snapshot(self) -> dict:
        with self._lock:
            rows = []
            for key, b in sorted(self._buckets.items()):
                provider, model, operation = key.split("|", 2)
                rows.append(
                    {
                        "provider": provider,
                        "model": model,
                        "operation": operation,
                        "calls": b.calls,
                        "failures": b.failures,
                        "input_tokens": b.input_tokens,
                        "output_tokens": b.output_tokens,
                        "cost_usd": round(b.cost_usd, 6),
                    }
                )
            return {
                "total_calls": sum(r["calls"] for r in rows),
                "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 6),
                "by_model": rows,
            }
