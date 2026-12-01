"""A minimal persistent Python kernel that runs inside the sandbox.

`python3 kernel.py serve` keeps one namespace alive and listens on a Unix socket.
`python3 kernel.py run <file>` sends that file's code to it and prints the JSON reply:
{"logs": ..., "result": repr of a trailing expression or null, "error": {name, value, traceback} or null}.
Standard library only, so it runs on any template with python3.
"""

import ast
import contextlib
import io
import json
import os
import socket
import sys
import traceback

SOCKET_PATH = "/tmp/pilldrops-kernel.sock"


def execute(code, namespace):
    out = io.StringIO()
    try:
        tree = ast.parse(code)
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        result = None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            exec(compile(tree, "<code>", "exec"), namespace)
            if last is not None:
                value = eval(compile(ast.Expression(last.value), "<code>", "eval"), namespace)
                if value is not None:
                    result = repr(value)
        return {"logs": out.getvalue(), "result": result, "error": None}
    except BaseException as e:  # the agent's code may raise anything, including SystemExit
        return {
            "logs": out.getvalue(),
            "result": None,
            "error": {"name": type(e).__name__, "value": str(e), "traceback": traceback.format_exc()},
        }


def _read_all(conn):
    chunks = []
    while chunk := conn.recv(65536):
        chunks.append(chunk)
    return b"".join(chunks)


def serve():
    with contextlib.suppress(FileNotFoundError):
        os.unlink(SOCKET_PATH)
    namespace = {"__name__": "__main__"}
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCKET_PATH)
    server.listen()
    while True:
        conn, _ = server.accept()
        with conn:
            reply = execute(_read_all(conn).decode(), namespace)
            conn.sendall(json.dumps(reply).encode())


def run(path):
    with open(path) as f:
        code = f.read()
    os.unlink(path)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(SOCKET_PATH)
    client.sendall(code.encode())
    client.shutdown(socket.SHUT_WR)
    sys.stdout.write(_read_all(client).decode())


if __name__ == "__main__":
    serve() if sys.argv[1] == "serve" else run(sys.argv[2])
