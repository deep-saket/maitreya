from voice_agent.observability.state_diff import state_diff


def test_recursive_json_pointer_and_null_changes():
    result = state_diff(
        {"entities": {"city": "Delhi", "old": None}, "a/b": 1},
        {"entities": {"city": "Pune", "new": None}, "a/b": 2},
    )
    assert result["/entities/city"] == {
        "before": "Delhi",
        "after": "Pune",
        "operation": "modified",
    }
    assert result["/entities/old"]["operation"] == "removed"
    assert result["/entities/new"]["operation"] == "added"
    assert "/a~1b" in result


def test_unchanged_snapshots_have_no_mutations():
    assert state_diff({"state": {"version": 1}}, {"state": {"version": 1}}) == {}
