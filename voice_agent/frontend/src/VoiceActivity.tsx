import { useState } from "react";
import { StateDiff } from "./StateDiff";
import { useStudio, type Event } from "./store";
import { Badge, Empty, Json, Panel } from "./ui";
import {
  activityElapsed,
  activityExplanation,
  sessionActivity,
} from "./activityEvents";

type Mutation = { operation: string; before: unknown; after: unknown };

function mutations(event: Event): Record<string, Mutation> {
  const result: Record<string, Mutation> = {};
  for (const [path, change] of Object.entries(event.state_diff)) {
    if (
      change !== null &&
      typeof change === "object" &&
      "operation" in change &&
      typeof change.operation === "string"
    ) {
      result[path] = {
        operation: change.operation,
        before: "before" in change ? change.before : undefined,
        after: "after" in change ? change.after : undefined,
      };
    }
  }
  return result;
}

export function VoiceActivity({ session }: { session: string }) {
  const live = useStudio((state) => state.events);
  const connected = useStudio((state) => state.connected);
  const [frozen, setFrozen] = useState<{
    session: string;
    events: Event[];
  } | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const paused = frozen?.session === session;
  const events = paused ? frozen.events : sessionActivity(live, session);
  const selected =
    events.find((event) => event.event_id === selectedId) ?? events.at(-1);
  return (
    <Panel
      title="Live activity"
      action={
        <div className="row">
          <Badge>
            {connected ? "Telemetry connected" : "Telemetry disconnected"}
          </Badge>
          <button
            disabled={!session}
            onClick={() =>
              setFrozen(paused ? null : { session, events: [...events] })
            }
          >
            {paused ? "Resume activity display" : "Pause activity display"}
          </button>
        </div>
      }
    >
      <p className="caption padded">
        Actual events for this conversation, newest first, most recent 60. Times
        are relative to the first event shown. Telemetry connection does not
        establish model availability.{" "}
        {paused && "Display paused; the agent keeps running."}
      </p>
      {events.length ? (
        <div className="grid two">
          <div
            className="timeline"
            role="log"
            aria-label="Conversation activity events"
            aria-live={paused ? "off" : "polite"}
            style={{ maxHeight: "32rem", overflowY: "auto" }}
          >
            {[...events].reverse().map((event) => {
              const explanation = activityExplanation(event);
              return (
                <button
                  key={event.event_id}
                  className={
                    "event " +
                    (selected?.event_id === event.event_id ? "selected" : "")
                  }
                  aria-pressed={selected?.event_id === event.event_id}
                  onClick={() => setSelectedId(event.event_id)}
                >
                  <span className="mono">
                    {activityElapsed(event, events[0])}
                  </span>
                  <strong>{explanation.title}</strong>
                  <small>{explanation.detail}</small>
                  <small className="mono">{event.event_type}</small>
                  <Badge>{event.execution_status}</Badge>
                </button>
              );
            })}
          </div>
          {selected && (
            <aside
              className="inspector"
              style={{ maxHeight: "32rem", overflowY: "auto" }}
            >
              <h3>{activityExplanation(selected).title}</h3>
              <p className="caption">
                {selected.wall_clock_timestamp ?? "Timestamp unavailable"} ·
                revision {selected.turn_revision ?? "unavailable"}
              </p>
              <StateDiff value={mutations(selected)} />
              <Json value={selected.state_before} title="State before" />
              <Json value={selected.state_after} title="State after" />
              <details className="json">
                <summary>Event metadata</summary>
                <Json value={selected} title="Recorded event" />
              </details>
            </aside>
          )}
        </div>
      ) : (
        <Empty title="Waiting for conversation events">
          {!session
            ? "Start a conversation to see its microphone and processing events here."
            : connected
              ? "No events for this conversation have arrived on the live telemetry connection yet."
              : "Telemetry is disconnected. Events will appear after it reconnects."}
        </Empty>
      )}
    </Panel>
  );
}
