import { RefreshCw } from "lucide-react";

import { ErrorBox, Json, Panel, useData } from "../ui";
export function StateExplorer() {
  const state = useData("/state");
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">BACKEND AUTHORITATIVE / READ ONLY</span>
          <h1>State explorer</h1>
          <p>
            Persistent records, context snapshots and explicitly supported
            runtime metadata.
          </p>
        </div>
        <button onClick={() => state.refetch()}>
          <RefreshCw size={14} />
          Refresh
        </button>
      </div>
      <ErrorBox error={state.error} />
      <div className="grid two">
        {Object.entries(state.data ?? {}).map(([k, v]) => (
          <Panel title={k.replaceAll("_", " ")} key={k}>
            <Json value={v} />
          </Panel>
        ))}
      </div>
    </>
  );
}
