"""PillDropsSandbox against a stand-in sandbox that runs commands in a local directory."""
import subprocess

import pytest
from pilldrops import ExecResult

from langchain_pilldrops import PillDropsSandbox


class _LocalFiles:
    def __init__(self, home):
        self._home = home

    def write(self, path, content):
        (self._home / path).write_bytes(content)


class _LocalSandbox:
    id = "sb-local"

    def __init__(self, home):
        self._home = home
        self.files = _LocalFiles(home)

    def run(self, cmd, cwd="", timeout=60, env=None):
        p = subprocess.run(["sh", "-c", cmd], cwd=self._home, capture_output=True, text=True, timeout=timeout)
        return ExecResult(p.stdout, p.stderr, p.returncode, False)


@pytest.fixture
def backend(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return PillDropsSandbox(sandbox=_LocalSandbox(home))


def test_execute_combines_stdout_and_stderr(backend):
    r = backend.execute("echo out; echo err >&2; exit 3")
    assert r.output == "out\n\n<stderr>err</stderr>"
    assert r.exit_code == 3


def test_upload_then_download_round_trips_bytes_anywhere(backend, tmp_path):
    target = str(tmp_path / "outside" / "nested" / "data.bin")
    blob = bytes(range(256)) * 50
    assert backend.upload_files([(target, blob)])[0].error is None
    assert backend.download_files([target])[0].content == blob
    assert list((tmp_path / "home").iterdir()) == []  # nothing staged is left behind


def test_errors_are_reported_per_file(backend, tmp_path):
    missing, folder = str(tmp_path / "missing.txt"), str(tmp_path)
    got = backend.download_files(["relative.txt", missing, folder])
    assert [r.error for r in got] == ["invalid_path", "file_not_found", "is_directory"]
    assert backend.upload_files([("relative.txt", b"x")])[0].error == "invalid_path"
    assert backend.upload_files([(folder, b"x")])[0].error == "is_directory"


def test_inherited_file_tools_work(backend, tmp_path):
    path = str(tmp_path / "notes.txt")
    assert backend.write(path, "alpha\nbeta\n").error is None
    assert backend.edit(path, "beta", "gamma").error is None
    assert "gamma" in backend.read(path).file_data["content"]
