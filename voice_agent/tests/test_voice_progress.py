from voice_agent.voice_progress import ProgressQueue


def test_priority_recency_dedupe_and_one_choice_per_gap():
    queue = ProgressQueue()
    assert queue.offer("a", 1, "started", "Checking the date.", 0)
    assert queue.offer("b", 1, "result", "The train leaves at six.", 1)
    assert queue.offer("c", 1, "completed", "The hotel search is complete.", 1)
    assert not queue.offer("c", 1, "result", "  The hotel search is complete. ", 2)
    assert queue.take(1, 1, 2).key == "c"
    assert queue.take(1, 1, 2) is None
    assert queue.take(1, 2, 2).key == "b"
    assert queue.take(1, 3, 2).key == "a"


def test_stable_task_key_replaces_lower_phase_and_blocks_regressions():
    queue = ProgressQueue()
    assert queue.offer("task", 2, "started", "Checking.", 0)
    assert queue.offer("task", 2, "partial", "I found two matches.", 1)
    assert queue.offer("task", 2, "result", "I found three matches.", 2)
    assert queue.take(2, 0, 2).text == "I found three matches."
    assert not queue.offer("task", 2, "partial", "I found two matches.", 3)
    assert not queue.offer("task", 2, "started", "Starting again.", 3)
    assert queue.take(2, 1, 3) is None


def test_expiry_and_revision_change_invalidate_pending():
    queue = ProgressQueue(ttl=2)
    assert queue.offer("task", 1, "partial", "One match.", 0)
    assert queue.take(1, 1, 2) is None
    assert queue.offer("second", 1, "result", "Done.", 3)
    assert queue.take(2, 1, 3) is None
    assert not queue.offer("second", 1, "result", "Stale.", 3)
    assert queue.offer("filler", 2, "filler", "Sure.", 3)
    assert queue.take(2, 1, 3).kind == "filler"


def test_capacity_protects_high_priority_and_clear_resets_call():
    queue = ProgressQueue(capacity=1)
    assert queue.offer("one", 1, "result", "Found it.", 0)
    assert not queue.offer("filler", 1, "filler", "Sure.", 1)
    assert queue.take(1, 0, 1).key == "one"


def test_discard_observations_cover_eviction_expiry_and_revision_reset():
    discarded = []
    queue = ProgressQueue(
        ttl=1,
        capacity=1,
        on_discard=lambda candidate, reason: discarded.append((candidate.text, reason)),
    )
    assert queue.offer("old", 1, "filler", "Sure.", 0)
    assert queue.offer(
        "new", 1, "answer_prefix", "LoRA means Low-Rank Adaptation.", 0.1
    )
    assert queue.take(1, 0, 2) is None
    assert queue.offer("next", 2, "partial", "A new interpretation.", 3)
    queue.clear()
    assert [text for text, _ in discarded] == [
        "Sure.",
        "LoRA means Low-Rank Adaptation.",
        "A new interpretation.",
    ]
    assert "capacity" in discarded[0][1]
    assert "expired" in discarded[1][1]
    assert "changed" in discarded[2][1]


def test_new_chunk_can_replace_a_prefix_with_a_lower_priority_acknowledgment():
    queue = ProgressQueue()
    assert queue.offer("early-response", 1, "answer_prefix", "An old explanation.", 0)
    queue.supersede("early-response")
    assert queue.take(1, 0, 0.1) is None
    assert queue.offer("early-response", 1, "filler", "I see.", 0.2)
    assert queue.take(1, 0, 0.3).text == "I see."
    queue.clear()
    assert queue.offer("one", 1, "result", "Found it.", 1)
    assert queue.take(1, 0, 1).key == "one"
