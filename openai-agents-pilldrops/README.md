# openai-agents-pilldrops

[PillDrops](https://pilldrops.com) sandboxes for the
[OpenAI Agents SDK](https://openai.github.io/openai-agents-python/sandbox/). A `SandboxAgent`'s
shell and file tools run in a PillDrops cloud sandbox.

## Install

```bash
pip install openai-agents-pilldrops
export PILLDROPS_API_KEY=sf_live_...   # from https://pilldrops.com/dashboard
```

## Use

```python
import asyncio

from agents import RunConfig, Runner
from agents.sandbox import SandboxAgent, SandboxRunConfig

from openai_agents_pilldrops import PillDropsSandboxClient, PillDropsSandboxClientOptions


async def main():
    agent = SandboxAgent(name="Analyst", instructions="Use the sandbox tools.")
    result = await Runner.run(
        agent,
        "Create primes.py that prints the primes below 50, run it, and tell me how many there are.",
        run_config=RunConfig(sandbox=SandboxRunConfig(
            client=PillDropsSandboxClient(),
            options=PillDropsSandboxClientOptions(template="code-interpreter"),
        )),
    )
    print(result.final_output)


asyncio.run(main())
```

The runner creates the sandbox, puts the agent's workspace in `/workspace`, and deletes the
sandbox when the run ends.

With a model other than OpenAI's (for example Claude through `LitellmModel`), pass
`capabilities=[Shell()]` from `agents.sandbox.capabilities`. The default set includes
`apply_patch`, which only OpenAI's Responses API supports.

## Options

| Option | Default | Meaning |
|---|---|---|
| `template` | `code-interpreter` | Any [PillDrops template](https://pilldrops.com/templates), e.g. `node` or `browser` |
| `timeout` | server default | Sandbox lifetime in seconds |
| `envs` | none | Environment variables for every command |
| `pause_on_exit` | `False` | Pause instead of delete at the end, so a saved run state can resume in the same sandbox |

## Supported

- Commands, file reads and writes, workspace snapshots (tar) and restore, and resume: it
  reconnects to the same sandbox when it still exists, or starts a new one.
- Not supported, and rejected with an error: PTY sessions, commands as another user, manifest
  mounts and exposed ports.

## Tests

```bash
pip install -e . pytest && pytest tests            # options and state serialization
python tests/live_check.py                          # a real sandbox; needs PILLDROPS_API_KEY
```

## License

MIT
