import { Background, Controls, ReactFlow } from "@xyflow/react";
import { Download, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { StateDiff } from "../StateDiff";
import { api, download } from "../api";
import { useStudio, type Event } from "../store";

import { Badge, Empty, ErrorBox, Json, useData } from "../ui";
export function Debugger() {
  const { trace, events: live } = useStudio();
  const traces = useData("/traces"),
    history = useData(trace ? `/traces/${trace}/events` : "/traces");
  const [graphId, setGraphId] = useState("understanding");
  const graph = useData(`/graphs/${graphId}`);
  const [graphWidth, setGraphWidth] = useState(26);
  const [inspectorWidth, setInspectorWidth] = useState(36);
  const [index, setIndex] = useState(0),
    [filter, setFilter] = useState(""),
    [paused, setPaused] = useState(false),
    [snapshot, setSnapshot] = useState<Event[]>([]),
    [playing, setPlaying] = useState(false),
    [checkpoints, setCheckpoints] = useState<any>(),
    [operationError, setOperationError] = useState<unknown>();
  const timeline = trace
    ? Array.isArray(history.data)
      ? history.data.filter((e: any) => e.event_type)
      : []
    : live;
  const combined = [
    ...timeline,
    ...live.filter(
      (e) =>
        e.trace_id === trace &&
        !timeline.some((t: Event) => t.event_id === e.event_id),
    ),
  ].sort((left, right) => left.sequence - right.sequence);
  const events = (paused ? snapshot : combined).filter((e) =>
    (e.component_id + " " + e.event_type)
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  const selected = events[Math.min(index, events.length - 1)];
  useEffect(() => {
    setIndex(0);
    setPaused(false);
    setPlaying(false);
    setSnapshot([]);
    setCheckpoints(undefined);
  }, [trace]);
  useEffect(() => {
    setIndex((value) => Math.min(value, Math.max(0, events.length - 1)));
  }, [events.length]);
  useEffect(() => {
    if (!playing) return;
    if (index >= events.length - 1) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => setIndex((value) => value + 1), 500);
    return () => clearTimeout(timer);
  }, [playing, events.length, index]);
  const nodes = (graph.data?.nodes ?? []).map((n: any, i: number) => {
    const event = [
      ...(paused ? snapshot : combined).filter(
        (event) => !selected || event.sequence <= selected.sequence,
      ),
    ]
      .reverse()
      .find((e) => e.graph_node_id === n.id);
    return {
      id: n.id,
      position: { x: 80, y: i * 110 },
      data: { label: n.label },
      className:
        event?.execution_status === "failed"
          ? "node-failed"
          : event?.execution_status === "completed"
            ? "node-complete"
            : "",
    };
  });
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">EVENTS / SPANS / STATE MUTATIONS</span>
          <h1>Execution debugger</h1>
          <p>
            Recorded events and live telemetry. Playback never reruns a model.
          </p>
        </div>
        <Badge>
          {useStudio((s) => s.connected)
            ? "Telemetry connected"
            : "Reconnecting"}
        </Badge>
      </div>
      <div className="toolbar">
        <label>
          Executable graph
          <select
            value={graphId}
            onChange={(event) => setGraphId(event.target.value)}
          >
            <option value="understanding">Module 1 understanding</option>
            <option value="orchestration">Module 2 tasks and response</option>
          </select>
        </label>
        <select
          aria-label="Select execution trace"
          value={trace}
          onChange={(e) => {
            useStudio.getState().selectTrace(e.target.value);
            setIndex(0);
          }}
        >
          <option value="">Select an execution</option>
          {traces.data?.map((t: any) => (
            <option key={t.id} value={t.id}>
              {t.request_id.slice(0, 12)} · {t.status}
            </option>
          ))}
        </select>
        <input
          aria-label="Filter events"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Filter component or event…"
        />
        <button
          onClick={() => {
            setSnapshot(combined);
            setPaused(!paused);
          }}
        >
          {paused ? "Resume visualization" : "Pause visualization"}
        </button>
        <button
          disabled={!events.length}
          onClick={() => setIndex((i) => Math.max(0, i - 1))}
        >
          Previous
        </button>
        <button
          disabled={!events.length}
          onClick={() => setIndex((i) => Math.min(events.length - 1, i + 1))}
        >
          Next
        </button>
        <button
          disabled={!events.length}
          onClick={() => {
            setIndex(0);
            setPlaying(!playing);
          }}
        >
          <Play size={12} />
          Recorded playback
        </button>
        <button
          disabled={!trace}
          onClick={async () =>
            download(await api(`/traces/${trace}/export`), "trace.json")
          }
        >
          <Download size={12} />
          Export redacted trace
        </button>
      </div>
      <ErrorBox error={operationError || history.error || graph.error} />
      <div className="toolbar">
        <button
          disabled={
            !events.some((event) => event.execution_status === "failed")
          }
          onClick={() =>
            setIndex(
              events.findIndex((event) => event.execution_status === "failed"),
            )
          }
        >
          Jump to first failure
        </button>
        <button
          disabled={
            !events.some((event) => event.event_type === "TURN_COMMITTED")
          }
          onClick={() =>
            setIndex(
              events.findIndex(
                (event) => event.event_type === "TURN_COMMITTED",
              ),
            )
          }
        >
          Jump to commitment
        </button>
        <button
          disabled={!trace}
          onClick={async () => {
            try {
              setCheckpoints(await api(`/traces/${trace}/checkpoints`));
              setOperationError(null);
            } catch (failure) {
              setOperationError(failure);
            }
          }}
        >
          Inspect checkpoint history
        </button>
      </div>
      {checkpoints && (
        <Json title="Actual LangGraph checkpoint history" value={checkpoints} />
      )}
      <div className="toolbar panel-controls">
        <label>
          Graph width
          <input
            aria-label="Graph pane width"
            type="range"
            min="18"
            max="40"
            value={graphWidth}
            onChange={(event) => setGraphWidth(Number(event.target.value))}
          />
        </label>
        <label>
          Inspector width
          <input
            aria-label="Inspector pane width"
            type="range"
            min="25"
            max="42"
            value={inspectorWidth}
            onChange={(event) => setInspectorWidth(Number(event.target.value))}
          />
        </label>
        {selected && (
          <label>
            Node invocation
            <select
              aria-label="Node invocation"
              value={selected.span_id}
              onChange={(event) => {
                const at = events.findIndex(
                  (value) =>
                    value.span_id === event.target.value &&
                    value.execution_status !== "running",
                );
                setIndex(
                  at >= 0
                    ? at
                    : events.findIndex(
                        (value) => value.span_id === event.target.value,
                      ),
                );
              }}
            >
              {Array.from(
                new Set(
                  events
                    .filter(
                      (event) => event.component_id === selected.component_id,
                    )
                    .map((event) => event.span_id),
                ),
              ).map((span, i) => (
                <option key={String(span)} value={String(span)}>
                  {selected.component_id} · invocation {i + 1}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div
        className="debug-layout"
        style={{
          gridTemplateColumns: `${graphWidth}% ${100 - graphWidth - inspectorWidth}% ${inspectorWidth}%`,
        }}
      >
        <div className="graph">
          <ReactFlow
            nodes={nodes}
            edges={(graph.data?.edges ?? []).map((e: any, i: number) => ({
              ...e,
              id: String(i),
            }))}
            fitView
            colorMode="dark"
            onNodeClick={(_, n) => {
              const idx = events.findIndex((e) => e.component_id === n.id);
              if (idx >= 0) setIndex(idx);
            }}
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
        <div className="timeline">
          <header>
            <h2>Event timeline</h2>
            <Badge>{events.length} events</Badge>
          </header>
          {events.length ? (
            events.map((e, i) => (
              <button
                key={e.event_id}
                className={"event " + (i === index ? "selected" : "")}
                onClick={() => setIndex(i)}
              >
                <span className="mono">
                  +
                  {(
                    ((e.execution_status === "running"
                      ? e.monotonic_start
                      : e.monotonic_end) -
                      events[0].monotonic_start) *
                    1000
                  ).toFixed(0)}{" "}
                  ms
                </span>
                <strong>{e.event_type}</strong>
                <small>
                  {e.component_id} · v{e.state_version_before} → v
                  {e.state_version_after}
                </small>
                <Badge>{e.execution_status}</Badge>
              </button>
            ))
          ) : (
            <Empty title="No trace selected">
              Execute a turn, then inspect its real events.
            </Empty>
          )}
        </div>
        <aside className="inspector">
          <span className="eyebrow">INVOCATION INSPECTOR</span>
          {selected ? (
            <>
              <h3>{selected.component_id}</h3>
              <StateDiff value={selected.state_diff} />
              <Json value={selected.state_before} title="State before" />
              <Json value={selected.state_after} title="State after" />
              <Json value={selected} title="Event envelope" />
            </>
          ) : (
            <Empty title="Select an event" />
          )}
        </aside>
      </div>
    </>
  );
}
