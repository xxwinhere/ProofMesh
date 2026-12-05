"""Paired retrieval-only latency check for issue #69.

Replays the retrieval calls recorded by the GRH pilot against the same
published signature index, alternating the arm order on every round, and
reports per-call latency, payload bytes and row counts.  This isolates the
retrieval cost of ``get_allowed_import_signatures`` (paged) versus
``search_task_imports`` (search).  It does not run model sessions.

Usage: python3 experiments/issue69-grh-pilot/retrieval_latency.py [rounds]
"""

import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from proofmesh.signatures import SignatureIndex  # noqa: E402

ROUNDS = 40
WARMUP = 5
PAGE_TOOL = "get_allowed_import_signatures"
SEARCH_TOOL = "search_task_imports"


def load_calls(name):
    calls, durations = [], []
    for line in (HERE / name).read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        params = record.get("request", {}).get("params", {})
        if params.get("name") in (PAGE_TOOL, SEARCH_TOOL):
            calls.append(params.get("arguments", {}))
            durations.append(record.get("duration_s"))
    return calls, durations


def p95(values):
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(0.95 * (len(ordered) - 1))))
    return ordered[index]


def timed(call):
    started = time.perf_counter_ns()
    error = None
    try:
        result = call()
    except (PermissionError, ValueError) as exc:
        result, error = None, type(exc).__name__
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    payload = b"" if result is None else json.dumps(result, ensure_ascii=False).encode("utf-8")
    rows = 0 if result is None else len(result["signatures"])
    return dict(elapsed_ms=elapsed_ms, bytes=len(payload), rows=rows, error=error)


def main():
    node = json.loads((HERE / "public-node.json").read_text(encoding="utf-8"))
    allowed = list(node["imports"]) + ["Mathlib"]
    target = node["module"]
    index = SignatureIndex(HERE / "index.json")
    page_calls, page_recorded = load_calls("page.jsonl")
    search_calls, search_recorded = load_calls("search.jsonl")
    print(f"index revision {index.revision}: "
          f"{sum(len(rows) for rows in index.modules.values())} declarations in {len(index.modules)} modules")
    print(f"recorded retrieval calls: page={len(page_calls)} search={len(search_calls)}")

    records = []

    def run_page(round_number):
        for args in page_calls:
            outcome = timed(lambda: index.page(allowed, target, args.get("module_name"), args.get("offset", 0)))
            records.append(dict(arm="page", round=round_number, args=args, **outcome))

    def run_search(round_number):
        for args in search_calls:
            outcome = timed(lambda: index.search(allowed, target, args["query"], args.get("limit", 5)))
            records.append(dict(arm="search", round=round_number, args=args, **outcome))

    for round_number in range(WARMUP + ROUNDS):
        order = (run_page, run_search) if round_number % 2 == 0 else (run_search, run_page)
        for arm in order:
            arm(round_number)

    measured = [record for record in records if record["round"] >= WARMUP]
    summary = {}
    for arm in ("page", "search"):
        rows = [record for record in measured if record["arm"] == arm]
        latencies = [record["elapsed_ms"] for record in rows]
        summary[arm] = dict(
            calls=len(rows),
            errors=sum(1 for record in rows if record["error"]),
            rows=sum(record["rows"] for record in rows),
            bytes=sum(record["bytes"] for record in rows),
            median_ms=round(statistics.median(latencies), 4),
            p95_ms=round(p95(latencies), 4),
            total_ms=round(sum(latencies), 2),
        )

    # How many sequential page calls reach the first declaration a search returns?
    def pages_to(name):
        offset, calls = 0, 0
        while True:
            page = index.page(allowed, target, None, offset)
            calls += 1
            if any(row["name"] == name for row in page["signatures"]):
                return calls
            if page["next_offset"] is None:
                return None
            offset = page["next_offset"]

    paging_cost = []
    for args in search_calls:
        first = index.search(allowed, target, args["query"], 1)["signatures"]
        if first:
            paging_cost.append(dict(query=args["query"], pages=pages_to(first[0]["name"])))

    out = HERE / "retrieval_latency.jsonl"
    out.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")

    lines = [
        "# Retrieval-only replay for issue #69",
        "",
        f"- Rounds measured: {ROUNDS} (first {WARMUP} discarded), arm order alternated every round.",
        f"- Index: `experiments/issue69-grh-pilot/index.json` revision `{index.revision}`; "
        f"{sum(len(rows) for rows in index.modules.values())} declarations.",
        "- Latency is the in-process call on the loaded index; it excludes MCP/HTTP transport and model time.",
        "",
        "| Measure | Page | Search |",
        "| --- | ---: | ---: |",
        f"| Calls replayed | {summary['page']['calls']} | {summary['search']['calls']} |",
        f"| Calls raising an error | {summary['page']['errors']} | {summary['search']['errors']} |",
        f"| Rows returned | {summary['page']['rows']} | {summary['search']['rows']} |",
        f"| Payload bytes | {summary['page']['bytes']} | {summary['search']['bytes']} |",
        f"| Median call, ms | {summary['page']['median_ms']} | {summary['search']['median_ms']} |",
        f"| p95 call, ms | {summary['page']['p95_ms']} | {summary['search']['p95_ms']} |",
        f"| Total call time, ms | {summary['page']['total_ms']} | {summary['search']['total_ms']} |",
        f"| Recorded dispatcher call, median ms | {round(statistics.median(page_recorded), 4)} | "
        f"{round(statistics.median(search_recorded), 4)} |",
        f"| Recorded payload per trajectory, bytes | "
        f"{summary['page']['bytes'] // ROUNDS} | {summary['search']['bytes'] // ROUNDS} |",
        "",
        "Sequential page calls needed to reach the first declaration returned by each search:",
        "",
        "| Query | Page calls |",
        "| --- | ---: |",
    ]
    lines += [f"| `{item['query']}` | {item['pages']} |" for item in paging_cost]
    report = "\n".join(lines) + "\n"
    (HERE / "retrieval_latency.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
