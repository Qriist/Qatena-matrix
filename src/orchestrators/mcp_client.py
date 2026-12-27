"""src/orchestrators/mcp_client.py -- PHASE 4: the stdio MCP client for
the installed Qatena server. The mechanics, researched from the server
source (qatena/server.py + qatena/__main__.py, 0.6.16):

  - transport: newline-delimited JSON (one JSON-RPC 2.0 object per
    line, UTF-8); the server reads stdin, writes stdout, diagnostics go
    to stderr; serial message loop until stdin EOF.
  - spawn: `python -m qatena` (the installed package's entry point --
    the console script qatena.exe is the same package) with the env var
    QATENA_ARMORY pointed at the SIMULATION armory dir (the server's
    armory resolution: env override, else the default %LOCALAPPDATA%
    \\Qatena -- the default is NEVER used here; the simulation gets its
    own armory under the matrix repo).
  - handshake: initialize (protocolVersion 2025-06-18 -- the server's
    default; the server echoes whatever the client supplies) then the
    initialized notification; then tools/call requests (id-matched).
  - the call shape: tools/call {name, arguments} -> result.content[0]
    .text carries the JSON payload; a tool-level error rides as
    {"error": {"code", "message"}} in the payload with isError true --
    raised here as ToolError(code, message).

THE DEFAULT ARMORY IS OFF-LIMITS: this client only ever points at the
armory dir it is given (the runner hands it the simulation dir); the
default resolution path is never touched.
"""
import json
import os
import subprocess
import sys

# the MCP protocol version the server defaults to (server.py's
# _DEFAULT_PROTOCOL_VERSION)
PROTOCOL_VERSION = "2025-06-18"


class ToolError(Exception):
    """A tool-level error: the server's {"error": {"code", "message"}}
    payload (isError true). The code is the server's own vocabulary
    (duplicate_name, not_found, validation_failed, ...)."""

    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__("%s: %s" % (code, message))


class QatenaServer:
    """The spawned server + the JSON-RPC conversation. One instance per
    armory dir; the caller owns the lifecycle (start -> calls -> close).
    """

    def __init__(self, armory_dir):
        self.armory_dir = armory_dir
        self.proc = None
        self._id = 0

    def start(self):
        """Spawn the server (python -m qatena) with the armory pointed
        at the simulation dir, and run the initialize handshake."""
        env = dict(os.environ)
        env["QATENA_ARMORY"] = self.armory_dir
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "qatena"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=None,  # the server's diagnostics ride our stderr
            env=env, text=True, encoding="utf-8", bufsize=1)
        self._send({"jsonrpc": "2.0", "id": self._next_id(),
                    "method": "initialize",
                    "params": {"protocolVersion": PROTOCOL_VERSION,
                               "capabilities": {},
                               "clientInfo": {"name": "matrix-generator",
                                              "version": "1.0"}}})
        res = self._expect_result()
        info = res.get("serverInfo", {})
        if info.get("name") != "qatena":
            raise RuntimeError("the spawned server is not qatena: %r" % info)
        self._send({"jsonrpc": "2.0", "method":
                    "notifications/initialized"})
        return info

    def close(self):
        """Close stdin (the server's loop ends at EOF) and wait."""
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=30)
        finally:
            self.proc = None

    # -- the conversation
    def _next_id(self):
        self._id += 1
        return self._id

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def _recv(self):
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("the server closed its stdout"
                               " (crash? check the stderr above)")
        return json.loads(line)

    def _expect_result(self):
        """Read lines until the response to the last sent id arrives
        (the server is serial, but notifications may interleave)."""
        want = self._id
        while True:
            msg = self._recv()
            if msg.get("id") != want:
                continue
            if "error" in msg:
                raise RuntimeError("jsonrpc error: %r" % msg["error"])
            return msg.get("result", {})

    def call(self, tool, arguments):
        """One tools/call; returns the payload dict. A tool-level error
        raises ToolError(code, message)."""
        self._send({"jsonrpc": "2.0", "id": self._next_id(),
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments}})
        want = self._id
        while True:
            msg = self._recv()
            if msg.get("id") != want:
                continue
            if "error" in msg:
                raise RuntimeError("jsonrpc error: %r" % msg["error"])
            result = msg.get("result", {})
            content = result.get("content") or []
            text = content[0].get("text", "{}") if content else "{}"
            payload = json.loads(text)
            if isinstance(payload, dict) and "error" in payload:
                err = payload["error"]
                raise ToolError(err.get("code", "unknown"),
                                err.get("message", ""))
            return payload

    def equip(self, path, saga=None):
        """Equip the simulation vambrace at the given ABSOLUTE path (the
        parent must exist; the file must not). The sidecar derives from
        the path's stem (<stem>.history.db -- verified from the server's
        db.py). Returns the vambrace key."""
        args = {"action": "equip", "path": os.path.abspath(path)}
        if saga is not None:
            args["saga"] = saga
        payload = self.call("vambrace", args)
        key = payload.get("vambrace")
        if not key:
            raise RuntimeError("equip returned no vambrace key: %r" % payload)
        return key