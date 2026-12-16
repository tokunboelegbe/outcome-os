"""Read-only, synthetic MCP stdio demonstration. Run as a module."""

import argparse
import json
import sys

if __package__:
    from .sandbox import VERSION, demo
else:
    # An absolute path works regardless of the client's working directory.
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sandbox import VERSION, demo

_PROTOCOL = "2025-06-18"
_MAX_LINE = 65536
_DESCRIPTIONS = {
    "intake_summary": "Count accepted synthetic documents and inquiries.",
    "settlement_summary": "Compare synthetic settlement observations. No payment proof.",
}


def _tool(name):
    return {
        "name": name,
        "description": _DESCRIPTIONS[name],
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


def _error(code, message, ref=None):
    return {"jsonrpc": "2.0", "id": ref, "error": {"code": code, "message": message}}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def _reject_constant(_):
    raise ValueError("Invalid JSON constant")


class Session:
    def __init__(self, *, finance=False):
        self.state = "new"
        # Never load caller-selected data or accept an authority via JSON-RPC.
        projections = demo()
        self._visible = {"intake_summary": projections["intake_summary"]}
        if finance:
            self._visible["settlement_summary"] = projections["settlement_summary"]

    def handle(self, line):
        self.event = "protocol"
        try:
            request = json.loads(line.decode("utf-8"), object_pairs_hook=_unique,
                                 parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            return _error(-32700, "Parse error")
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or
                not isinstance(request.get("method"), str)):
            return _error(-32600, "Invalid Request")
        method = request["method"]
        params = request.get("params", {})
        valid_params = isinstance(params, dict) and isinstance(params.get("_meta", {}), dict)
        if "id" not in request:
            if (method == "notifications/initialized" and self.state == "pending"
                    and valid_params and params.keys() <= {"_meta"}):
                self.state = "ready"
            return None
        ref = request["id"]
        if type(ref) not in (int, str):
            return _error(-32600, "Invalid Request")
        if not valid_params:
            return _error(-32602, "Invalid params", ref)
        if method == "ping":
            result = {}
        elif method == "initialize" and self.state == "new":
            client = params.get("clientInfo")
            if (not isinstance(params.get("protocolVersion"), str) or
                    not params["protocolVersion"].strip() or
                    not isinstance(client, dict) or
                    not all(isinstance(client.get(k), str) and client[k].strip()
                            for k in ("name", "version")) or
                    not isinstance(params.get("capabilities"), dict)):
                return _error(-32602, "Invalid params", ref)
            self.state = "pending"
            result = {
                "protocolVersion": _PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "outcome-os-rehearsal", "version": VERSION},
            }
        elif self.state != "ready":
            return _error(-32002, "Initialization required", ref)
        elif method == "tools/list":
            # This server returns one complete page and never issues a cursor.
            if params.keys() - {"_meta"}:
                return _error(-32602, "Invalid params", ref)
            result = {"tools": [_tool(name) for name in self._visible]}
        elif method == "tools/call":
            name = params.get("name")
            if (type(name) is not str or name not in self._visible or
                    params.get("arguments", {}) != {} or
                    params.keys() - {"name", "arguments", "_meta"}):
                return _error(-32602, "Unknown or disallowed tool or arguments", ref)
            self.event = name  # Only after the operation is allowlisted.
            text = json.dumps(self._visible[name], sort_keys=True)
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        else:
            return _error(-32601, "Method not found", ref)
        return {"jsonrpc": "2.0", "id": ref, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finance", action="store_true",
                        help="Include the synthetic settlement summary for this process")
    session = Session(finance=parser.parse_args().finance)
    while line := sys.stdin.buffer.readline(_MAX_LINE + 1):
        if len(line) > _MAX_LINE:
            print("oversized_frame", file=sys.stderr, flush=True)
            return 2
        response = session.handle(line)
        if response is not None:
            # Log only fixed result categories. No client values or arguments.
            error = response.get("error")
            print(session.event, "rejected" if error else "ok", file=sys.stderr, flush=True)
            print(json.dumps(response, separators=(",", ":")), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
