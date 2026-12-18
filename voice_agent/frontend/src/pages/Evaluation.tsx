import {
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { Download, FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, download } from "../api";
import { useStudio } from "../store";
import {
  Badge,
  Empty,
  ErrorBox,
  Json,
  ModelSelect,
  Panel,
  useData,
} from "../ui";

export function Evaluation() {
  const runs = useData("/evaluations");
  const datasets = useData("/evaluation-datasets");
  const query = useQueryClient();
  const [selected, setSelected] = useState("");
  const [dataset, setDataset] = useState("understanding-smoke-v1");
  const [deployment, setDeployment] = useState("");
  const [context, setContext] = useState("empty");
  const [filter, setFilter] = useState("");
  const [status, setStatus] = useState("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const run =
    runs.data?.find((value: any) => value.id === selected) ?? runs.data?.[0];
  useEffect(() => {
    if (!selected && runs.data?.length) setSelected(runs.data[0].id);
  }, [runs.data, selected]);
  async function evaluate() {
    setBusy(true);
    setError(null);
    try {
      const result = await api("/evaluations", {
        dataset_id: dataset,
        deployment_id: deployment,
        context_provider: context,
      });
      setSelected(result.id);
      await query.invalidateQueries({ queryKey: ["/evaluations"] });
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }
  const cases = (run?.cases ?? []).filter(
    (value: any) =>
      (status === "all" || value.status === status) &&
      JSON.stringify(value).toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">MEASURED RESULTS ONLY</span>
          <h1>Evaluation</h1>
          <p>
            Versioned fixture checks and measured execution latency. Fixture
            check rates are not benchmark accuracy.
          </p>
        </div>
      </div>
      <Panel title="Run a controlled evaluation">
        <div className="padded stack">
          <p className="caption">
            Each case runs the shared pipeline in a new isolated session using
            the exact selected Foundation deployment. This does not change live
            runtime configuration.
          </p>
          <div className="toolbar">
            <label>
              Dataset
              <select
                disabled={busy}
                value={dataset}
                onChange={(event) => setDataset(event.target.value)}
              >
                {datasets.data?.map((value: any) => (
                  <option key={value.id} value={value.id}>
                    {value.name} · v{value.version} · {value.case_count} cases
                  </option>
                ))}
              </select>
            </label>
            <ModelSelect
              disabled={busy}
              value={deployment}
              onChange={setDeployment}
            />
            <label>
              Context
              <select
                disabled={busy}
                value={context}
                onChange={(event) => setContext(event.target.value)}
              >
                <option value="empty">Empty</option>
                <option value="fixture">Travel fixture</option>
              </select>
            </label>
            <button
              className="primary"
              disabled={busy || !deployment || !datasets.data?.length}
              onClick={evaluate}
            >
              <FlaskConical size={14} />
              {busy ? "Running actual inference…" : "Run evaluation"}
            </button>
          </div>
        </div>
      </Panel>
      <ErrorBox error={error || runs.error || datasets.error} />
      <Panel
        title="Evaluation runs"
        action={
          run && (
            <div className="row">
              <button
                onClick={async () => {
                  try {
                    download(
                      await api(`/evaluations/${run.id}/export?format=json`),
                      `evaluation-${run.id}.json`,
                    );
                  } catch (failure) {
                    setError(failure);
                  }
                }}
              >
                <Download size={12} />
                JSON
              </button>
              <a
                className="button"
                href={`/api/v1/evaluations/${run.id}/export?format=csv`}
                download
              >
                CSV
              </a>
            </div>
          )
        }
      >
        {!run ? (
          <Empty title="No evaluations have been executed">
            Choose a dataset and Foundation deployment to run actual fixture
            checks. Deterministic software tests remain separate from these
            records.
          </Empty>
        ) : (
          <>
            <div className="toolbar padded">
              <label>
                Evaluation run
                <select
                  value={run.id}
                  onChange={(event) => setSelected(event.target.value)}
                >
                  {runs.data?.map((value: any) => (
                    <option key={value.id} value={value.id}>
                      {value.dataset?.name ?? value.id} · {value.started_at} ·{" "}
                      {value.status}
                    </option>
                  ))}
                </select>
              </label>
              <input
                aria-label="Filter evaluation cases"
                placeholder="Search cases, expected values or errors…"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
              <select
                aria-label="Evaluation case status"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="all">All cases</option>
                <option value="passed">Passed</option>
                <option value="failed">Failed</option>
              </select>
              <Badge>{run.status}</Badge>
            </div>
            <div className="stats padded">
              <div className="stat">
                <span>Fixture checks passed</span>
                <strong>
                  {run.summary?.checks_passed} / {run.summary?.checks_total}
                </strong>
                <small>Lexical fixture assertions · not accuracy</small>
              </div>
              <div className="stat">
                <span>Cases passed</span>
                <strong>
                  {run.summary?.passed_cases} / {run.summary?.case_count}
                </strong>
                <small>Dataset v{run.dataset?.version}</small>
              </div>
              <div className="stat">
                <span>Median latency</span>
                <strong>{run.performance?.p50_ms ?? "—"} ms</strong>
                <small>{run.performance?.sample_count} measured cases</small>
              </div>
              <div className="stat">
                <span>p95 latency</span>
                <strong>{run.performance?.p95_ms ?? "—"} ms</strong>
                <small>Small-sample descriptive statistic</small>
              </div>
            </div>
            <div className="padded">
              <p className="caption">Measured end-to-end case latency (ms)</p>
              <div style={{ width: "100%", height: 220 }}>
                <ResponsiveContainer>
                  <BarChart data={run.cases ?? []}>
                    <CartesianGrid stroke="#333" strokeDasharray="3 3" />
                    <XAxis dataKey="case_id" stroke="#888" fontSize={10} />
                    <YAxis stroke="#888" fontSize={10} />
                    <Tooltip
                      contentStyle={{
                        background: "#191919",
                        border: "1px solid #444",
                      }}
                    />
                    <Bar
                      dataKey="latency_ms"
                      fill="#9a9a9a"
                      name="Latency (ms)"
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <table>
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Status</th>
                  <th>Latency</th>
                  <th>Trace</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((value: any) => (
                  <tr key={value.case_id}>
                    <td>{value.case_id}</td>
                    <td>
                      <Badge>{value.status}</Badge>
                    </td>
                    <td>{value.latency_ms ?? "—"} ms</td>
                    <td>
                      <button
                        disabled={!value.trace_id}
                        onClick={() =>
                          useStudio.getState().selectTrace(value.trace_id)
                        }
                      >
                        Inspect execution
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {cases.map((value: any) => (
              <Json
                key={value.case_id}
                title={`${value.case_id} · expected / actual / checks`}
                value={value}
              />
            ))}
            <Json
              title="Run provenance, configuration and limitations"
              value={{
                kind: run.kind,
                dataset: run.dataset,
                configuration: run.configuration,
                selected_deployment_id: run.selected_deployment_id,
                limitations: run.limitations,
              }}
            />
          </>
        )}
      </Panel>
    </>
  );
}
