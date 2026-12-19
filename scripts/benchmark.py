"""Run EXPLAIN QUERY PLAN and latency benchmarks over the 105,000+ record database."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from news_api.config import PROJECT_ROOT, Settings
from news_api.db import connect_db
from news_api.models import SortBy, SortDir
from news_api.repository import NewsRepository


def run_benchmark() -> None:
    cfg = Settings()
    repo = NewsRepository(cfg)
    conn = connect_db(cfg, readonly=True)
    try:
        total_articles = int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
        published_articles = int(
            conn.execute("SELECT COUNT(*) FROM articles WHERE status = 'published'").fetchone()[0]
        )

        # Grab a realistic cursor from page 1 for the cursor-pagination benchmark.
        page1 = repo.search_articles(conn, category="business", district="surat", limit=20)
        surat_cursor = page1["pagination"]["next_cursor"]

        scenarios = [
            ("Latest published feed (page 1, 20 rows)", dict(limit=20)),
            (
                "Category + district filter (business + surat)",
                dict(category="business", district="surat", limit=20),
            ),
            (
                "Cursor page 2 (business + surat keyset seek)",
                dict(category="business", district="surat", cursor=surat_cursor, limit=20),
            ),
            (
                "Most-viewed articles (views_count DESC)",
                dict(sort_by=SortBy.views_count, sort_dir=SortDir.desc, limit=20),
            ),
            (
                "Breaking news feed",
                dict(is_breaking=True, limit=20),
            ),
            (
                "FTS5 Gujarati full-text search ('અમદાવાદ ક્રિકેટ')",
                dict(q="અમદાવાદ ક્રિકેટ", limit=20),
            ),
            (
                "FTS5 Gujarati + relevance BM25 ('સુરત હીરા')",
                dict(q="સુરત હીરા", sort_by=SortBy.relevance, sort_dir=SortDir.desc, limit=20),
            ),
            (
                "Tag filter ('monsoon')",
                dict(tag="monsoon", limit=20),
            ),
        ]

        results = []
        print(f"Benchmarking {total_articles:,} total articles ({published_articles:,} published)...")
        for name, kwargs in scenarios:
            sql, params, _, _ = repo.build_search_sql(**kwargs)
            plan_rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", tuple(params)).fetchall()
            plan = [r["detail"] for r in plan_rows]

            # Warmup once, then measure 15 runs.
            conn.execute(sql, tuple(params)).fetchall()
            timings: list[float] = []
            row_count = 0
            for _ in range(15):
                t0 = time.perf_counter()
                fetched = conn.execute(sql, tuple(params)).fetchall()
                timings.append((time.perf_counter() - t0) * 1000.0)
                row_count = len(fetched)

            avg_ms = round(statistics.mean(timings), 3)
            p95_ms = round(sorted(timings)[int(len(timings) * 0.95) - 1], 3)
            max_ms = round(max(timings), 3)
            status = "PASS (<100 ms)" if p95_ms < 100.0 else "SLOW (>=100 ms)"
            print(f"  [{status}] {name}: avg={avg_ms} ms, p95={p95_ms} ms, rows={row_count}")
            for line in plan:
                print(f"      PLAN: {line}")

            results.append(
                {
                    "name": name,
                    "avg_ms": avg_ms,
                    "p95_ms": p95_ms,
                    "max_ms": max_ms,
                    "rows_fetched": row_count,
                    "under_100ms": p95_ms < 100.0,
                    "explain_query_plan": plan,
                }
            )

        out_dir = PROJECT_ROOT / "docs"
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "benchmark-results.json"
        json_path.write_text(
            json.dumps(
                {
                    "total_articles": total_articles,
                    "published_articles": published_articles,
                    "db_size_mb": round(Path(cfg.db_path).stat().st_size / (1024 * 1024), 2),
                    "queries": results,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        lines = [
            "# EXPLAIN QUERY PLAN & Latency Benchmark",
            "",
            f"- **Total Records:** `{total_articles:,}` articles (`{published_articles:,}` published)",
            f"- **Database Size:** `{round(Path(cfg.db_path).stat().st_size / (1024 * 1024), 2)} MB` (SQLite WAL + FTS5 + composite B-tree indexes)",
            "- **Target SLA:** `< 100 ms` (p95 over 15 runs after 1 warmup)",
            "",
            "| Query Scenario | Avg (ms) | p95 (ms) | Max (ms) | SLA |",
            "| :--- | ---: | ---: | ---: | :--- |",
        ]
        for r in results:
            badge = "PASS" if r["under_100ms"] else "FAIL"
            lines.append(f"| {r['name']} | {r['avg_ms']:.3f} | {r['p95_ms']:.3f} | {r['max_ms']:.3f} | {badge} |")

        lines.extend(["", "## Raw `EXPLAIN QUERY PLAN` Output", ""])
        for r in results:
            lines.append(f"### {r['name']}")
            lines.append("```text")
            for p in r["explain_query_plan"]:
                lines.append(p)
            lines.append("```")
            lines.append("")

        md_path = out_dir / "explain-benchmark.md"
        md_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"Saved {md_path} and {json_path}")

        assert all(r["under_100ms"] for r in results), "One or more queries exceeded 100 ms!"
    finally:
        conn.close()


if __name__ == "__main__":
    run_benchmark()
