import json
from statistics import median


def load(name):
    with open(name + ".jsonl") as stream:
        return [json.loads(line) for line in stream]


samples = load("samples")
times = load("proxy-times")
assert len(samples) == 200 and len(times) == 36
print("mode dispatch four_calls proxy")
for mode in ("fresh", "single", "pool", "bash"):
    data = [s for s in samples if s["mode"] == mode]
    for i in range(10):
        trial = [s for s in data if s["trial"] == i]
        assert [s.get("call") for s in trial] == [0, 1, 2, 3, None]
        expected = ["--+", "-W-", "-W+", "-W-"]
        if mode == "pool":
            expected[2] = "TW+"
        if mode == "bash":
            expected[1:] = ["TW+"] * 3
        assert [s["seen"] for s in trial[:4]] == expected
    proxy = [s for s in times if s["mode"] == mode]
    if mode != "single":
        assert [s["trial"] for s in proxy] == list(range(12))
    print(mode, median(s["ms"] for s in data if "call" in s),
          median(s["total_ms"] for s in data if "total_ms" in s),
          median(s["ms"] for s in proxy) if proxy else "-")

assert load("leakage") == [[i, mode, "tmp,work,process,end" if mode == "same" else "work,end"]
                           for i in range(3) for mode in ("same", "different", "recycled", "fresh")]
cases = load("gateway")
assert len(set(c["case"] for c in cases)) == len(cases) == 17
for c in cases:
    if c["case"] in ("host-loopback", "shim-close"):
        assert c["result"] == "blocked"
        continue
    allowed = c["case"] in ("shim-view", "raw-view", "mcp-call")
    assert c["status"] == (200 if allowed else 403)
    assert bool(c["upstream"]) == (allowed or c["case"].endswith("-inbound"))
print("All checks passed")
