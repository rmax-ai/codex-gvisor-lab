# Codex app-server under rootless gVisor

Use a persistent agent sandbox per session and dispatch tools through a small trusted broker outside it. Give the broker a fixed mapping from tool names to executables, mounts, limits and egress policy. The agent supplies validated inputs only. The hybrid trial demonstrates this split with two sibling workers.

## Results on rmax-lab

Codex CLI 0.177.3, runsc release-20261224.0, ARM64, Go 1.24.0. Three trials per layout with rotated order. Each starts a new server and completes one ephemeral turn with two dynamic tools. Times in ms are medians, with six calls per layout.

| Layout | Thread ready | Tool call | Inspector writes | Sees builder marker | Reads agent config | File limits build / inspect |
|---|---:|---:|---|---|---|---|
| Host agent, fresh workers | 419 | 67.84 | No | No | No | 128 / 32 |
| Shared agent and tools | 1511 | 12.80 | Yes | Yes | Yes | 1024 / 1024 |
| Sandboxed agent, fresh workers | 1270 | 75.34 | No | No | No | 128 / 32 |

The inspector read the expected build byte in every trial. Shared mode uses runsc exec with inherited mounts and default limits. Its write access was granted by that design. Fresh workers get separate tmpfs mounts and a common output directory mounted writable for build and read-only for inspection. The hybrid agent has no output mount. Config checks use access(R_OK) on a synthetic config. File limits are observed via getrlimit. Times include process launch, exclude bundle preparation and end before server shutdown. Small samples and variable startup make total times unsuitable for ranking the two sandboxed agents.

## Scope

model.go starts a loopback Responses fixture and the real app-server. No live model or account credentials are needed. lab.py handles item/tool/call over stdio with a fixed sequence and empty arguments. Only the fixture runs in host mode alongside Codex and the broker. All gVisor instances use rootless systrap, network none and ignore-cgroups. Codex logged a missing system bubblewrap warning and indicated bundled fallback. Built-in shell execution was never exercised.

This is a controlled experiment. Before using real workloads, restrict other execution routes including shell and MCP, keep credentials outside workers, validate artifacts, enforce timeouts and CPU/memory budgets, and mediate model traffic separately. Only file descriptor limits were varied here. A read-only directory still exposes everything in it. Stage only approved outputs. For frequent calls consider reusing workers within one session and permission profile after measuring state leakage.

## Replay

Requires Python 3, gcc with static libc, Go, codex, runsc and the account scratch mount. From this repository run

```sh
bash run.sh > replay.jsonl
python3 verify.py
```

verify.py checks the recorded results.jsonl by default. Pass replay.jsonl as an argument to check a new run. The temporary server homes and bundles stay outside Git.

## Follow-up

[Permission pools, state leakage and the Bash, gh and MCP policy gateway](pooling/README.md)
