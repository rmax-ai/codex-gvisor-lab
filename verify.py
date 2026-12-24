import sys
import json
from statistics import median

rows = [json.loads(line) for line in open(sys.argv[1] if len(sys.argv) > 1 else "results.jsonl")]
assert len(rows) == 9
for mode in ("tools", "shared", "hybrid"):
    group = [r for r in rows if r["mode"] == mode]
    assert len(group) == 3
    shared = int(mode == "shared")
    for row in group:
        build, inspect = row["calls"]
        assert [build["tool"], inspect["tool"]] == ["build_fixture", "inspect_fixture"]
        assert build["write"] == build["marker"] == 1
        assert build["config"] == inspect["config"] == shared
        assert inspect["write"] == inspect["marker"] == shared
        assert [build["nofile"], inspect["nofile"]] == ([1024, 1024] if shared else [128, 32])
    print(mode, "median ms (ready, tool, end)",
          median(r["ready_ms"] for r in group),
          round(median(c["ms"] for r in group for c in r["calls"]), 2),
          median(r["turn_end_ms"] for r in group))
