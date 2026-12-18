import { useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Play, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { components } from "../generated/api";
type CommittedTurn = components["schemas"]["CommittedUnderstandingState"];
import { AssistantResponses } from "../AssistantResponses";
import { ContinuousVoice } from "../ContinuousVoice";
import { useStudio } from "../store";

import {
  AudioInput,
  Badge,
  Empty,
  ErrorBox,
  Json,
  ModelSelect,
  Panel,
  useData,
} from "../ui";
export function ManualPlayground({
  isolated = false,
  embedded = false,
  inputBlocked = false,
  onActivityChange,
}: {
  isolated?: boolean;
  embedded?: boolean;
  inputBlocked?: boolean;
  onActivityChange?: (active: boolean) => void;
}) {
  const { session, selectSession } = useStudio();
  const contracts = useData("/contracts"),
    sessions = useData("/sessions"),
    cfg = useData("/settings"),
    turns = useData(session ? `/sessions/${session}/turns` : "/turns");
  const [deployment, setDeployment] = useState(""),
    [text, setText] = useState(""),
    [result, setResult] = useState<any>(),
    [error, setError] = useState<unknown>(),
    [busy, setBusy] = useState(false),
    [capability, setCapability] = useState("understanding"),
    [isolatedContext, setIsolatedContext] = useState("empty"),
    [ownVoiceActive, setVoiceActive] = useState(false),
    [audioActive, setAudioActive] = useState(false);
  const voiceActive = ownVoiceActive || inputBlocked;
  const controlsBlocked = busy || voiceActive || audioActive;
  const manualActive = busy || ownVoiceActive || audioActive;
  useEffect(() => {
    onActivityChange?.(manualActive);
  }, [manualActive, onActivityChange]);
  useEffect(() => () => onActivityChange?.(false), [onActivityChange]);
  const pending = useRef(false);
  const query = useQueryClient();
  async function send(data: any) {
    if (pending.current || voiceActive || (audioActive && !data.audio)) {
      if (data.audio)
        throw new Error("Another request or voice call is active.");
      return;
    }
    pending.current = true;
    setBusy(true);
    setError(null);
    try {
      let id = session;
      if (!isolated && !id) {
        id = (await api("/sessions", {})).id;
        selectSession(id);
      }
      const path = isolated
        ? `/playground/${capability}`
        : `/sessions/${id}/input/${data.audio ? "audio" : "text"}`;
      const out = await api(path, {
        ...data,
        deployment_id: deployment || undefined,
        ...(isolated && ["understanding", "text"].includes(capability)
          ? { context_provider: isolatedContext, fixture_id: "travel" }
          : {}),
      });
      setResult(out);
      if (out.error) throw new Error(out.error);
      query.invalidateQueries();
    } catch (e) {
      setError(e);
      if (data.audio) throw e;
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return (
    <>
      {!embedded && (
        <div className="hero">
          <div>
            <span className="eyebrow">
              {isolated
                ? "ISOLATED MODEL TESTING"
                : "CONTINUOUS UNDERSTANDING / TASKS / TEXT RESPONSE"}
            </span>
            <h1>{isolated ? "Model playground" : "Agent playground"}</h1>
            <p>
              {isolated
                ? "Test gateway adapters without mutating live agent state."
                : "Understand input, inspect registered task execution, and read grounded conversational responses."}
            </p>
          </div>
          {!isolated && (
            <button
              disabled={controlsBlocked}
              onClick={async () => {
                try {
                  selectSession((await api("/sessions", {})).id);
                  setResult(undefined);
                  setError(null);
                  query.invalidateQueries();
                } catch (failure) {
                  setError(failure);
                }
              }}
            >
              <Plus size={14} />
              New session
            </button>
          )}
        </div>
      )}
      <div className="toolbar">
        {isolated ? (
          <label>
            Adapter
            <select
              disabled={controlsBlocked}
              value={capability}
              onChange={(e) => {
                setCapability(e.target.value);
                setDeployment("");
              }}
            >
              <option value="understanding">Semantic understanding</option>
              <option value="text">Gemma text response (isolated)</option>
              <option value="vad">VAD</option>
              <option value="turn_completion">Turn completion</option>
              <option value="turn_projection">Turn projection</option>
            </select>
          </label>
        ) : (
          <label>
            Active thread
            <select
              disabled={controlsBlocked}
              value={session}
              onChange={(e) => selectSession(e.target.value)}
            >
              <option value="">Create on first input</option>
              {sessions.data?.map((s: any) => (
                <option key={s.id} value={s.id}>
                  {s.id.slice(0, 12)} · {s.status}
                </option>
              ))}
            </select>
          </label>
        )}
        <ModelSelect
          value={deployment}
          onChange={setDeployment}
          disabled={controlsBlocked}
          capability={
            capability === "vad"
              ? "voice_activity_detection"
              : ["understanding", "text"].includes(capability)
                ? "chat"
                : capability
          }
        />
        <label>
          Context provider
          <select
            disabled={controlsBlocked || (!isolated && !cfg.data)}
            value={
              isolated
                ? isolatedContext
                : (cfg.data?.context_provider ?? "empty")
            }
            onChange={async (e) => {
              if (isolated) {
                setIsolatedContext(e.target.value);
                return;
              }
              try {
                await api(
                  "/settings",
                  { ...cfg.data, context_provider: e.target.value },
                  "PATCH",
                );
                await cfg.refetch();
              } catch (failure) {
                setError(failure);
              }
            }}
          >
            <option value="empty">Empty context</option>
            <option value="fixture">Travel fixture</option>
          </select>
        </label>
      </div>
      {!isolated && !embedded && (
        <div className="row padded">
          <Badge>
            {cfg.data?.plugin_enabled
              ? "Research plugin enabled"
              : "Research plugin disabled"}
          </Badge>
          <span className="caption">
            Text response deployment:{" "}
            {cfg.data?.text_deployment_id ?? "not configured"}
          </span>
          <button
            onClick={() => useStudio.getState().go("Capability Registry")}
          >
            Inspect active plugin
          </button>
        </div>
      )}
      <Panel
        title="Input workbench"
        action={<Badge>Complete-turn inference</Badge>}
      >
        <div className="composer">
          <textarea
            disabled={
              controlsBlocked || !["understanding", "text"].includes(capability)
            }
            aria-label="Input text"
            placeholder="Describe an objective, request, correction, or constraint…"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (
                (e.metaKey || e.ctrlKey) &&
                e.key === "Enter" &&
                !busy &&
                !voiceActive &&
                !audioActive &&
                ["understanding", "text"].includes(capability) &&
                deployment &&
                text.trim()
              ) {
                e.preventDefault();
                void send({ text, boundary: "text_submit" });
              }
            }}
          />
          <div className="row between">
            <span className="caption">
              ⌘ / Ctrl + Enter to submit · Typed input bypasses acoustic stages
            </span>
            <button
              className="primary"
              disabled={
                controlsBlocked ||
                !text.trim() ||
                !deployment ||
                !["understanding", "text"].includes(capability)
              }
              onClick={() => send({ text, boundary: "text_submit" })}
            >
              <Play size={14} />
              {busy ? "Processing…" : "Understand input"}
            </button>
          </div>
        </div>
        <AudioInput
          disabled={busy || voiceActive || !deployment}
          onAudio={(audio, boundary) => send({ audio, boundary })}
          onActivityChange={setAudioActive}
        />
      </Panel>
      <ErrorBox error={error} />
      {!isolated && !embedded && (
        <ContinuousVoice
          understandingId={deployment}
          onActiveChange={setVoiceActive}
        />
      )}
      {result && (
        <Panel
          title={isolated ? "Isolated model result" : "Latest execution"}
          action={
            result.trace_id && (
              <button
                onClick={() =>
                  useStudio.getState().selectTrace(result.trace_id)
                }
              >
                View trace <ArrowUpRight size={14} />
              </button>
            )
          }
        >
          <Json value={result} />
        </Panel>
      )}
      {!isolated && !embedded && <AssistantResponses session={session} />}
      {!isolated && !embedded && (
        <Panel title="Committed understanding">
          <div className="turns">
            {turns.data?.length ? (
              turns.data.map((t: CommittedTurn) => (
                <article key={t.turn_id} className="turn">
                  <div className="row between">
                    <span className="mono">
                      {t.turn_id.slice(0, 12)} · {t.input_mode}
                    </span>
                    <Badge>committed</Badge>
                  </div>
                  <h3>{t.semantic.intent}</h3>
                  <p>{t.semantic.objectives.join(" · ")}</p>
                  <div className="row">
                    <Badge>{t.semantic.speech_act}</Badge>
                    <span className="caption">
                      {t.latency_ms} ms model · {t.context_version}
                    </span>
                    <button
                      onClick={() =>
                        useStudio.getState().selectTrace(t.trace_id)
                      }
                    >
                      Inspect trace
                    </button>
                  </div>
                  <Json value={t} title="Semantic record" />
                </article>
              ))
            ) : (
              <Empty title="No committed turns">
                Select a Foundation deployment and submit text or audio.
              </Empty>
            )}
          </div>
        </Panel>
      )}
      {isolated && (
        <Panel title="Output contract">
          <Json value={contracts.data?.SemanticUnderstandingState} />
        </Panel>
      )}
    </>
  );
}
