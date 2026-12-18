import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw } from "lucide-react";
import { api } from "../api";
import { AssistantResponses } from "../AssistantResponses";
import { ContinuousVoice } from "../ContinuousVoice";
import type { components } from "../generated/api";
import { useStudio } from "../store";
import { Badge, ErrorBox, Json, Panel, useData } from "../ui";
import { VoiceActivity } from "../VoiceActivity";
import { ManualPlayground } from "./ManualPlayground";

type Readiness = components["schemas"]["PlaygroundReadiness"];
type Role = components["schemas"]["RoleReadiness"];
type Settings = components["schemas"]["Settings"];
type Turn = components["schemas"]["CommittedUnderstandingState"];
type Profile = { understanding: string; vad: string; turn: string };
const roleKeys = [
  "audio_understanding",
  "text_response",
  "vad",
  "turn_completion",
] as const;
const queryFields = {
  audio_understanding: "audio_deployment_id",
  vad: "vad_deployment_id",
  turn_completion: "turn_deployment_id",
} as const;

export function VoicePlayground() {
  const { session, selectSession } = useStudio();
  const client = useQueryClient();
  const settings = useData("/settings");
  const sessions = useData("/sessions");
  const turns = useData(session ? `/sessions/${session}/turns` : "/turns");
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [active, setActive] = useState(false);
  const [manualActive, setManualActive] = useState(false);
  const controlsLocked = active || manualActive;
  const [pinned, setPinned] = useState<Profile>();
  const [error, setError] = useState<unknown>();
  const [saving, setSaving] = useState(false);
  const query = new URLSearchParams(overrides).toString();
  const readiness = useQuery({
    queryKey: ["voice-readiness", query],
    queryFn: () =>
      api<Readiness>(`/playground/readiness${query ? `?${query}` : ""}`),
    refetchInterval: active ? false : 15000,
  });
  const data = readiness.data;
  const resolved: Profile = {
    understanding: data?.roles.audio_understanding.deployment_id ?? "",
    vad: data?.roles.vad.deployment_id ?? "",
    turn: data?.roles.turn_completion.deployment_id ?? "",
  };
  const profile = pinned ?? resolved;
  const onActiveChange = useCallback(
    (value: boolean) => {
      setActive(value);
      setPinned((current) => (value ? (current ?? resolved) : undefined));
    },
    [resolved.understanding, resolved.vad, resolved.turn],
  );

  async function refresh() {
    await readiness.refetch();
    await client.invalidateQueries({ queryKey: ["/models"] });
  }
  async function updateSettings(patch: Partial<Settings>) {
    setSaving(true);
    setError(null);
    try {
      await api(
        "/settings",
        { version: settings.data.version, ...patch },
        "PATCH",
      );
      await settings.refetch();
      await readiness.refetch();
    } catch (failure) {
      setError(failure);
    } finally {
      setSaving(false);
    }
  }
  async function selectRole(key: (typeof roleKeys)[number], value: string) {
    if (key === "text_response") {
      await updateSettings({ text_deployment_id: value || null });
    } else {
      setOverrides((current) => {
        const next = { ...current };
        if (value) next[queryFields[key]] = value;
        else delete next[queryFields[key]];
        return next;
      });
    }
  }
  const gatewayDown = data?.gateway.status === "unavailable";
  const startReason = manualActive
    ? "Finish or cancel the manual input before starting a voice conversation."
    : readiness.isPending
      ? "Checking the model connection before microphone capture can start."
      : readiness.error
        ? "Connection status could not be checked. Retry the connection check."
        : gatewayDown
          ? "The DGX Foundation gateway is unreachable. Restore its connection, then click Check connection."
          : !data?.can_start_voice
            ? "Voice is not ready. The connection panel lists what needs attention."
            : "";

  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">VOICE CONVERSATION / LIVE ACTIVITY</span>
          <h1>Agent playground</h1>
          <p>
            Talk through your microphone, read the agent’s response, and follow
            each processing step here.
          </p>
        </div>
        <button
          disabled={controlsLocked || saving}
          onClick={async () => {
            try {
              selectSession((await api("/sessions", {})).id);
              await client.invalidateQueries();
            } catch (failure) {
              setError(failure);
            }
          }}
        >
          <Plus size={14} />
          New session
        </button>
      </div>
      <ErrorBox error={error || readiness.error} />
      <Panel
        title="Connection"
        action={
          <button
            disabled={controlsLocked || readiness.isFetching}
            onClick={() => void refresh()}
          >
            <RefreshCw size={14} />
            {readiness.isFetching ? "Checking…" : "Check connection"}
          </button>
        }
      >
        <div className="voice-connection">
          <div className="row between">
            <strong>
              {gatewayDown
                ? "DGX model connection unavailable"
                : data?.gateway.status === "connected"
                  ? "Foundation gateway reachable"
                  : "Checking Foundation gateway"}
            </strong>
            <Badge>{data?.gateway.status ?? "checking"}</Badge>
          </div>
          <p>
            {gatewayDown
              ? "The studio is running on this Mac, but it cannot reach the Foundation gateway. No model inventory is available, so microphone capture cannot start."
              : (data?.gateway.reason ??
                "Checking the configured gateway and required model roles.")}
          </p>
          {data && !gatewayDown && (
            <div className="voice-role-list">
              {roleKeys.map((key) => {
                const role = data.roles[key];
                return (
                  <div className="service" key={key}>
                    <span>{role.label}</span>
                    <span>{role.name ?? role.reason}</span>
                    <Badge>
                      {role.status === "ready"
                        ? role.inference_status === "verified"
                          ? "inference verified"
                          : "registry ready · inference unverified"
                        : role.status.replaceAll("_", " ")}
                    </Badge>
                  </div>
                );
              })}
            </div>
          )}
          {data?.coordination.status === "unavailable" && (
            <div className="notice padded">
              <strong>Task responses are blocked by coordination.</strong>
              <p>{data.coordination.reason}</p>
              <button
                disabled={controlsLocked || saving || !settings.data}
                onClick={() =>
                  void updateSettings({ event_transport: "inprocess" })
                }
              >
                Use standalone coordination
              </button>
            </div>
          )}
          {data && !gatewayDown && data.blocking_reasons.length > 0 && (
            <ul>
              {data.blocking_reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
          {data && (
            <p className="caption">
              This check reads gateway health and model registry metadata. It
              does not run inference. Successful requests are reported
              separately.
            </p>
          )}
        </div>
      </Panel>
      {settings.data?.context_provider === "fixture" && (
        <div className="notice padded">
          <strong>Developer test context is active: Travel fixture.</strong>
          <p>
            This synthetic fixture is being supplied to requests. Remove it for
            ordinary conversations.
          </p>
          <button
            disabled={controlsLocked || saving}
            onClick={() => void updateSettings({ context_provider: "empty" })}
          >
            Remove test context
          </button>
        </div>
      )}
      <ContinuousVoice
        understandingId={profile.understanding}
        profile={{ vad: profile.vad, turn: profile.turn }}
        blockedReason={startReason}
        onActiveChange={onActiveChange}
      />
      <div className="voice-conversation-grid">
        <AssistantResponses session={session} />
        <VoiceActivity session={session} />
      </div>
      <details className="developer-tools">
        <summary>
          Developer tools: configuration, typed input and manual recording
        </summary>
        <p className="padded">
          These controls are for isolated input experiments and explicit model
          selection. The microphone conversation above uses the listed
          compatible role IDs, pinned when the call starts.
        </p>
        <Panel title="Advanced voice configuration">
          <div className="settings-form">
            <label>
              Conversation session
              <select
                disabled={controlsLocked}
                value={session}
                onChange={(event) => selectSession(event.target.value)}
              >
                <option value="">Create on first input</option>
                {sessions.data?.map((item: { id: string; status: string }) => (
                  <option value={item.id} key={item.id}>
                    {item.id.slice(0, 12)} · {item.status}
                  </option>
                ))}
              </select>
            </label>
            {data &&
              roleKeys.map((key) => {
                const role: Role = data.roles[key];
                return (
                  <label key={key}>
                    {role.label} deployment
                    <select
                      aria-label={`${role.label} deployment`}
                      disabled={
                        controlsLocked || saving || !(role.options ?? []).length
                      }
                      value={role.deployment_id ?? ""}
                      onChange={(event) =>
                        void selectRole(key, event.target.value)
                      }
                    >
                      <option value="">
                        {(role.options ?? []).length
                          ? "Choose a compatible deployment"
                          : "No compatible deployments available"}
                      </option>
                      {(role.options ?? []).map((option) => (
                        <option
                          key={option.deployment_id}
                          value={option.deployment_id}
                        >
                          {option.name} · {option.deployment_id}
                        </option>
                      ))}
                    </select>
                  </label>
                );
              })}
          </div>
          <button
            disabled={controlsLocked}
            onClick={() => useStudio.getState().go("Settings")}
          >
            Open all settings
          </button>
        </Panel>
        <ManualPlayground
          embedded
          inputBlocked={active}
          onActivityChange={setManualActive}
        />
        <Json
          value={data}
          title="Connection checks and exact role identities"
        />
      </details>
      {session && (
        <Panel title="Committed understanding">
          <div className="turns">
            {(turns.data ?? []).map((turn: Turn) => (
              <article className="turn" key={turn.turn_id}>
                <div className="row between">
                  <h3>{turn.semantic.intent}</h3>
                  <Badge>committed</Badge>
                </div>
                <p>{turn.semantic.objectives.join(" · ")}</p>
                <button
                  disabled={controlsLocked}
                  onClick={() =>
                    useStudio.getState().selectTrace(turn.trace_id)
                  }
                >
                  Inspect trace
                </button>
                <details>
                  <summary>Understanding details</summary>
                  <Json value={turn} />
                </details>
              </article>
            ))}
          </div>
        </Panel>
      )}
    </>
  );
}
