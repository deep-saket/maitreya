import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { components } from "../generated/api";
type RuntimeSettings = components["schemas"]["Settings"];

import { Badge, ErrorBox, ModelSelect, Panel, useData } from "../ui";
export function Settings() {
  const cfg = useData("/settings");
  const dirty = useRef(false);
  const [draft, setDraft] = useState<RuntimeSettings>(),
    [error, setError] = useState<unknown>(),
    [message, setMessage] = useState("");
  useEffect(() => {
    if (cfg.data && !dirty.current) setDraft(cfg.data);
  }, [cfg.data]);
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">VERSIONED RUNTIME CONFIGURATION</span>
          <h1>Settings</h1>
          <p>
            Validated changes apply to new requests. Gateway credentials remain
            server-side.
          </p>
        </div>
        <Badge>Version {cfg.data?.version ?? "—"}</Badge>
      </div>
      <Panel title="Model & context">
        <div className="settings-form">
          {draft && (
            <>
              <ModelSelect
                value={draft.deployment_id ?? ""}
                onChange={(v) => {
                  dirty.current = true;
                  setDraft({ ...draft, deployment_id: v || null });
                }}
              />
              <div>
                <ModelSelect
                  label="Text response deployment"
                  value={draft.text_deployment_id ?? ""}
                  onChange={(value) => {
                    dirty.current = true;
                    setDraft({ ...draft, text_deployment_id: value || null });
                  }}
                />
              </div>
              <label>
                Coordination transport
                <select
                  value={draft.event_transport}
                  onChange={(event) => {
                    dirty.current = true;
                    setDraft({
                      ...draft,
                      event_transport: event.target.value as
                        | "redis"
                        | "inprocess",
                    });
                  }}
                >
                  <option value="redis">
                    Redis Streams (durable outbox pending if unavailable)
                  </option>
                  <option value="inprocess">
                    Explicit standalone in-process transport
                  </option>
                </select>
              </label>
              {(
                [
                  ["plugin_enabled", "Enable research demo plugin"],
                  [
                    "engagement_enabled",
                    "Allow rate-limited provisional engagement",
                  ],
                  [
                    "partial_understanding_enabled",
                    "Experimental partial-audio snapshots (not native streaming)",
                  ],
                ] as const
              ).map(([key, label]) => (
                <label key={key}>
                  <input
                    type="checkbox"
                    checked={draft[key]}
                    onChange={(event) => {
                      dirty.current = true;
                      setDraft({ ...draft, [key]: event.target.checked });
                    }}
                  />
                  {label}
                </label>
              ))}
              <label>
                Context
                <select
                  value={draft.context_provider}
                  onChange={(e) => {
                    dirty.current = true;
                    setDraft({
                      ...draft,
                      context_provider: e.target.value as "empty" | "fixture",
                    });
                  }}
                >
                  <option value="empty">Empty</option>
                  <option value="fixture">Travel fixture</option>
                </select>
              </label>
              {(
                [
                  "timeout_seconds",
                  "temperature",
                  "max_tokens",
                  "max_audio_seconds",
                  "minimum_pause_seconds",
                  "turn_completion_threshold",
                ] as const
              ).map((k) => (
                <label key={k}>
                  {k.replaceAll("_", " ")}
                  <input
                    type="number"
                    step={
                      [
                        "temperature",
                        "minimum_pause_seconds",
                        "turn_completion_threshold",
                      ].includes(k)
                        ? 0.1
                        : 1
                    }
                    value={draft[k]}
                    onChange={(e) => {
                      dirty.current = true;
                      setDraft({ ...draft, [k]: Number(e.target.value) });
                    }}
                  />
                </label>
              ))}
              <p className="notice">
                Raw audio retention is disabled. Incremental inference, cache
                reuse and assistant speech settings are unavailable.
              </p>
              <button
                className="primary"
                onClick={async () => {
                  try {
                    setError(null);
                    const r = await api("/settings", draft, "PATCH");
                    dirty.current = false;
                    setMessage(r.application);
                    cfg.refetch();
                  } catch (e) {
                    setError(e);
                  }
                }}
              >
                Save configuration
              </button>
              <button
                onClick={() => {
                  dirty.current = false;
                  setDraft(cfg.data);
                  setError(null);
                  setMessage("Reloaded the latest server configuration.");
                }}
              >
                Discard draft / reload
              </button>
            </>
          )}
          <ErrorBox error={error} />
          {message && <p role="status">{message}</p>}
        </div>
      </Panel>
      <Panel title="Gateway connection">
        <p className="padded">
          Configure FOUNDATION_GATEWAY_URL and LLM_PLATFORM_API_KEY in the
          ignored .env file. Restart the backend after changing connection
          settings. The browser never receives credentials or worker endpoints.
        </p>
      </Panel>
    </>
  );
}
