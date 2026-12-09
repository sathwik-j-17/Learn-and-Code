"""Manual live check: run every enabled live collector once and print what parsed.

    uv run python scripts/smoke_collectors.py            # all sources
    ENABLED_SOURCES=arxiv,hacker_news uv run python scripts/smoke_collectors.py

Hits the real APIs (polite: one run, arXiv paced at 1 request / 3 s). Not part of
the test suite; tests use saved fixtures under tests/fixtures/.
"""

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.collectors import build_live_collectors  # noqa: E402
from app.core.settings import Settings  # noqa: E402


async def main() -> int:
    settings = Settings()
    failures = 0
    for collector in build_live_collectors(settings):
        started = time.perf_counter()
        try:
            items = await collector.collect()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {collector.name:<22} {type(exc).__name__}: {exc}")
            continue
        ms = int((time.perf_counter() - started) * 1000)
        print(f"ok   {collector.name:<22} {len(items):>3} items  {ms:>5} ms")
        for item in items[:2]:
            metrics = ", ".join(f"{k}={v:g}" for k, v in item.metrics.items() if v)
            print(f"       - {item.title[:80]}  [{metrics}]")
            print(f"         {item.url}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
