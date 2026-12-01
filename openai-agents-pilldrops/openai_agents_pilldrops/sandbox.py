"""PillDrops sandbox client and session for the OpenAI Agents SDK."""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import logging
import shlex
import uuid
from pathlib import Path
from typing import Literal

from agents.sandbox.errors import (
    ExecTransportError,
    WorkspaceArchiveReadError,
    WorkspaceArchiveWriteError,
    WorkspaceReadNotFoundError,
    WorkspaceStartError,
    WorkspaceWriteTypeError,
)
from agents.sandbox.manifest import Manifest
from agents.sandbox.session import SandboxSession, SandboxSessionState
from agents.sandbox.session.base_sandbox_session import BaseSandboxSession
from agents.sandbox.session.manager import Instrumentation
from agents.sandbox.session.runtime_helpers import RESOLVE_WORKSPACE_PATH_HELPER, RuntimeHelperScript
from agents.sandbox.session.sandbox_client import BaseSandboxClient, BaseSandboxClientOptions
from agents.sandbox.session.tar_workspace import shell_tar_exclude_args
from agents.sandbox.snapshot import SnapshotBase, SnapshotSpec, resolve_snapshot
from agents.sandbox.types import ExecResult, User
from agents.sandbox.util.tar_utils import UnsafeTarMemberError, validate_tar_bytes
from agents.sandbox.workspace_paths import posix_path_for_error, sandbox_path_str
from pilldrops import APIError, Sandbox

logger = logging.getLogger(__name__)

# Commands with no timeout still need one on the wire; a day is effectively unbounded.
_UNBOUNDED_EXEC_S = 24 * 60 * 60
_NOT_FOUND = 3


class PillDropsSandboxClientOptions(BaseSandboxClientOptions):
    """Options for a new PillDrops sandbox."""

    type: Literal["pilldrops"] = "pilldrops"
    template: str = "code-interpreter"
    timeout: int | None = None
    """Sandbox lifetime in seconds; the server default when unset."""
    envs: dict[str, str] | None = None
    pause_on_exit: bool = False
    """Pause instead of delete when the run ends, so `resume` can reconnect to it."""


class PillDropsSandboxSessionState(SandboxSessionState):
    type: Literal["pilldrops"] = "pilldrops"
    sandbox_id: str
    template: str = "code-interpreter"
    sandbox_timeout: int | None = None
    base_envs: dict[str, str] = {}
    pause_on_exit: bool = False


class PillDropsSandboxSession(BaseSandboxSession):
    """A session backed by one PillDrops sandbox. PTY sessions and per-user commands are not supported."""

    state: PillDropsSandboxSessionState

    def __init__(self, *, state: PillDropsSandboxSessionState, sandbox: Sandbox) -> None:
        self.state = state
        self._sandbox = sandbox

    @property
    def sandbox_id(self) -> str:
        return self.state.sandbox_id

    async def _validate_path_access(self, path: Path | str, *, for_write: bool = False) -> Path:
        return await self._validate_remote_path_access(path, for_write=for_write)

    def _runtime_helpers(self) -> tuple[RuntimeHelperScript, ...]:
        return (RESOLVE_WORKSPACE_PATH_HELPER,)

    def _current_runtime_helper_cache_key(self) -> object | None:
        return self.state.sandbox_id

    async def _resolved_envs(self) -> dict[str, str]:
        return {**self.state.base_envs, **await self.state.manifest.environment.resolve()}

    async def _run(self, command: str, *, timeout: float | None, cwd: str = "") -> ExecResult:
        seconds = _UNBOUNDED_EXEC_S if timeout is None else max(1, int(timeout))
        env = await self._resolved_envs()
        result = await asyncio.to_thread(self._sandbox.run, command, cwd, seconds, env or None)
        return ExecResult(
            stdout=result.stdout.encode("utf-8", errors="replace"),
            stderr=result.stderr.encode("utf-8", errors="replace"),
            exit_code=result.exit_code,
        )

    async def _prepare_backend_workspace(self) -> None:
        root = sandbox_path_str(self._workspace_root_path())
        try:
            result = await self._run(f"mkdir -p -- {shlex.quote(root)}", timeout=30)
        except Exception as e:
            raise WorkspaceStartError(path=self._workspace_root_path(), cause=e) from e
        if not result.ok():
            raise WorkspaceStartError(
                path=self._workspace_root_path(),
                context={"reason": "workspace_root_nonzero_exit", "stderr": result.stderr.decode()},
            )
        self.state.workspace_root_ready = True

    async def _exec_internal(self, *command: str | Path, timeout: float | None = None) -> ExecResult:
        parts = [str(c) for c in command]
        if len(parts) >= 4 and parts[0] == "sudo" and parts[1] == "-u" and parts[3] == "--":
            raise ExecTransportError(command=command, context={"reason": "pilldrops runs commands as root; users are not supported"})
        cwd = sandbox_path_str(self._workspace_root_path()) if self.state.workspace_root_ready else ""
        try:
            return await self._run(shlex.join(parts), timeout=timeout, cwd=cwd)
        except Exception as e:
            raise ExecTransportError(command=command, cause=e) from e

    async def read(self, path: Path, *, user: str | User | None = None) -> io.IOBase:
        if user is not None:
            raise WorkspaceArchiveReadError(path=path, context={"reason": "users are not supported"})
        target = shlex.quote(sandbox_path_str(await self._validate_path_access(path)))
        try:
            result = await self._run(f"test -f {target} || exit {_NOT_FOUND}; base64 < {target}", timeout=120)
        except Exception as e:
            raise WorkspaceArchiveReadError(path=path, cause=e) from e
        if result.exit_code == _NOT_FOUND:
            raise WorkspaceReadNotFoundError(path=path)
        if not result.ok():
            raise WorkspaceArchiveReadError(path=path, context={"stderr": result.stderr.decode()})
        return io.BytesIO(base64.b64decode(result.stdout))

    async def write(self, path: Path, data: io.IOBase, *, user: str | User | None = None) -> None:
        if user is not None:
            raise WorkspaceArchiveWriteError(path=path, context={"reason": "users are not supported"})
        payload = data.read()
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        if not isinstance(payload, bytes | bytearray):
            raise WorkspaceWriteTypeError(path=path, actual_type=type(payload).__name__)
        target = await self._validate_path_access(path, for_write=True)
        await self._put(bytes(payload), sandbox_path_str(target), error_path=target)

    async def _put(self, payload: bytes, target: str, *, error_path: Path) -> None:
        """Write bytes to any absolute path: the files API is rooted at the sandbox home, so stage there."""
        staged = f".pilldrops-upload-{uuid.uuid4().hex}"
        quoted = shlex.quote(target)
        try:
            await asyncio.to_thread(self._sandbox.files.write, staged, payload)
            result = await asyncio.to_thread(
                self._sandbox.run, f"mkdir -p -- \"$(dirname {quoted})\" && mv -- {staged} {quoted}"
            )
        except Exception as e:
            raise WorkspaceArchiveWriteError(path=error_path, cause=e) from e
        if result.exit_code != 0:
            await asyncio.to_thread(self._sandbox.run, f"rm -f -- {staged}")
            raise WorkspaceArchiveWriteError(path=error_path, context={"stderr": result.stderr})

    async def running(self) -> bool:
        if not self.state.workspace_root_ready:
            return False
        try:
            current = await asyncio.to_thread(Sandbox.connect, self.state.sandbox_id)
        except Exception:
            return False
        return current.status == "running"

    async def persist_workspace(self) -> io.IOBase:
        root = self._workspace_root_path()
        excludes = " ".join(shell_tar_exclude_args(self._persist_workspace_skip_relpaths()))
        try:
            result = await self._run(f"tar {excludes} -C {shlex.quote(root.as_posix())} -cf - . | base64", timeout=300)
        except Exception as e:
            raise WorkspaceArchiveReadError(path=posix_path_for_error(root), cause=e) from e
        if not result.ok():
            raise WorkspaceArchiveReadError(
                path=posix_path_for_error(root),
                context={"reason": "snapshot_nonzero_exit", "stderr": result.stderr.decode()},
            )
        try:
            return io.BytesIO(base64.b64decode(result.stdout))
        except (binascii.Error, ValueError) as e:
            raise WorkspaceArchiveReadError(
                path=posix_path_for_error(root), context={"reason": "snapshot_invalid_base64"}, cause=e
            ) from e

    async def hydrate_workspace(self, data: io.IOBase) -> None:
        root = self._workspace_root_path()
        error_root = posix_path_for_error(root)
        raw = data.read()
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not isinstance(raw, bytes | bytearray):
            raise WorkspaceWriteTypeError(path=root, actual_type=type(raw).__name__)
        try:
            validate_tar_bytes(bytes(raw), allow_external_symlink_targets=False)
        except UnsafeTarMemberError as e:
            raise WorkspaceArchiveWriteError(
                path=error_root, context={"reason": "unsafe_or_invalid_tar", "member": e.member}, cause=e
            ) from e
        tar_path = f"/tmp/sandbox-hydrate-{self.state.session_id.hex}.tar"
        await self._put(bytes(raw), tar_path, error_path=error_root)
        try:
            result = await self._run(
                f"mkdir -p -- {shlex.quote(root.as_posix())} && tar -C {shlex.quote(root.as_posix())} -xf {tar_path}",
                timeout=300,
            )
        finally:
            await self._run(f"rm -f -- {tar_path}", timeout=30)
        if not result.ok():
            raise WorkspaceArchiveWriteError(
                path=error_root, context={"reason": "hydrate_nonzero_exit", "stderr": result.stderr.decode()}
            )
        self.state.workspace_root_ready = True

    async def _shutdown_backend(self) -> None:
        try:
            if self.state.pause_on_exit:
                await asyncio.to_thread(self._sandbox.pause)
            else:
                await asyncio.to_thread(self._sandbox.kill)
        except Exception:
            logger.warning("Could not stop PillDrops sandbox %s", self.state.sandbox_id, exc_info=True)


class PillDropsSandboxClient(BaseSandboxClient[PillDropsSandboxClientOptions]):
    """Creates PillDrops sandboxes for `SandboxRunConfig(client=...)`. Reads `PILLDROPS_API_KEY`."""

    backend_id = "pilldrops"

    def __init__(self, *, instrumentation: Instrumentation | None = None) -> None:
        self._instrumentation = instrumentation if instrumentation is not None else Instrumentation()
        self._dependencies = None

    async def create(
        self,
        *,
        snapshot: SnapshotSpec | SnapshotBase | None = None,
        manifest: Manifest | None = None,
        options: PillDropsSandboxClientOptions,
    ) -> SandboxSession:
        manifest = manifest if manifest is not None else Manifest()
        self._validate_manifest_for_create(manifest)
        if manifest.ephemeral_mount_targets():
            raise ValueError("PillDropsSandboxClient does not support manifest mounts")
        base_envs = dict(options.envs or {})
        envs = {**base_envs, **await manifest.environment.resolve()}
        sandbox = await asyncio.to_thread(
            Sandbox.create, options.template, env=envs or None, timeout=options.timeout or 0
        )
        session_id = uuid.uuid4()
        state = PillDropsSandboxSessionState(
            session_id=session_id,
            manifest=manifest,
            snapshot=resolve_snapshot(snapshot, str(session_id)),
            sandbox_id=sandbox.id,
            template=options.template,
            sandbox_timeout=options.timeout,
            base_envs=base_envs,
            pause_on_exit=options.pause_on_exit,
        )
        return self._wrap_session(PillDropsSandboxSession(state=state, sandbox=sandbox), instrumentation=self._instrumentation)

    async def delete(self, session: SandboxSession) -> SandboxSession:
        if not isinstance(session._inner, PillDropsSandboxSession):
            raise TypeError("PillDropsSandboxClient.delete expects a PillDropsSandboxSession")
        return session

    async def resume(self, state: SandboxSessionState) -> SandboxSession:
        if not isinstance(state, PillDropsSandboxSessionState):
            raise TypeError("PillDropsSandboxClient.resume expects a PillDropsSandboxSessionState")
        state.assert_path_grants_rebound()
        reconnected = False
        try:
            sandbox = await asyncio.to_thread(Sandbox.connect, state.sandbox_id)
            if sandbox.status == "paused":
                await asyncio.to_thread(sandbox.resume)
            reconnected = True
        except APIError:
            envs = {**state.base_envs, **await state.manifest.environment.resolve()}
            sandbox = await asyncio.to_thread(
                Sandbox.create, state.template, env=envs or None, timeout=state.sandbox_timeout or 0
            )
            state.sandbox_id = sandbox.id
            state.workspace_root_ready = False
        inner = PillDropsSandboxSession(state=state, sandbox=sandbox)
        inner._set_start_state_preserved(reconnected, system=reconnected)
        return self._wrap_session(inner, instrumentation=self._instrumentation)

    def deserialize_session_state(self, payload: dict[str, object]) -> SandboxSessionState:
        return self._deserialize_session_state_payload(payload, PillDropsSandboxSessionState)
