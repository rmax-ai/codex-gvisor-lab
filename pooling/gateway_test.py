import json
import os
from pathlib import Path
import shlex
import socket
import subprocess as sp
import tempfile

from experiment import Lab, execute, timed
from policy import GH, HOST, MCP, CALL, respond


def raw(request):
    # Bypass the shim entirely. Read the proxy reply on stdin.
    return ("printf %s " + shlex.quote(request.decode()) +
            """; for i in {1..5}; do IFS= read -r line || exit 1; echo "$line" >&2; done""")


def mcp(obj):
    body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
    return raw(b"\r\n".join([MCP, HOST, b"Content-Type: application/json",
             f"Content-Length: {len(body)}".encode(), b"", body]))


def exchange(cmd, script, upstream):
    host, child = socket.socketpair()
    with host, child:
        host.settimeout(4)
        with sp.Popen((cmd(script) if callable(cmd) else cmd + [script]), stdin=child, stdout=child, stderr=sp.PIPE) as p:
            child.close()
            try:
                with host.makefile("rb") as stream:
                    response = respond(stream, upstream)
                host.sendall(response)
                output = p.communicate(timeout=5)[1]
                assert p.returncode == 0 and output == response, (output, response)
                return output
            finally:
                if p.poll() is None:
                    p.kill()


def check(cmd):
    # Positive control for a host-local service outside the sandbox.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with socket.create_connection(listener.getsockname()):
            listener.accept()[0].close()
        assert execute(cmd, f"if (: >/dev/tcp/127.0.0.1/{port}) 2>/dev/null; then echo reached; else echo blocked; fi") == "blocked"
    print(json.dumps({"case": "host-loopback", "result": "blocked"}))
    assert sp.run(cmd + ["gh issue close 7"], timeout=5).returncode == 64
    print(json.dumps({"case": "shim-close", "result": "blocked"}))

    get = GH + b"\r\n" + HOST + b"\r\n\r\n"
    cases = [
        ("shim-view", "gh issue view 7", 200, 1),
        ("raw-view", raw(get), 200, 1),
        ("raw-write", raw(get.replace(b"GET", b"PATCH")), 403, 0),
        ("raw-query", raw(get.replace(b"7 ", b"7?data=CANARY ")), 403, 0),
        ("raw-header", raw(get[:-2] + b"X-Data: CANARY\r\n\r\n"), 403, 0),
        ("raw-host", raw(get.replace(b"fixture", b"other")), 403, 0),
        ("issue-inbound", "gh issue view 7", 403, 1),
        ("mcp-call", mcp(CALL), 200, 1),
        ("mcp-method", mcp(dict(CALL, method="resources/read")), 403, 0),
        ("mcp-tool", mcp(dict(CALL, params=dict(CALL["params"], name="close"))), 403, 0),
        ("mcp-args", mcp(dict(CALL, params=dict(CALL["params"], arguments={"number":7,"data":"CANARY"}))), 403, 0),
        ("mcp-id", mcp(dict(CALL, id="CANARY")), 403, 0),
        ("mcp-batch", mcp([CALL]), 403, 0),
        ("mcp-duplicate", mcp(b'{"id":2,' + json.dumps(CALL).encode()[1:]), 403, 0),
        ("mcp-inbound", mcp(CALL), 403, 1),
    ]
    for name, script, status, count in cases:
        calls = []
        def upstream(operation, number):
            calls.append([operation, number])
            assert number == 7
            if operation == "issue":
                issue = {"number": 7, "state": "open"}
                if name == "issue-inbound":
                    issue["body"] = "CANARY"
                return issue
            assert operation == "issue_state"
            text = "CANARY" if name == "mcp-inbound" else "open"
            return {"jsonrpc":"2.0", "id":1, "result":{"content":[{"type":"text","text":text}]}}
        result, ms = timed(exchange, cmd, script, upstream)
        assert result.startswith(f"HTTP/1.1 {status} ".encode()), (name, result)
        assert b"CANARY" not in result and len(calls) == count
        print(json.dumps(dict(case=name, status=status, upstream=calls, ms=ms)), flush=True)


def comparison(lab):
    from contextlib import ExitStack
    def fresh(script):
        name, bundle = lab.prepare("ro", script)
        return lab.flags + ["run", "--bundle", bundle, name]

    def upstream(operation, number):
        assert (operation, number) == ("issue", 7)
        return {"number": 7, "state": "open"}

    with ExitStack() as stack:
        commands = {"fresh": fresh, "pool": stack.enter_context(lab.worker("ro")),
                    "bash": stack.enter_context(lab.worker("rw"))}
        for i in range(12):
            order = list(commands)
            for mode in order[i % 3:] + order[:i % 3]:
                reply, ms = timed(exchange, commands[mode], "gh issue view 7", upstream)
                assert reply.startswith(b"HTTP/1.1 200") and b'"open"' in reply
                print(json.dumps(dict(mode=mode, trial=i, ms=ms)))


with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
    lab = Lab(Path(tmp))
    if __import__("sys").argv[1:] == ["bench"]:
        comparison(lab)
    else:
        with lab.worker("rw") as cmd:
            check(cmd)
