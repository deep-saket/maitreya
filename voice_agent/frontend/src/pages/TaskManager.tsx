import { useState } from "react";
import { useStudio } from "../store";
import { Badge, Empty, ErrorBox, Json, Panel, useData } from "../ui";

type TaskSummary = {
  task_id: string;
  request_id: string;
  source_turn_id?: string;
  turn_id?: string;
  objective_id: string;
  capability_id: string;
  capability_version: string;
  task_version: number;
  status: string;
  created_at: string;
  updated_at: string;
  handler?: string;
  result_status?: string;
};
export function TaskManager() {
  const [status, setStatus] = useState("");
  const [session, setSession] = useState("");
  const [selected, setSelected] = useState("");
  const sessions = useData("/sessions");
  const tasks = useData(
    `/tasks?${new URLSearchParams({ ...(status ? { status } : {}), ...(session ? { session_id: session } : {}) })}`,
  );
  const detail = useData(
    selected ? `/tasks/${encodeURIComponent(selected)}` : "/tasks",
  );
  const state = useData("/state");
  const items: TaskSummary[] = tasks.data ?? [];
  const task = selected ? detail.data : undefined;
  const traceId = task?.task?.trace_id ?? task?.result?.trace_id;
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">DURABLE TASK LIFECYCLES</span>
          <h1>Task manager</h1>
          <p>
            Inspect persisted tasks and validated outcomes. Ephemeral candidate
            proposals remain separate from durable execution.
          </p>
        </div>
        <button
          onClick={() => {
            void tasks.refetch();
            void detail.refetch();
            void state.refetch();
          }}
        >
          Refresh tasks
        </button>
      </div>
      <ErrorBox error={tasks.error || (selected && detail.error)} />
      <div className="toolbar">
        <label>
          Task status
          <select
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">All statuses</option>
            {[
              "PROPOSED",
              "PENDING",
              "RUNNING",
              "COMPLETED",
              "FAILED",
              "CANCELLED",
              "BLOCKED",
              "PENDING_APPROVAL",
            ].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          Session
          <select
            value={session}
            onChange={(event) => setSession(event.target.value)}
          >
            <option value="">All sessions</option>
            {sessions.data?.map((item: { id: string }) => (
              <option key={item.id}>{item.id}</option>
            ))}
          </select>
        </label>
      </div>
      <Panel title="Persisted tasks">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Task / request</th>
                <th>Source turn / objective</th>
                <th>Capability / version</th>
                <th>Status</th>
                <th>Created / updated</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.task_id}>
                  <td>
                    <button onClick={() => setSelected(item.task_id)}>
                      {item.task_id.slice(0, 16)}
                    </button>
                    <small>{item.request_id}</small>
                  </td>
                  <td>
                    {item.source_turn_id ?? item.turn_id}
                    <small>{item.objective_id}</small>
                  </td>
                  <td>
                    {item.capability_id}
                    <small>
                      Capability {item.capability_version} · task revision{" "}
                      {item.task_version}
                    </small>
                  </td>
                  <td>
                    <Badge>{item.status}</Badge>
                  </td>
                  <td>
                    {item.created_at}
                    <small>{item.updated_at}</small>
                  </td>
                  <td>{item.result_status ?? "See task outcome"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!items.length && (
          <Empty title="No persisted tasks">
            A committed supported request creates a durable task. Ordinary
            conversation does not require a research task.
          </Empty>
        )}
      </Panel>
      {task && (
        <Panel
          title={`Task ${selected}`}
          action={
            traceId && (
              <button onClick={() => useStudio.getState().selectTrace(traceId)}>
                Open execution trace
              </button>
            )
          }
        >
          <Json
            value={task}
            title="Understanding / proposal / parameters / lifecycle / attempts / result / evidence / idempotency / response"
          />
          <div className="row padded">
            <button onClick={() => useStudio.getState().go("Redis Explorer")}>
              Related projections
            </button>
            <button onClick={() => useStudio.getState().go("SQLite Inspector")}>
              Authoritative records
            </button>
          </div>
        </Panel>
      )}
      <Panel title="Ephemeral proposals">
        <Json
          value={
            state.data?.capability_candidates ?? state.data?.provisional ?? []
          }
          title="Current backend candidate snapshots · not durable tasks"
        />
        <p className="caption">
          Task cancellation is unavailable unless exposed by a validated backend
          lifecycle operation. No task status can be edited here.
        </p>
      </Panel>
    </>
  );
}
