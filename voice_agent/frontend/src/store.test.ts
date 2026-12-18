import { describe, expect, it } from "vitest";
import { applyEvent, useStudio, type Event } from "./store";
const event = (seq: number, id = String(seq)) =>
  ({ sequence: seq, event_id: id, trace_id: "trace" }) as Event;
describe("authoritative telemetry ordering", () => {
  it("rejects duplicate and stale updates", () => {
    const state = applyEvent([], event(2), 0);
    expect(applyEvent(state.events, event(2), state.sequence)).toEqual(state);
    expect(applyEvent(state.events, event(1), state.sequence)).toEqual(state);
  });
  it("deduplicates event identity after reconnect", () => {
    expect(
      applyEvent([event(2, "same")], event(3, "same"), 2).events,
    ).toHaveLength(1);
  });
  it("bounds live event history", () => {
    let state: { events: Event[]; sequence: number } = {
      events: [],
      sequence: 0,
    };
    for (let i = 1; i <= 1200; i++)
      state = applyEvent(state.events, event(i), state.sequence);
    expect(state.events.length).toBe(1000);
    expect(state.sequence).toBe(1200);
  });
});

it("resets ordered telemetry on an authoritative new-database snapshot", () => {
  useStudio.getState().ingest(event(99));
  useStudio.getState().resetTelemetry();
  expect(useStudio.getState().sequence).toBe(0);
  expect(useStudio.getState().events).toHaveLength(0);
  useStudio.getState().ingest(event(1));
  expect(useStudio.getState().sequence).toBe(1);
});
