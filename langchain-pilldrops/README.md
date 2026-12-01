# langchain-pilldrops

[PillDrops](https://pilldrops.com) sandbox integration for [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview).
The agent's shell commands and file tools run in a PillDrops cloud sandbox instead of on
your machine.

## Install

```bash
pip install langchain-pilldrops
export PILLDROPS_API_KEY=sf_live_...   # from https://pilldrops.com/dashboard
```

## Use

```python
from deepagents import create_deep_agent
from pilldrops import Sandbox

from langchain_pilldrops import PillDropsSandbox

sandbox = Sandbox.create(template="code-interpreter", timeout=1800)
try:
    agent = create_deep_agent(
        model="anthropic:claude-opus-5-5",
        backend=PillDropsSandbox(sandbox=sandbox),
    )
    result = agent.invoke({"messages": [{"role": "user", "content": "Write fib.py, run it for n=30 and tell me the result"}]})
    print(result["messages"][-1].content)
finally:
    sandbox.kill()
```

The backend on its own:

```python
backend = PillDropsSandbox(sandbox=sandbox, timeout=300)
print(backend.execute("python3 --version").output)
backend.upload_files([("/tmp/data.csv", b"a,b\n1,2\n")])
print(backend.download_files(["/tmp/data.csv"])[0].content)
```

## Notes

- Any template works: `code-interpreter` has Python with the data stack, `node` has Node.js,
  `browser` has Chromium. See [templates](https://pilldrops.com/templates).
- `timeout` is the default for each command, in seconds (30 minutes unless set). The sandbox's
  own lifetime is set on `Sandbox.create(timeout=...)`.
- Uploads and downloads work for any absolute path. A download is limited to about 7 MB; use
  `sandbox.download()` from the PillDrops SDK for larger files.

## License

MIT
