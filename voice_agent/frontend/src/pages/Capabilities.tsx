import { useState } from "react";
import { api } from "../api";
import { Badge, Empty, ErrorBox, Json, Panel, useData } from "../ui";

type Capability = {
  capability_id: string;
  display_name: string;
  description: string;
  capability_version: string;
  enabled: boolean;
  plugin_id?: string;
  handler?: string;
};
export function Capabilities() {
  const registry = useData("/capability-registry");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const items: Capability[] = registry.data?.capabilities ?? [];
  const item = items.find(
    (capability) => capability.capability_id === selected,
  );
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">
            REGISTERED HANDLERS / VALIDATED CONFIGURATION
          </span>
          <h1>Capability registry</h1>
          <p>
            Inspect executable capabilities and the exact task-awareness context
            supplied upstream.
          </p>
        </div>
        <Badge>
          {registry.data?.enabled ? "Plugin enabled" : "Plugin disabled"}
        </Badge>
      </div>
      <ErrorBox error={error || registry.error} />
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
      <div className="grid two">
        <Panel title="Registered capabilities">
          {items.map((capability) => (
            <article
              className="capability-record"
              key={capability.capability_id}
            >
              <div className="row between">
                <strong>{capability.display_name}</strong>
                <Badge>{capability.enabled ? "enabled" : "disabled"}</Badge>
              </div>
              <p>{capability.description}</p>
              <div className="row">
                <span className="caption">
                  {capability.capability_version} ·{" "}
                  {capability.plugin_id ?? registry.data?.plugin_id}
                </span>
                <button onClick={() => setSelected(capability.capability_id)}>
                  Inspect capability
                </button>
                <button
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setError(null);
                    try {
                      const result = await api(
                        `/capability-registry/${encodeURIComponent(capability.capability_id)}/enabled`,
                        { enabled: !capability.enabled },
                      );
                      await registry.refetch();
                      setMessage(
                        result.application ??
                          "Capability configuration saved. Changes apply at new request lifecycle boundaries; persisted tasks retain their recorded snapshots.",
                      );
                    } catch (failure) {
                      setError(failure);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {capability.enabled ? "Disable" : "Enable"} capability
                </button>
              </div>
            </article>
          ))}
          {!items.length && (
            <Empty title="No registered capabilities">
              No executable handlers have been returned by the backend.
            </Empty>
          )}
        </Panel>
        <Panel title="Capability contract">
          {item ? (
            <Json
              value={item}
              title="Identity / domain / input schema / result schema / approval / commitment / prompts"
            />
          ) : (
            <Empty title="Select a capability">
              Inspect its real handler, schemas and policy requirements.
            </Empty>
          )}
        </Panel>
      </div>
      <Panel title="Module 1 capability-context snapshot">
        <Json
          value={registry.data?.context}
          title="Exact upstream task-awareness context"
        />
        <p className="caption">
          Refresh after configuration changes to inspect the backend-generated
          snapshot. In-flight task snapshots remain separately inspectable.
        </p>
      </Panel>
    </>
  );
}
