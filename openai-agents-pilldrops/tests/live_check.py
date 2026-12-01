"""Live check against a real PillDrops sandbox: python tests/live_check.py (needs PILLDROPS_API_KEY)."""
import asyncio
import io
from pathlib import Path

from agents import RunConfig, Runner
from agents.sandbox import SandboxAgent, SandboxRunConfig
from agents.sandbox.capabilities import Shell
from agents.sandbox.errors import WorkspaceReadNotFoundError
from agents.testing import ScriptedModel, assistant_message, function_call

from openai_agents_pilldrops import PillDropsSandboxClient, PillDropsSandboxClientOptions


async def main() -> None:
    client = PillDropsSandboxClient()

    model = ScriptedModel([
        [function_call("exec_command", {"cmd": "echo provider-ok > note.txt && cat note.txt && pwd"}, call_id="c1")],
        [assistant_message("done")],
    ])
    agent = SandboxAgent(name="live check", model=model, capabilities=[Shell()])
    result = await Runner.run(agent, "Run the command.", run_config=RunConfig(
        tracing_disabled=True, sandbox=SandboxRunConfig(client=client, options=PillDropsSandboxClientOptions())))
    outputs = " ".join(str(i.output) for i in result.new_items if i.type == "tool_call_output_item")
    assert "provider-ok" in outputs and "/workspace" in outputs, outputs
    print("runner: ok")

    session = await client.create(options=PillDropsSandboxClientOptions())
    await session.start()
    try:
        assert await session.running()
        blob = bytes(range(256)) * 40
        await session.write(Path("data/blob.bin"), io.BytesIO(blob))
        assert (await session.read(Path("data/blob.bin"))).read() == blob
        snapshot = (await session.persist_workspace()).read()
        await session.exec("rm", "-rf", "data", shell=False)
        await session.hydrate_workspace(io.BytesIO(snapshot))
        assert (await session.read(Path("data/blob.bin"))).read() == blob
        try:
            await session.read(Path("missing.txt"))
            raise AssertionError("expected WorkspaceReadNotFoundError")
        except WorkspaceReadNotFoundError:
            pass
        print(f"session: ok (snapshot {len(snapshot)} bytes)")
    finally:
        await session.shutdown()


asyncio.run(main())
