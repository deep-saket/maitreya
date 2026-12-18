import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useStudio } from "./store";
import { visibleResponses, type ResponseRecord } from "./studioTypes";
import { Badge, Empty, ErrorBox, Json, Panel } from "./ui";

export function AssistantResponses({ session }: { session: string }) {
  const [showEngagement, setShowEngagement] = useState(true);
  const [error, setError] = useState<unknown>();
  const acknowledged = useRef(new Set<string>());
  const responses = useQuery({
    queryKey: ["responses", session],
    queryFn: () =>
      api<ResponseRecord[]>(
        `/responses?session_id=${encodeURIComponent(session)}`,
      ),
    enabled: !!session,
    refetchInterval: 2000,
  });
  const visible = visibleResponses(responses.data ?? [], showEngagement);
  useEffect(() => {
    if (!session) return;
    for (const response of visible) {
      if (
        response.session_id !== session ||
        response.delivery_status === "ACKNOWLEDGED_UI" ||
        acknowledged.current.has(response.response_id) ||
        response.delivery_status !== "PUBLISHED_UI"
      )
        continue;
      acknowledged.current.add(response.response_id);
      void api(`/responses/${encodeURIComponent(response.response_id)}/ack`, {
        session_id: session,
      })
        .then(() => {
          void responses.refetch();
        })
        .catch((failure) => {
          acknowledged.current.delete(response.response_id);
          setError(failure);
        });
    }
  }, [responses.data, showEngagement, session]);
  return (
    <Panel
      title="Assistant conversation"
      action={
        <label className="check-label">
          <input
            type="checkbox"
            checked={showEngagement}
            onChange={(event) => setShowEngagement(event.target.checked)}
          />{" "}
          Show provisional engagement
        </label>
      }
    >
      <p className="caption">
        Continuous audio input with text response. Final generated text is
        displayed when returned; native token streaming and assistant speech are
        unavailable.
      </p>
      <ErrorBox error={responses.error || error} />
      <div className="turns">
        {visible.map((response) => (
          <article
            key={response.response_id}
            className="turn assistant-response"
          >
            <div className="row between">
              <span className="mono">
                Assistant · {response.response_type.replaceAll("_", " ")}
              </span>
              <Badge>{response.response_status}</Badge>
            </div>
            {response.text_content ? (
              <p className="assistant-text">{response.text_content}</p>
            ) : (
              <p>No generated text was published for this response.</p>
            )}
            <div className="row">
              <Badge>{response.delivery_status}</Badge>
              <span className="caption">
                Epoch {response.response_epoch} · Prompt{" "}
                {response.prompt_version ?? "unavailable"} ·{" "}
                {response.model_identifier ?? "no model call"}
              </span>
            </div>
            <Json
              value={response}
              title="Evidence / source tasks / response metadata / errors"
            />
            <div className="row">
              {response.source_task_ids.length > 0 && (
                <button onClick={() => useStudio.getState().go("Task Manager")}>
                  Inspect source tasks
                </button>
              )}
            </div>
          </article>
        ))}
        {!visible.length && (
          <Empty title="No assistant responses">
            Submit an input through the agent graph. Response generation
            requires the configured text deployment and coordination transport.
          </Empty>
        )}
      </div>
    </Panel>
  );
}
