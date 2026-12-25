import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioLines, CalendarDays, ChevronDown, Trash2 } from "lucide-react";
import { api } from "./api";
import { clearDeletedCallCaches } from "./callHistoryCache";
import { useStudio } from "./store";
import { ErrorBox, Json } from "./ui";
import "./callHistory.css";

export type CallSummary = {
  id: string;
  started_at: string;
  ended_at?: string | null;
  status: string;
  duration_ms: number;
  has_audio: boolean;
};

export type CallStep = {
  kind: string;
  module_id?: string | null;
  label: string;
  at_ms?: number | null;
  duration_ms?: number | null;
  timing_start_ms?: number | null;
  clip_url?: string | null;
  proposal?: {
    operation?: string;
    objective?: string | null;
    acknowledgment?: string | null;
    heard_fragment?: string | null;
    classification?: string | null;
  } | null;
  draft?: { objective?: string | null } | null;
  decision?: string | null;
  state?: unknown;
};

type CallTurn = {
  number: number;
  status: string;
  objectives: string[];
  reply?: string | null;
  reply_source?: {
    type?: string | null;
    model?: string | null;
    prompt?: string | null;
    task_count?: number | null;
  } | null;
  final_state?: unknown;
  steps: CallStep[];
};
type CallDetail = CallSummary & { turns: CallTurn[] };
export type DeleteScope =
  | { ids: string[] }
  | { from: string; to: string }
  | { all: true };

export function dateScope(start: string, end: string): DeleteScope {
  if (!start || !end || start > end)
    throw new Error("Choose an end date on or after the start date.");
  const from = new Date(start + "T00:00:00");
  const through = new Date(end + "T00:00:00");
  if (!Number.isFinite(+from) || !Number.isFinite(+through))
    throw new Error("Choose valid calendar dates.");
  through.setDate(through.getDate() + 1);
  return { from: from.toISOString(), to: through.toISOString() };
}

function duration(ms?: number | null): string {
  const seconds = Math.max(0, Math.floor((ms ?? 0) / 1000));
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function date(value: string) {
  const parsed = new Date(value);
  return Number.isFinite(+parsed)
    ? parsed.toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : value;
}

type StepDisplayState = {
  schedule_delay_ms?: number;
  playback_status?: "completed" | "interrupted";
  played_ms?: number;
  queued_ms?: number;
  fully_rendered_text?: string;
  snapshot_input_start_ms?: number;
  snapshot_input_end_ms?: number;
  snapshot_input_mode?: string;
  previous_processed_ms?: number;
  text?: string;
  progress_kind?: string;
  audio_kind?: string;
  audio_boundary_ms?: number;
  audio_start_ms?: number;
  audio_end_ms?: number;
  model_output?: unknown;
  action_classification?: string;
  capability_id?: string;
  tasks?: unknown[];
  chunk_id?: string;
  draft_id?: string;
  decision?: string;
  reason?: string;
  context_snapshot?: unknown;
  speech_candidate?: {
    kind: string;
    text?: string | null;
    basis?: string;
    source_task_ids?: string[];
  };
};

function stepState(step: CallStep): StepDisplayState {
  return step.state && typeof step.state === "object"
    ? (step.state as StepDisplayState)
    : {};
}

export function stepAction(step: CallStep): "delegated" | "suggested" | null {
  const state = stepState(step);
  if (
    step.kind.startsWith("VOICE_HANDOFF_") ||
    (step.kind === "DISPATCH_HANDLER_COMPLETED" && !!state.tasks?.length)
  ) {
    return "delegated";
  }
  return state.action_classification === "action" ||
    step.proposal?.classification === "action"
    ? "suggested"
    : null;
}

function Step({ step }: { step: CallStep }) {
  const action = stepAction(step);
  const filler = step.proposal?.acknowledgment;
  const progress =
    step.kind === "VOICE_PROGRESS_QUEUED"
      ? "queued"
      : ["VOICE_PROGRESS_AUDIO_STARTED", "VOICE_ACK_AUDIO_STARTED"].includes(
            step.kind,
          )
        ? "audio started"
        : null;
  const state = stepState(step);
  const responseStep =
    step.module_id === "module-3" ||
    step.kind === "VOICE_RESPONSE_CONTEXT" ||
    step.kind.startsWith("VOICE_EARLY_SPEECH_");
  const candidate = state.speech_candidate;
  const proposal = step.kind === "VOICE_DRAFT_PROPOSAL" || !!step.proposal;
  const final = step.kind === "INFER_COMPLETED";
  const rawModelOutput = state.model_output;
  const otherState = Object.fromEntries(
    Object.entries(state).filter(
      ([name]) => name !== "model_output" && name !== "context_snapshot",
    ),
  );
  const clip = step.clip_url;
  return (
    <li
      className={`call-step ${action ? "action" : filler ? "filler" : "plain"}`}
    >
      <div className="call-step-label">
        {typeof step.at_ms === "number" && (
          <time>{(step.at_ms / 1000).toFixed(2)}s</time>
        )}
        <strong>{step.label || step.kind.replaceAll("_", " ")}</strong>
        {proposal && <span className="call-tag">Partial suggestion</span>}
        {responseStep && <span className="call-tag">Module 3 · Response</span>}
        {final && <span className="call-tag">Final understanding</span>}
        {progress && <span className="call-tag">Progress · {progress}</span>}
        {(state.progress_kind === "answer_prefix" ||
          state.audio_kind === "answer_prefix") && (
          <span className="call-tag">Answer prefix</span>
        )}
        {action && (
          <span className="call-tag action">
            {action === "suggested" ? "Action suggested" : "Tool activity"}
          </span>
        )}
        {filler && <span className="call-tag filler">Filler suggested</span>}
      </div>
      {responseStep && state.chunk_id && (
        <p className="caption">
          Speech chunk: <code>{state.chunk_id}</code>
        </p>
      )}
      {candidate && (
        <div aria-label="Early speech proposal">
          <p>
            <strong>Proposed speech:</strong>{" "}
            {candidate.kind.replaceAll("_", " ")}
            {candidate.text && <> · {candidate.text}</>}
          </p>
          {candidate.basis && (
            <p className="caption">
              Basis: {candidate.basis.replaceAll("_", " ")}
              {candidate.source_task_ids?.length
                ? ` · Source tasks: ${candidate.source_task_ids.join(", ")}`
                : ""}
            </p>
          )}
        </div>
      )}
      {responseStep && (state.decision || step.decision || state.reason) && (
        <p aria-label="Early speech decision">
          <strong>Decision:</strong>{" "}
          {state.decision || step.decision || "discarded"}
          {state.reason && <> · {state.reason}</>}
        </p>
      )}
      {responseStep && state.text && !candidate?.text && (
        <p>
          <strong>Selected line:</strong> {state.text}
        </p>
      )}
      {state.context_snapshot != null && (
        <details className="call-raw" aria-label="Chunk response context">
          <summary>Chunk response context</summary>
          <Json value={state.context_snapshot} title="Chunk response context" />
        </details>
      )}
      {step.kind === "VOICE_BROWSER_AUDIO_SCHEDULED" &&
        typeof state.schedule_delay_ms === "number" && (
          <p className="caption">
            Browser scheduled playback {state.schedule_delay_ms} ms after
            receiving this audio stream. This is not measured speaker output.
          </p>
        )}
      {step.kind === "VOICE_BROWSER_PLAYBACK_PROGRESS" && (
        <p className="caption">
          {state.playback_status === "completed" ? "Completed" : "Interrupted"}:{" "}
          {String(state.played_ms)} ms rendered by the browser audio clock,{" "}
          {String(state.queued_ms)} ms of queued audio not played. This is not a
          measurement of what you heard.
        </p>
      )}
      {typeof state.snapshot_input_start_ms === "number" &&
        typeof state.snapshot_input_end_ms === "number" && (
          <p className="caption">
            Model input: {(state.snapshot_input_start_ms / 1000).toFixed(2)}s to{" "}
            {(state.snapshot_input_end_ms / 1000).toFixed(2)}s
            {state.snapshot_input_mode && (
              <> · {state.snapshot_input_mode.replaceAll("_", " ")}</>
            )}
            {typeof state.previous_processed_ms === "number" && (
              <>
                {" "}
                · Previous boundary:{" "}
                {(state.previous_processed_ms / 1000).toFixed(2)}s
              </>
            )}
          </p>
        )}
      {typeof state.audio_boundary_ms === "number" && (
        <p className="caption">
          Buffered input: {(state.audio_boundary_ms / 1000).toFixed(2)}s
        </p>
      )}
      {clip && (
        <div className="call-clip">
          <span>Audio for this step</span>
          {typeof state.audio_start_ms === "number" &&
            typeof state.audio_end_ms === "number" && (
              <span className="caption">
                {(state.audio_start_ms / 1000).toFixed(2)}s to{" "}
                {(state.audio_end_ms / 1000).toFixed(2)}s in this call
              </span>
            )}
          <audio
            aria-label="Audio for this step"
            controls
            preload="none"
            src={clip}
          />
        </div>
      )}
      {!clip && (proposal || final) && (
        <p className="caption">
          No exact audio clip is available for this step.
        </p>
      )}
      {progress && state.text && (
        <p>
          <strong>
            {progress === "queued" ? "Queued line:" : "Line sent for playback:"}
          </strong>{" "}
          {state.text}
        </p>
      )}
      {step.proposal?.objective && <p>{step.proposal.objective}</p>}
      {filler && (
        <p>
          <strong>Proposed acknowledgment:</strong> {filler}
        </p>
      )}
      {state.capability_id && action && (
        <p>
          <code>{state.capability_id}</code>
        </p>
      )}
      {step.proposal && (
        <p className="caption">
          Model proposed{" "}
          <code>{step.proposal.operation ?? "a draft change"}</code>
          {step.decision && (
            <>
              {" "}
              · App applied <code>{step.decision}</code>
            </>
          )}
          {step.draft?.objective && <> · Kept: {step.draft.objective}</>}
        </p>
      )}
      {(step.proposal ||
        rawModelOutput != null ||
        Object.keys(otherState).length > 0) && (
        <details className="call-raw">
          <summary>Model output and step details</summary>
          {step.proposal && (
            <Json value={step.proposal} title="Model proposal" />
          )}
          {rawModelOutput != null &&
            (typeof rawModelOutput === "string" ? (
              <pre aria-label="Final model output">{rawModelOutput}</pre>
            ) : (
              <Json value={rawModelOutput} title="Final model output" />
            ))}
          {Object.keys(otherState).length > 0 && (
            <Json value={otherState} title="Context and state" />
          )}
        </details>
      )}
    </li>
  );
}

function Reply({ turn }: { turn: CallTurn }) {
  if (!turn.reply) return null;
  const source = turn.reply_source;
  return (
    <div className="call-chat-reply">
      <strong>Maitreya’s reply</strong>
      <p>{turn.reply}</p>
      {source ? (
        <dl className="call-reply-source" aria-label="Reply provenance">
          {source.type && (
            <>
              <dt>Type</dt>
              <dd>{source.type.replaceAll("_", " ")}</dd>
            </>
          )}
          {source.model && (
            <>
              <dt>Model</dt>
              <dd>{source.model}</dd>
            </>
          )}
          {source.prompt && (
            <>
              <dt>Prompt</dt>
              <dd>{source.prompt}</dd>
            </>
          )}
          {typeof source.task_count === "number" && (
            <>
              <dt>Supporting tasks</dt>
              <dd>{source.task_count}</dd>
            </>
          )}
        </dl>
      ) : (
        <p className="caption">Reply provenance was not recorded.</p>
      )}
    </div>
  );
}

const semanticFields = [
  ["entities", "Entities"],
  ["parameters", "Parameters"],
  ["constraints", "Constraints"],
  ["dependencies", "Dependencies"],
] as const;

function present(value: unknown): boolean {
  if (value == null) return false;
  if (typeof value === "string") return !!value.trim();
  if (typeof value === "object") return Object.values(value).some(present);
  return true;
}

function describe(value: unknown): string {
  if (Array.isArray(value))
    return value.filter(present).map(describe).join("; ");
  if (value != null && typeof value === "object") {
    return Object.entries(value)
      .filter(([, item]) => present(item))
      .map(([key, item]) => `${key.replaceAll("_", " ")}: ${describe(item)}`)
      .join("; ");
  }
  return String(value);
}

function SemanticDetails({ value }: { value: unknown }) {
  if (!value || typeof value !== "object") return null;
  const state = value as Record<string, unknown>;
  const fields = semanticFields.filter(([name]) => present(state[name]));
  return fields.length ? (
    <dl className="call-semantic-fields">
      {fields.map(([name, label]) => (
        <div key={name}>
          <dt>{label}</dt>
          <dd>{describe(state[name])}</dd>
        </div>
      ))}
    </dl>
  ) : null;
}

const timingLabel = (step: CallStep) =>
  step.kind === "VOICE_BROWSER_AUDIO_SCHEDULED"
    ? "Browser scheduled audio"
    : step.label;

function TurnTiming({ steps }: { steps: CallStep[] }) {
  const measured = steps
    .filter(
      (step) =>
        (typeof step.duration_ms === "number" &&
          typeof step.timing_start_ms === "number") ||
        /FIRST_AUDIO|VOICE_BROWSER_AUDIO_SCHEDULED/.test(step.kind),
    )
    .sort(
      (a, b) =>
        (a.timing_start_ms ?? a.at_ms ?? 0) -
        (b.timing_start_ms ?? b.at_ms ?? 0),
    );
  if (!measured.length) return null;
  return (
    <section className="call-steps" aria-label="Turn timing">
      <h5>Turn timing</h5>
      <p className="caption">
        Offsets are from call start. Overlapping steps run in parallel; adding
        their durations would overcount.
      </p>
      <table className="call-timing">
        <thead>
          <tr>
            <th>Step</th>
            <th>Start</th>
            <th>Finish</th>
            <th>Duration</th>
          </tr>
        </thead>
        <tbody>
          {measured.map((step, index) => {
            const overlap =
              typeof step.duration_ms === "number" &&
              measured.some(
                (earlier, i) =>
                  i < index &&
                  typeof earlier.duration_ms === "number" &&
                  typeof earlier.at_ms === "number" &&
                  typeof step.timing_start_ms === "number" &&
                  earlier.at_ms > step.timing_start_ms,
              );
            const offset = (ms?: number | null) =>
              typeof ms === "number" ? (ms / 1000).toFixed(2) + "s" : "—";
            return (
              <tr key={index}>
                <td>
                  {timingLabel(step)}
                  {overlap && (
                    <>
                      {" "}
                      <span className="caption">(overlaps)</span>
                    </>
                  )}
                </td>
                <td>{offset(step.timing_start_ms)}</td>
                <td>{offset(step.at_ms)}</td>
                <td>
                  {typeof step.duration_ms === "number"
                    ? Math.round(step.duration_ms) + " ms"
                    : "Milestone"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function TurnInspector({ turn }: { turn: CallTurn }) {
  const objectives = turn.objectives ?? [];
  const steps = turn.steps ?? [];
  return (
    <>
      <div className="call-inspector-title">
        <h4>Turn {turn.number} details</h4>
        <span className="call-tag">{turn.status.replaceAll("_", " ")}</span>
      </div>
      <section
        aria-label={`Turn ${turn.number} outcome`}
        className="call-outcome"
      >
        <h5>Final understanding</h5>
        {objectives.length ? (
          <ul>
            {objectives.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        ) : (
          <p className="caption">
            No final objective was recorded for this turn.
          </p>
        )}
        {objectives.length > 0 && (
          <p className="caption">
            Objectives summarize the request; they aren’t a transcript.
          </p>
        )}
        <SemanticDetails value={turn.final_state} />
        {turn.final_state != null && (
          <details className="call-raw">
            <summary>Final turn state</summary>
            <Json value={turn.final_state} title="Committed state" />
          </details>
        )}
      </section>
      <Reply turn={turn} />
      <TurnTiming steps={steps} />
      <section className="call-steps" aria-label="Processing steps">
        <h5>
          Processing steps <span className="caption">({steps.length})</span>
        </h5>
        {steps.length ? (
          <>
            <p className="caption call-step-note">
              Times are relative to the start of the call.
            </p>
            <ol>
              {steps.map((step, i) => (
                <Step key={i} step={step} />
              ))}
            </ol>
          </>
        ) : (
          <p className="caption">No processing steps were recorded.</p>
        )}
      </section>
    </>
  );
}

function TurnWorkspace({ turns }: { turns: CallTurn[] }) {
  const [selected, setSelected] = useState<number | null>(null);
  const turn = turns.find((item) => item.number === selected);
  if (!turns.length)
    return <p className="call-empty">No turns recorded yet.</p>;

  return (
    <div className="call-turn-workspace">
      <div
        className="call-turns"
        role="region"
        aria-label="Call turns"
        tabIndex={0}
      >
        <h4>Turns</h4>
        <ol>
          {turns.map((item) => (
            <li key={item.number}>
              <button
                className="call-turn"
                aria-label={`Turn ${item.number}`}
                aria-pressed={item.number === selected}
                onClick={() => setSelected(item.number)}
              >
                <span className="call-turn-heading">
                  <strong>Turn {item.number}</strong>
                  <span className="call-tag">
                    {item.status.replaceAll("_", " ")}
                  </span>
                </span>
                {item.objectives?.[0] && (
                  <span className="call-turn-preview">
                    <strong>Understood:</strong> {item.objectives[0]}
                  </span>
                )}
                {item.reply && (
                  <span className="call-turn-preview">
                    <strong>Maitreya:</strong> {item.reply}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ol>
      </div>
      <aside
        key={turn?.number ?? "empty"}
        className="call-turn-inspector"
        aria-label="Turn inspector"
        tabIndex={0}
      >
        {turn ? (
          <TurnInspector turn={turn} />
        ) : (
          <p className="call-empty">
            Choose a turn to see what Maitreya understood, how it processed your
            audio, and where the reply came from.
          </p>
        )}
      </aside>
    </div>
  );
}

type PendingDelete = { scope: DeleteScope; title: string; count?: number };

export function CallHistory({
  active,
  currentCallId,
}: {
  active: boolean;
  currentCallId: string;
}) {
  const query = useQueryClient();
  const callsQuery = useQuery({
    queryKey: ["/calls"],
    queryFn: () => api<{ calls: CallSummary[] }>("/calls"),
    refetchInterval: active ? 1800 : 7000,
  });
  const calls = callsQuery.data?.calls ?? [];
  const [selected, setSelected] = useState("");
  const [managing, setManaging] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [pending, setPending] = useState<PendingDelete>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [notice, setNotice] = useState("");
  const [recentlyDeleted, setRecentlyDeleted] = useState<string[]>([]);
  const visibleCalls = calls.filter(
    (call) => !recentlyDeleted.includes(call.id),
  );
  const selectedId = selected || visibleCalls[0]?.id || "";

  useEffect(() => {
    if (currentCallId) setSelected(currentCallId);
  }, [currentCallId]);

  const detailQuery = useQuery({
    queryKey: ["call-detail", selectedId],
    queryFn: () => api<CallDetail>(`/calls/${encodeURIComponent(selectedId)}`),
    enabled: !!selectedId && !recentlyDeleted.includes(selectedId),
    refetchInterval: (q) => {
      const ended = q.state.data?.ended_at;
      return active ||
        (ended ? Date.now() - Date.parse(ended) < 20000 : !!q.state.data)
        ? 1600
        : false;
    },
  });
  const detail = detailQuery.data;
  const count = visibleCalls.length;
  const locked = active || busy;
  const select = (id: string) => {
    setSelected(id);
    setNotice("");
    setError(null);
  };

  function proposeRange(event: FormEvent) {
    event.preventDefault();
    try {
      setError(null);
      const scope = dateScope(start, end);
      if (!("from" in scope)) return;
      const matching = visibleCalls.filter(
        (call) =>
          Date.parse(call.started_at) >= Date.parse(scope.from) &&
          Date.parse(call.started_at) < Date.parse(scope.to),
      );
      setPending({
        scope,
        title: "Delete calls in this date range?",
        count: matching.length,
      });
    } catch (failure) {
      setError(failure);
    }
  }

  async function remove() {
    if (!pending || locked) return;
    const scope = pending.scope;
    setBusy(true);
    setError(null);
    setNotice("");
    try {
      const result = await api<{ deleted: number; trace_ids?: string[] }>(
        "/calls/delete",
        scope,
      );
      const removed = visibleCalls
        .filter((call) =>
          "all" in scope
            ? true
            : "ids" in scope
              ? scope.ids.includes(call.id)
              : Date.parse(call.started_at) >= Date.parse(scope.from) &&
                Date.parse(call.started_at) < Date.parse(scope.to),
        )
        .map((call) => call.id);
      setRecentlyDeleted((current) => [...current, ...removed]);
      if (removed.includes(selectedId)) setSelected("");
      const removedIds = new Set(removed);
      const traces =
        query.getQueryData<{ id: string; session_id: string }[]>(["/traces"]) ??
        [];
      const traceIds = new Set([
        ...(result.trace_ids ?? []),
        ...traces
          .filter((item) => removedIds.has(item.session_id))
          .map((item) => item.id),
        ...useStudio
          .getState()
          .events.filter((event) => removedIds.has(event.session_id))
          .map((event) => event.trace_id),
      ]);
      useStudio.setState((state) => ({
        session: removedIds.has(state.session) ? "" : state.session,
        trace: traceIds.has(state.trace) ? "" : state.trace,
        events: state.events.filter(
          (event) => !removedIds.has(event.session_id),
        ),
      }));
      clearDeletedCallCaches(query, removedIds, traceIds);
      setPending(undefined);
      setNotice(
        result.deleted === 1
          ? "Deleted 1 call."
          : `Deleted ${result.deleted} calls.`,
      );
      await Promise.all([
        query.invalidateQueries({ queryKey: ["/calls"] }),
        query.invalidateQueries({ queryKey: ["/sessions"] }),
        query.invalidateQueries({ queryKey: ["/traces"] }),
        query.invalidateQueries({ queryKey: ["/turns"] }),
      ]);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="call-workspace panel" aria-label="Call history">
      <header>
        <h2>Call history</h2>
        <button aria-expanded={managing} onClick={() => setManaging(!managing)}>
          <Trash2 size={14} /> Manage history
        </button>
      </header>
      <ErrorBox error={callsQuery.error || error} />
      {notice && (
        <p className="call-message" role="status">
          {notice}
        </p>
      )}
      {managing && (
        <div className="call-manage">
          <form className="call-range" onSubmit={proposeRange}>
            <label>
              From{" "}
              <input
                type="date"
                required
                value={start}
                onChange={(event) => setStart(event.target.value)}
              />
            </label>
            <label>
              Through{" "}
              <input
                type="date"
                min={start || undefined}
                required
                value={end}
                onChange={(event) => setEnd(event.target.value)}
              />
            </label>
            <button type="submit" disabled={locked || !count}>
              <CalendarDays size={14} /> Delete date range
            </button>
          </form>
          <button
            disabled={locked || !count}
            onClick={() =>
              setPending({
                scope: { all: true },
                title: "Delete all calls?",
                count,
              })
            }
          >
            <Trash2 size={14} /> Delete all calls
          </button>
        </div>
      )}
      {pending && (
        <section className="call-delete" aria-label="Confirm call deletion">
          <h3>{pending.title}</h3>
          <p>
            {pending.count != null
              ? `${pending.count} ${pending.count === 1 ? "call" : "calls"}. `
              : ""}
            The selected call recordings, turns, and related records will be
            deleted. This can’t be undone.
          </p>
          <div className="row">
            <button
              className="call-danger"
              disabled={locked}
              onClick={() => void remove()}
            >
              {busy ? "Deleting…" : "Confirm deletion"}
            </button>
            <button disabled={busy} onClick={() => setPending(undefined)}>
              Cancel
            </button>
          </div>
        </section>
      )}
      <div className="call-workspace-grid">
        <aside aria-label="Calls">
          {!count ? (
            <p className="call-empty">
              {callsQuery.isPending
                ? "Loading calls…"
                : "No saved calls yet. Start a call above."}
            </p>
          ) : (
            <ul className="call-list">
              {visibleCalls.map((call) => (
                <li key={call.id}>
                  <button
                    className={
                      selectedId === call.id
                        ? "call-list-item selected"
                        : "call-list-item"
                    }
                    aria-pressed={selectedId === call.id}
                    onClick={() => select(call.id)}
                  >
                    <AudioLines size={17} aria-hidden="true" />
                    <span>
                      <strong>{date(call.started_at)}</strong>
                      <small>
                        {call.ended_at
                          ? duration(call.duration_ms) +
                            (call.status === "interrupted"
                              ? " · Interrupted"
                              : "")
                          : "In progress"}
                      </small>
                    </span>
                    <ChevronDown size={13} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>
        {!!selectedId && (
          <article className="call-detail" aria-label="Selected call">
            <ErrorBox error={detailQuery.error} />
            {detail ? (
              <>
                <div className="call-title">
                  <div>
                    <h3>{date(detail.started_at)}</h3>
                    <p>
                      {detail.ended_at
                        ? `${duration(detail.duration_ms)} · ${detail.status === "interrupted" ? "Interrupted" : "Ended"}`
                        : "Call in progress"}
                    </p>
                  </div>
                  <button
                    disabled={locked || !detail.ended_at}
                    onClick={() =>
                      setPending({
                        scope: { ids: [detail.id] },
                        title: "Delete this call?",
                        count: 1,
                      })
                    }
                  >
                    <Trash2 size={14} /> Delete call
                  </button>
                </div>
                {detail.has_audio && detail.ended_at ? (
                  <div className="call-recording">
                    <strong>Microphone recording</strong>
                    <audio
                      key={detail.id}
                      aria-label="Microphone recording"
                      controls
                      preload="metadata"
                      src={`/api/v1/calls/${encodeURIComponent(detail.id)}/audio`}
                    />
                  </div>
                ) : (
                  <p className="caption">
                    {detail.ended_at
                      ? "This call has no saved microphone recording. Any recorded turn events are still shown below."
                      : "Recording will be available after the call ends."}
                  </p>
                )}
                <TurnWorkspace key={detail.id} turns={detail.turns ?? []} />
              </>
            ) : (
              !detailQuery.error && <p className="call-empty">Loading call…</p>
            )}
          </article>
        )}
      </div>
    </section>
  );
}
