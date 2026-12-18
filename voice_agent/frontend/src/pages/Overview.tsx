import {
  ArrowUpRight,
  AudioLines,
  Box,
  ChevronRight,
  RefreshCw,
} from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useStudio } from "../store";

import { Badge, Empty, ErrorBox, Json, Panel, useData } from "../ui";
export function Overview() {
  const health = useData("/health"),
    models = useData("/models"),
    traces = useData("/traces");
  const [diagnostic, setDiagnostic] = useState<any>(null),
    [busy, setBusy] = useState(false);
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">LOCAL RESEARCH ENVIRONMENT</span>
          <h1>System overview</h1>
          <p>
            A clear view of your perception runtime, models, and execution
            state.
          </p>
        </div>
        <button
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              setDiagnostic(await api("/models/diagnostics", {}));
              models.refetch();
            } finally {
              setBusy(false);
            }
          }}
        >
          <RefreshCw size={14} />
          {busy ? "Checking…" : "Run diagnostics"}
        </button>
      </div>
      <ErrorBox error={health.error} />
      <div className="stats">
        {[
          ["Runtime", health.data?.runtime ?? "checking"],
          ["Committed turns", health.data?.committed_turns ?? "—"],
          ["Execution traces", health.data?.trace_count ?? "—"],
          ["Inference mode", "Complete-turn"],
        ].map(([label, value]) => (
          <div className="stat" key={label}>
            <span>{label}</span>
            <strong>{String(value)}</strong>
            <small>
              {label === "Runtime"
                ? "FastAPI · LangGraph"
                : label === "Inference mode"
                  ? "No incremental prefill"
                  : "Measured local records"}
            </small>
          </div>
        ))}
      </div>
      <div className="grid two">
        <Panel
          title="Foundation model inventory"
          action={<Badge>Gateway only</Badge>}
        >
          <p className="caption">
            Registry readiness is separate from verified inference availability.
          </p>
          <ErrorBox error={models.data?.error || models.error} />
          {models.data?.models?.slice(0, 6).map((m: any) => (
            <div className="model-row" key={m.deployment_id}>
              <Box size={18} />
              <div>
                <strong>{m.name}</strong>
                <small>
                  {m.runtime} · {m.capabilities.join(", ")}
                </small>
              </div>
              <Badge>{m.status}</Badge>
            </div>
          ))}
          <p className="inventory-footer">
            Showing first 6 deployments. View all compatible models in Model
            Playground.
          </p>
        </Panel>
        <div className="stack">
          <Panel title="Runtime services">
            {Object.entries(health.data ?? {})
              .filter(([k]) =>
                [
                  "sqlite",
                  "langgraph_checkpoints",
                  "microphone",
                  "context_provider",
                  "cache_reuse",
                  "incremental_processing",
                ].includes(k),
              )
              .map(([k, v]) => (
                <div className="service" key={k}>
                  <span>{k.replaceAll("_", " ")}</span>
                  <Badge>{String(v)}</Badge>
                </div>
              ))}
          </Panel>
          <Panel title="Current milestone">
            <div className="inset">
              <AudioLines size={24} />
              <h3>Understanding, tasks & text response</h3>
              <p>
                Validated understanding feeds durable research tasks and
                grounded text responses. Assistant speech remains unavailable.
              </p>
              <button
                onClick={() => useStudio.getState().go("Agent Playground")}
              >
                Open playground <ArrowUpRight size={14} />
              </button>
            </div>
          </Panel>
        </div>
      </div>
      <Panel title="Recent executions">
        {traces.data?.length ? (
          <table>
            <thead>
              <tr>
                <th>Request</th>
                <th>Started</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {traces.data.slice(0, 5).map((t: any) => (
                <tr key={t.id}>
                  <td className="mono">{t.request_id.slice(0, 12)}</td>
                  <td>{new Date(t.created_at).toLocaleString()}</td>
                  <td>
                    <Badge>{t.status}</Badge>
                  </td>
                  <td>
                    <button
                      onClick={() => useStudio.getState().selectTrace(t.id)}
                    >
                      Inspect <ChevronRight size={12} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty title="No executions yet">
            Submit an input to create the first measured trace.
          </Empty>
        )}
      </Panel>
      {diagnostic && <Json value={diagnostic} title="Latest diagnostics" />}
    </>
  );
}
