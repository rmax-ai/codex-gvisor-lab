"""A deliberately narrow HTTP/1.1 fixture gateway over a dedicated stdio channel."""
import json

GH = b"GET /repos/lab/demo/issues/7 HTTP/1.1"
MCP = b"POST /mcp HTTP/1.1"
HOST = b"Host: fixture"
ISSUE = {"number": 7, "state": "open"}
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "issue_state", "arguments": {"number": 7}}}


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False).encode()


def policy(stream, upstream):
    # No forwarding of client headers, URLs, IDs or free-form strings.
    line = stream.readline(256)
    if stream.readline(128) != HOST + b"\r\n":
        raise ValueError("host")
    if line == GH + b"\r\n":
        if stream.readline(128) != b"\r\n":
            raise ValueError("headers")
        issue = upstream("issue", 7)
        if canonical(issue) != canonical(ISSUE):
            raise ValueError("upstream issue")
        return ISSUE
    if line != MCP + b"\r\n":
        raise ValueError("route")
    if stream.readline(128) != b"Content-Type: application/json\r\n":
        raise ValueError("media type")
    length = stream.readline(64)
    size = int(length.split(b":", 1)[1])
    if not 0 < size <= 1024 or length != f"Content-Length: {size}\r\n".encode():
        raise ValueError("size")
    if stream.readline(128) != b"\r\n":
        raise ValueError("headers")
    body = stream.read(size)
    if len(body) != size or canonical(json.loads(body, object_pairs_hook=unique)) != canonical(CALL):
        raise ValueError("MCP envelope, tool or arguments")
    result = upstream("issue_state", 7)
    safe = {"jsonrpc": "2.0", "id": 1, "result": {
        "content": [{"type": "text", "text": "open"}]}}
    if canonical(result) != canonical(safe):
        raise ValueError("MCP response")
    return safe


def respond(stream, upstream):
    try:
        body = canonical(policy(stream, upstream)) + b"\n"
        status = b"200 OK"
    except (ValueError, KeyError, TypeError, IndexError, RecursionError, OSError):
        body = b'{"error":"denied"}\n'
        status = b"403 Forbidden"
    return (b"HTTP/1.1 " + status + b"\r\nContent-Type: application/json\r\n" +
            f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
