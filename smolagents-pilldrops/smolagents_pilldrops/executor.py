"""PillDrops executor for smolagents' CodeAgent."""

from __future__ import annotations

import json
import shlex
import time
import uuid
from pathlib import Path

from pilldrops import Sandbox
from smolagents.monitoring import AgentLogger, LogLevel
from smolagents.remote_executors import RemotePythonExecutor
from smolagents.utils import AgentError
from smolagents.local_python_executor import CodeOutput

_KERNEL_SOURCE = (Path(__file__).parent / "kernel.py").read_text()
_KERNEL = ".pilldrops-kernel.py"


class PillDropsExecutor(RemotePythonExecutor):
    """Runs a CodeAgent's code in a PillDrops sandbox. Variables persist between steps.

    Args:
        additional_imports: Python packages to pip install in the sandbox.
        logger: smolagents logger; a default one is made when omitted.
        allow_pickle: See `RemotePythonExecutor`; keep `False` unless you trust the sandbox output.
        sandbox: An existing sandbox to use. When omitted, one is created and deleted by `cleanup()`.
        template: Template for a created sandbox.
        timeout: Seconds each code step may run.
        **create_kwargs: Passed to `pilldrops.Sandbox.create`, e.g. `timeout=1800` for the sandbox lifetime.
    """

    def __init__(
        self,
        additional_imports: list[str] | None = None,
        logger: AgentLogger | None = None,
        allow_pickle: bool = False,
        *,
        sandbox: Sandbox | None = None,
        template: str = "code-interpreter",
        timeout: int = 300,
        **create_kwargs,
    ):
        super().__init__(additional_imports or [], logger or AgentLogger(level=LogLevel.INFO), allow_pickle)
        self._owns_sandbox = sandbox is None
        self.sandbox = sandbox or Sandbox.create(template, **create_kwargs)
        self.timeout = timeout
        self._start_kernel()
        self.installed_packages = self.install_packages(self.additional_imports)
        self.logger.log(f"PillDrops sandbox {self.sandbox.id} is running", level=LogLevel.INFO)

    def _start_kernel(self) -> None:
        self.sandbox.files.write(_KERNEL, _KERNEL_SOURCE)
        self.sandbox.run(f"rm -f /tmp/pilldrops-kernel.sock; nohup python3 {_KERNEL} serve > .pilldrops-kernel.log 2>&1 &")
        for _ in range(50):
            if self.sandbox.run("test -S /tmp/pilldrops-kernel.sock").exit_code == 0:
                return
            time.sleep(0.2)
        raise RuntimeError(f"the Python kernel did not start in sandbox {self.sandbox.id}")

    def install_packages(self, additional_imports: list[str]) -> list[str]:
        if additional_imports:
            result = self.sandbox.run(
                f"python3 -m pip install -q {' '.join(shlex.quote(p) for p in additional_imports)}", timeout=600
            )
            self.logger.log(result.stdout + result.stderr)
        return additional_imports

    def run_code_raise_errors(self, code: str) -> CodeOutput:
        path = f".pilldrops-step-{uuid.uuid4().hex}.py"
        self.sandbox.files.write(path, code)
        result = self.sandbox.run(f"python3 {_KERNEL} run {path}", timeout=self.timeout)
        if result.exit_code != 0:
            raise AgentError(f"Executing code failed in the sandbox:\n{result.stderr or result.stdout}", self.logger)
        reply = json.loads(result.stdout)
        logs, error = reply["logs"], reply["error"]
        if error:
            if error["name"] == RemotePythonExecutor.FINAL_ANSWER_EXCEPTION:
                answer = self._deserialize_final_answer(error["value"], self.allow_pickle)
                return CodeOutput(output=answer, logs=logs, is_final_answer=True)
            raise AgentError(
                f"{logs}\nExecuting code yielded an error:\n{error['name']}\n{error['value']}\n{error['traceback']}",
                self.logger,
            )
        return CodeOutput(output=reply["result"], logs=logs, is_final_answer=False)

    def cleanup(self) -> None:
        """Delete the sandbox if this executor created it."""
        if self._owns_sandbox and getattr(self, "sandbox", None) is not None:
            self.sandbox.kill()
            self.sandbox = None
