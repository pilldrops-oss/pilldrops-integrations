"""PillDrops sandbox backend for Deep Agents."""

from __future__ import annotations

import base64
import posixpath
import shlex
import uuid

from deepagents.backends.protocol import (
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
)
from deepagents.backends.sandbox import BaseSandbox
from pilldrops import Sandbox

# Exit codes of the shell checks in upload_files and download_files.
_NOT_FOUND = 3
_IS_DIRECTORY = 4


class PillDropsSandbox(BaseSandbox):
    """Deep Agents backend that runs commands and file operations in a PillDrops sandbox.

    File operations inherited from `BaseSandbox` run through `execute()`. Uploads and
    downloads go through the sandbox too, so they work for any absolute path.
    """

    def __init__(self, *, sandbox: Sandbox, timeout: int = 30 * 60) -> None:
        """Wrap an existing sandbox.

        Args:
            sandbox: A sandbox from `pilldrops.Sandbox.create()` or `Sandbox.connect()`.
            timeout: Default command timeout in seconds when `execute()` gets none.
        """
        self._sandbox = sandbox
        self._default_timeout = timeout

    @property
    def id(self) -> str:
        """Return the PillDrops sandbox id."""
        return self._sandbox.id

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        """Run a shell command in the sandbox and return its combined output."""
        result = self._sandbox.run(command, timeout=timeout or self._default_timeout)
        output = result.stdout
        if result.stderr.strip():
            output += f"\n<stderr>{result.stderr.strip()}</stderr>"
        return ExecuteResponse(output=output, exit_code=result.exit_code, truncated=result.truncated)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        """Write files into the sandbox, creating parent directories."""
        responses = []
        for path, content in files:
            if not path.startswith("/"):
                responses.append(FileUploadResponse(path=path, error="invalid_path"))
                continue
            # The files API is rooted at the sandbox home, so stage there and move into place.
            staged = f".pilldrops-upload-{uuid.uuid4().hex}"
            try:
                self._sandbox.files.write(staged, content)
                quoted = shlex.quote(path)
                moved = self._sandbox.run(
                    f"test -d {quoted} && exit {_IS_DIRECTORY}; "
                    f"mkdir -p {shlex.quote(posixpath.dirname(path))} && mv {staged} {quoted}"
                )
            except Exception as err:  # noqa: BLE001 - reported per file, as the protocol asks
                responses.append(FileUploadResponse(path=path, error=str(err)))
                continue
            if moved.exit_code == 0:
                responses.append(FileUploadResponse(path=path, error=None))
            else:
                self._sandbox.run(f"rm -f {staged}")
                responses.append(FileUploadResponse(path=path, error=_upload_error(moved)))
        return responses

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        """Read files from the sandbox."""
        responses = []
        for path in paths:
            if not path.startswith("/"):
                responses.append(FileDownloadResponse(path=path, content=None, error="invalid_path"))
                continue
            quoted = shlex.quote(path)
            try:
                result = self._sandbox.run(
                    f"test -e {quoted} || exit {_NOT_FOUND}; test -d {quoted} && exit {_IS_DIRECTORY}; "
                    f"base64 < {quoted}"
                )
            except Exception as err:  # noqa: BLE001 - reported per file, as the protocol asks
                responses.append(FileDownloadResponse(path=path, content=None, error=str(err)))
                continue
            if result.exit_code == 0 and not result.truncated:
                responses.append(FileDownloadResponse(path=path, content=base64.b64decode(result.stdout), error=None))
            else:
                responses.append(FileDownloadResponse(path=path, content=None, error=_download_error(result)))
        return responses


def _upload_error(result) -> str:
    if result.exit_code == _IS_DIRECTORY:
        return "is_directory"
    if "Permission denied" in result.stderr:
        return "permission_denied"
    return result.stderr.strip() or "upload failed"


def _download_error(result) -> str:
    if result.exit_code == _NOT_FOUND:
        return "file_not_found"
    if result.exit_code == _IS_DIRECTORY:
        return "is_directory"
    if "Permission denied" in result.stderr:
        return "permission_denied"
    if result.truncated:
        return "file too large to download through exec (about 7 MB limit)"
    return result.stderr.strip() or "download failed"
