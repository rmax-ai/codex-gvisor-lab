# Permission pools and a mandatory HTTP gateway

For this workload, keep a read-only worker per session and profile for repeated trusted reads. Give untrusted jobs a fresh worker and a private workspace snapshot. Use a host-side gateway in both cases. A shared writable Bash worker was fast, but it gave the inspector write access and exposed a prior call's private state.

This follow-up isolates the execution layer from the Codex loop in the [original experiment](../README.md). It exercises real Bash and rootless gVisor on ARM64 using runsc release-20261224.0, systrap, network none and ignore-cgroups. Calls are scripted. No model, real GitHub credentials or remote MCP server participated.

## Latency

Medians in milliseconds. Each of ten rounds rotates the starting mode and runs four sequential calls per mode, alternating writable and read-only requests. The last column is a separate benchmark of the same approved HTTP read, twelve trials per mode in rotating order.

| Strategy | Local call | Four calls including setup and teardown | Proxied gh read |
|---|---:|---:|---:|
| Fresh run per call | 116.6 | 446.1 | 155.2 |
| Single-use worker started before dispatch | 50.6 | 685.8 | — |
| One reusable worker per mount profile | 36.9 | 382.5 | 67.8 |
| One writable Bash sandbox | 40.8 | 292.8 | 62.7 |

Profile pooling cut median local dispatch by 68% versus fresh. The full four-call sequence saved 14%. Prestarting a disposable worker moved startup off the dispatch timer but increased total work in this sequential test. We did not test concurrent refill or queueing. The roughly 5 ms gap between pooled and shared proxied reads is small for this sample.

All strategies launch a new Bash process per call. Fresh includes bundle preparation, run and cleanup. The other call timers cover runsc exec against a started container. The sequence timer includes preparing workers and deleting them at the end. Single-use workers stay idle until that cleanup. No image assembly or network round trips are timed. Proxy times include the shim and local fixture. No claims about real GitHub latency or production capacity follow from these samples.

## State boundaries

The first writer leaves a marker in /tmp and a result on the project mount. Across ten rounds, the next writable call saw the marker 10/10 times in the profile pool. The pooled reader saw it 0/10 times and could never write. Both read requests in shared Bash could write and saw the marker in every round. Fresh and single-use workers never saw the marker. Every later call saw the project result.

A separate three-round test started a background sleep and checked its PID and command name, a shell environment variable, the temporary file and the output.

| Next call | Temporary file | Sleep process | Exported variable | Project output |
|---|---|---|---|---|
| Reuse writable worker | 3/3 | 3/3 | 0/3 | 3/3 |
| Separate read-only worker | 0/3 | 0/3 | 0/3 | 3/3 |
| Destroy and replace writable worker | 0/3 | 0/3 | 0/3 | 3/3 |
| Fresh per call | 0/3 | 0/3 | 0/3 | 3/3 |

A profile alone is insufficient as a pool key. Include tenant, session, project snapshot and policy version. Destroy workers when crossing trust boundaries. Copy only approved artifacts between private mounts. A read-only view of the entire project still exposes its contents.

## Bash, gh and MCP

The sandbox has no external network interface. A host loopback listener accepted a host connection and was unreachable from Bash. For each proxied call the harness connects stdin and stdout to a dedicated socket pair carrying one HTTP/1.1 exchange. The shim prints the reply on stderr for the harness to verify. The host parses an exact request shape and invokes an in-memory upstream with fixed arguments. No arbitrary URL, authentication header or client byte stream is forwarded.

The 17 [gateway checks](gateway.jsonl) cover the following.

- The gh shim accepts issue view 7 and rejects issue close. Raw Bash can skip the shim. The host accepted an equivalent raw GET and rejected a write, alternate host, extra header and query data before invoking the upstream.
- The MCP route checks the JSON-RPC envelope, method, tool, arguments and ID. A valid tools/call passed. A different method, different tool, extra arguments, changed ID, batch and duplicate key all failed before dispatch.
- Both routes rejected an unexpected upstream response and returned a fixed denial without the canary. The policy accepts only a known fixture response, including the literal state open. This tests fail-closed behavior with a tiny vocabulary.

The gateway controls the tested external operations. It cannot revoke local write access, clear stale processes or prevent a shell reading its mounts. The shim offers a convenient CLI. The host makes the authorization decision.

This is a one-request HTTP adapter, not a general forward proxy or a full MCP implementation. No CONNECT, TLS, redirects, notifications, streaming, discovery or session negotiation are supported. Production work would need authenticated caller context outside the shell, scoped credentials, bounded parsing and output, per-server tool schemas, request correlation, explicit treatment of server-initiated messages, rate limits and auditing. Model traffic, logs, stderr and returned artifacts also need their own data policies. Timing and other covert channels were not evaluated. Run only the supplied fixtures.

## Replay

From this directory, run `python3 verify.py` to check the recorded samples. To regenerate them in a clean checkout with Bash, sleep, ldd, Python 3 and rootless runsc on the lab host, use the following commands. They replace the four result files.

```bash
set -eu
mountpoint -q /scratch || exit 1
TMPDIR=$(mktemp -d "/scratch/tmp/$(id -un)/job.XXXXXXXX")
export TMPDIR
python3 -B experiment.py > samples.jsonl
python3 -B leakage.py > leakage.jsonl
python3 -B gateway_test.py > gateway.jsonl
python3 -B gateway_test.py bench > proxy-times.jsonl
python3 verify.py
rmdir "$TMPDIR"
```

In samples.jsonl the three positions of seen indicate temporary marker (T), workspace output (W) and successful write (+). A dash indicates absence or denial. Each four-call sequence ends with a total_ms row.
