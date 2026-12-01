# PillDrops integrations

Packages that plug [PillDrops](https://pilldrops.com) cloud sandboxes into agent frameworks.

| Package | Framework | Install |
|---|---|---|
| [langchain-pilldrops](langchain-pilldrops/) | LangChain Deep Agents | `pip install langchain-pilldrops` |
| [openai-agents-pilldrops](openai-agents-pilldrops/) | OpenAI Agents SDK | `pip install openai-agents-pilldrops` |
| [smolagents-pilldrops](smolagents-pilldrops/) | smolagents `CodeAgent` | `pip install smolagents-pilldrops` |

Each package wraps the [PillDrops Python SDK](https://github.com/pilldrops-oss/pilldrops-python)
and needs `PILLDROPS_API_KEY` from the [dashboard](https://pilldrops.com/dashboard).

## Tests

```bash
cd langchain-pilldrops && pip install -e . pytest && pytest tests
cd openai-agents-pilldrops && pip install -e . pytest && pytest tests
cd smolagents-pilldrops && pip install -e . pytest && pytest tests
```

## License

[MIT](LICENSE)
