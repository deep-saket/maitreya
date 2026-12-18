"""Recursive JSON-pointer changes from actual immutable state snapshots."""


def state_diff(before: dict, after: dict, prefix: str = "") -> dict:
    changes = {}
    for key in sorted(before.keys() | after.keys()):
        path = prefix + "/" + str(key).replace("~", "~0").replace("/", "~1")
        if key not in before:
            changes[path] = {"operation": "added", "before": None, "after": after[key]}
        elif key not in after:
            changes[path] = {
                "operation": "removed",
                "before": before[key],
                "after": None,
            }
        elif isinstance(before[key], dict) and isinstance(after[key], dict):
            changes.update(state_diff(before[key], after[key], path))
        elif before[key] != after[key]:
            changes[path] = {
                "operation": "modified",
                "before": before[key],
                "after": after[key],
            }
    return changes
