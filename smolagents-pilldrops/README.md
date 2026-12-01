# smolagents-pilldrops

[PillDrops](https://pilldrops.com) sandboxes for [smolagents](https://github.com/huggingface/smolagents).
A `CodeAgent`'s Python runs in a PillDrops cloud sandbox, and variables carry over between
steps the way they do in a notebook.

## Install

```bash
pip install smolagents-pilldrops
export PILLDROPS_API_KEY=sf_live_...   # from https://pilldrops.com/dashboard
```

## Use

```python
from smolagents import CodeAgent, LiteLLMModel

from smolagents_pilldrops import PillDropsExecutor

executor = PillDropsExecutor(additional_imports=["requests"])
try:
    agent = CodeAgent(
        tools=[],
        model=LiteLLMModel(model_id="anthropic/claude-opus-5-5"),
        executor=executor,
    )
    print(agent.run("How many of the first 40 Fibonacci numbers are even?"))
finally:
    executor.cleanup()   # deletes the sandbox
```

## Options

| Argument | Default | Meaning |
|---|---|---|
| `additional_imports` | `[]` | Packages to pip install in the sandbox |
| `template` | `code-interpreter` | Any [PillDrops template](https://pilldrops.com/templates) with `python3` |
| `timeout` | `300` | Seconds each code step may run |
| `sandbox` | none | Use an existing `pilldrops.Sandbox`; `cleanup()` then leaves it running |
| other keywords | | Passed to `Sandbox.create`, e.g. `timeout=1800` for the sandbox lifetime |

## How it works

The executor starts a small Python process in the sandbox (`kernel.py`, standard library
only) that keeps one namespace for the whole run. Each step's code is sent to it, and the reply
carries the printed output, the value of a trailing expression, or the error with its
traceback. `final_answer(...)` ends the run as with smolagents' other remote executors.

Images returned as a step's value are shown as their text form.

## License

MIT
