import { describe, expect, it } from "vitest";
import type { Event } from "./store";
import {
  activityElapsed,
  activityExplanation,
  sessionActivity,
} from "./activityEvents";

function event(sequence: number, changes: Partial<Event> = {}): Event {
  return {
    sequence,
    session_id: "conversation-a",
    trace_id: "trace",
    event_id: `event-${sequence}`,
    component_id: "voice-controller",
    event_type: "PAUSE_CANDIDATE",
    execution_status: "completed",
    monotonic_start: 10,
    monotonic_end: 10.25,
    state_diff: {},
    ...changes,
  };
}

describe("conversation activity", () => {
  it("isolates the selected conversation and bounds ordered history", () => {
    const records = Array.from({ length: 70 }, (_, index) => event(index + 1));
    records.push(event(100, { session_id: "conversation-b" }));
    records.push(event(101, { session_id: undefined }));
    records.reverse();
    const selected = sessionActivity(records, "conversation-a");
    expect(selected).toHaveLength(60);
    expect(selected[0].sequence).toBe(11);
    expect(selected.at(-1)?.sequence).toBe(70);
    expect(sessionActivity(records, "")).toEqual([]);
    expect(sessionActivity(records, "unrelated")).toEqual([]);
  });

  it("does not label a detected endpoint as a committed turn", () => {
    expect(
      activityExplanation(event(1, { event_type: "END_OF_TURN_DETECTED" }))
        .detail,
    ).toContain("does not save a semantic turn");
    expect(
      activityExplanation(event(2, { event_type: "TURN_COMMITTED" })).title,
    ).toBe("Understanding accepted");
  });

  it("keeps running, failed and finished response steps distinct", () => {
    const step = event(1, {
      component_id: "build_response_state",
      event_type: "BUILD_RESPONSE_STATE_COMPLETED",
    });
    expect(
      activityExplanation({ ...step, execution_status: "running" }).detail,
    ).toContain("outcome is not yet recorded");
    expect(activityExplanation(step).detail).toContain(
      "failure or cancellation",
    );
    expect(
      activityExplanation({ ...step, execution_status: "failed" }).title,
    ).toBe("Processing step failed");
  });

  it("uses observed monotonic times and does not invent unavailable timing", () => {
    expect(activityElapsed(event(2), event(1))).toBe("+250 ms");
    expect(
      activityElapsed(
        event(2, { execution_status: "running", monotonic_start: 10.1 }),
        event(1),
      ),
    ).toBe("+100 ms");
    expect(
      activityElapsed(event(2, { monotonic_end: Number.NaN }), event(1)),
    ).toBe("Time unavailable");
  });
});
