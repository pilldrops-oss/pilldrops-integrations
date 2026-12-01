"""Options and session state register with the SDK and survive a serialization round trip."""
import uuid

from agents.sandbox.manifest import Manifest
from agents.sandbox.session import BaseSandboxClientOptions
from agents.sandbox.snapshot import resolve_snapshot

from openai_agents_pilldrops import PillDropsSandboxClient, PillDropsSandboxClientOptions, PillDropsSandboxSessionState


def test_options_parse_from_a_dict():
    opts = BaseSandboxClientOptions.parse({"type": "pilldrops", "template": "node", "pause_on_exit": True})
    assert isinstance(opts, PillDropsSandboxClientOptions)
    assert (opts.template, opts.pause_on_exit) == ("node", True)


def test_state_round_trips_through_the_client():
    session_id = uuid.uuid4()
    state = PillDropsSandboxSessionState(
        session_id=session_id, manifest=Manifest(), snapshot=resolve_snapshot(None, str(session_id)), sandbox_id="sb-1",
        template="node", sandbox_timeout=600, base_envs={"A": "1"}, pause_on_exit=True,
    )
    back = PillDropsSandboxClient().deserialize_session_state(state.model_dump(mode="json"))
    assert isinstance(back, PillDropsSandboxSessionState)
    assert (back.sandbox_id, back.template, back.sandbox_timeout, back.base_envs, back.pause_on_exit) == (
        "sb-1", "node", 600, {"A": "1"}, True)
