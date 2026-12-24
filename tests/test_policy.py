from void.security.policy import Action, PolicyBroker, Principal

OWNER = Principal(id="owner", device_id="desktop", is_owner=True)
OTHER = Principal(id="guest", device_id="phone", is_owner=False)


def test_owner_gets_phase1_conversation_grants() -> None:
    broker = PolicyBroker()
    for action in (Action.CONVERSATION_CREATE, Action.CONVERSATION_MESSAGE, Action.RUN_CANCEL):
        assert broker.decide(OWNER, action, "conversation:x").allowed


def test_tool_execute_granted_but_raw_file_write_denied() -> None:
    # Phase 3: the owner may execute allowlisted tools, but only behind an unexpired, exact-bound
    # approval enforced by the API (T17). A raw file-write action still does not exist.
    broker = PolicyBroker()
    assert broker.decide(OWNER, Action.TOOL_EXECUTE, "tool:exec").allowed
    assert not broker.decide(OTHER, Action.TOOL_EXECUTE, "tool:exec").allowed
    assert not broker.decide(OWNER, Action.FILE_WRITE, "workspace:notes.md").allowed


def test_missing_or_non_owner_principal_is_denied() -> None:
    broker = PolicyBroker()
    assert not broker.decide(None, Action.SYSTEM_READ, "health").allowed
    assert not broker.decide(OTHER, Action.CONVERSATION_READ, "conversation:x").allowed
