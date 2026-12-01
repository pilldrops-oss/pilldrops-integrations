"""PillDropsExecutor against a stand-in sandbox that runs commands in a local directory."""
import subprocess

import pytest
from pilldrops import ExecResult
from smolagents.default_tools import FinalAnswerTool
from smolagents.utils import AgentError

from smolagents_pilldrops import PillDropsExecutor
from smolagents_pilldrops.kernel import execute


def test_kernel_keeps_state_and_returns_the_trailing_expression():
    ns = {"__name__": "__main__"}
    assert execute("x = 6\nprint('set')", ns) == {"logs": "set\n", "result": None, "error": None}
    assert execute("x * 7", ns)["result"] == "42"
    err = execute("1 / 0", ns)["error"]
    assert err["name"] == "ZeroDivisionError" and "Traceback" in err["traceback"]


class _LocalFiles:
    def __init__(self, home):
        self._home = home

    def write(self, path, content):
        (self._home / path).write_bytes(content.encode() if isinstance(content, str) else content)


class _LocalSandbox:
    id = "sb-local"

    def __init__(self, home):
        self._home = home
        self.files = _LocalFiles(home)

    def run(self, cmd, cwd="", timeout=60, env=None):
        p = subprocess.run(["sh", "-c", cmd], cwd=self._home, capture_output=True, text=True, timeout=timeout)
        return ExecResult(p.stdout, p.stderr, p.returncode, False)


@pytest.fixture
def executor(tmp_path):
    ex = PillDropsExecutor(sandbox=_LocalSandbox(tmp_path))
    yield ex
    subprocess.run(["pkill", "-f", "[.]pilldrops-kernel.py serve"])


def test_steps_share_variables(executor):
    executor.run_code_raise_errors("total = sum(range(10))")
    out = executor.run_code_raise_errors("print('ok'); total")
    assert (out.output, out.logs, out.is_final_answer) == ("45", "ok\n", False)


def test_errors_raise_agent_error(executor):
    with pytest.raises(AgentError, match="NameError"):
        executor.run_code_raise_errors("undefined_name")


def test_final_answer_is_detected(executor):
    executor.installed_packages = ["pillow", "numpy"]  # the tool's requirements; nothing to install here
    executor.send_tools({"final_answer": FinalAnswerTool()})
    out = executor.run_code_raise_errors("final_answer({'n': 3})")
    assert out.is_final_answer and out.output == {"n": 3}
