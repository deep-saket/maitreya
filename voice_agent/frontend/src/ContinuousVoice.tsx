import { AssistantPlayback } from "./AssistantPlayback";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, Radio, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Capture } from "./audio";
import { useStudio } from "./store";

type Connection = {
  measuredPlayback?: string;
  playback?: AssistantPlayback;
  socket?: WebSocket;
  capture?: Capture;
  sequence: number;
  session: string;
  model: string;
  ready: boolean;
};

export function ContinuousVoice({
  understandingId,
  onActiveChange,
  profile,
  blockedReason,
  archiveCall = false,
  retainAudio = false,
  progressiveReplies = true,
  onCallStarted,
}: {
  understandingId: string;
  onActiveChange?: (active: boolean) => void;
  profile?: { vad: string; turn: string };
  blockedReason?: string;
  archiveCall?: boolean;
  retainAudio?: boolean;
  progressiveReplies?: boolean;
  onCallStarted?: (id: string) => void;
}) {
  const models = useQuery({
    queryKey: ["/models"],
    queryFn: () => api("/models"),
  });
  const selectedSession = useStudio((state) => state.session);
  const [vad, setVad] = useState("");
  const [turn, setTurn] = useState("");
  const selectedVad = profile?.vad ?? vad;
  const selectedTurn = profile?.turn ?? turn;
  const [status, setStatus] = useState("idle");
  const [level, setLevel] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [speakReplies, setSpeakReplies] = useState(true);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [speakerNotice, setSpeakerNotice] = useState("");
  const [effectiveProgressive, setEffectiveProgressive] = useState<
    boolean | null
  >(null);
  const [muted, setMuted] = useState(false);
  const [simulation, setSimulation] = useState(false);
  const [error, setError] = useState("");
  const [clarification, setClarification] = useState("");
  const [latest, setLatest] = useState<any>();
  const [callSession, setCallSession] = useState("");
  const current = useRef<Connection | null>(null);
  const query = useQueryClient();
  const active = !["idle", "failed"].includes(status);

  function release(connection: Connection) {
    connection.playback?.close();
    if (connection.socket) {
      connection.socket.onopen = null;
      connection.socket.onmessage = null;
      connection.socket.onclose = null;
      connection.socket.onerror = null;
      connection.socket.close();
    }
    connection.capture?.discard();
    void connection.capture?.close();
  }
  function refreshCall() {
    if (archiveCall) {
      void query.invalidateQueries({ queryKey: ["/calls"] });
      void query.invalidateQueries({ queryKey: ["call-detail"] });
    }
  }
  function stop(finalStatus = "idle", message = "") {
    const connection = current.current;
    current.current = null;
    if (connection) {
      if (
        archiveCall &&
        finalStatus === "idle" &&
        !message &&
        connection.socket?.readyState === WebSocket.OPEN
      ) {
        connection.playback?.stop();
        connection.socket.send(JSON.stringify({ type: "end" }));
      }
      release(connection);
      refreshCall();
    }
    setStatus(finalStatus);
    setEffectiveProgressive(null);
    setError(message);
    setClarification("");
    setLevel(0);
    setMuted(false);
    setSimulation(false);
  }
  useEffect(
    () => () => {
      const connection = current.current;
      current.current = null;
      if (connection) release(connection);
    },
    [],
  );
  useEffect(() => {
    onActiveChange?.(active);
  }, [active, onActiveChange]);
  useEffect(() => {
    const connection = current.current;
    if (
      connection &&
      ((connection.session && selectedSession !== connection.session) ||
        connection.model !== understandingId)
    )
      stop(
        "idle",
        "Call ended because the selected session or understanding deployment changed.",
      );
  }, [selectedSession, understandingId]);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [active]);

  async function start() {
    if (current.current) return;
    const connection: Connection = {
      sequence: 0,
      session: archiveCall ? "" : selectedSession,
      model: understandingId,
      ready: false,
    };
    current.current = connection;
    setSpeakerNotice("");
    setSpeakerMuted(false);
    if (archiveCall && speakReplies) {
      try {
        connection.playback = new AssistantPlayback((measurement) => {
          if (connection.socket?.readyState === WebSocket.OPEN)
            connection.socket.send(
              JSON.stringify({
                type: "assistant_playback_progress",
                ...measurement,
              }),
            );
        });
        void connection.playback.warm().catch(() => {
          if (current.current === connection)
            setSpeakerNotice(
              "Audio playback couldn’t start. Replies will still appear as text.",
            );
        });
      } catch {
        setSpeakerNotice(
          "Audio playback is unavailable. Replies will still appear as text.",
        );
      }
    }
    setError("");
    setSeconds(0);
    setLatest(null);
    setSimulation(false);
    setMuted(false);
    setStatus("connecting");
    try {
      if (!connection.session) {
        const session = (await api("/sessions", {})).id;
        if (current.current !== connection) return;
        connection.session = session;
        useStudio.getState().selectSession(session);
        void query.invalidateQueries({ queryKey: ["/sessions"] });
      }
      if (current.current !== connection) return;
      setCallSession(connection.session);
      const socket = new WebSocket(
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/v1/ws/voice/${connection.session}`,
      );
      connection.socket = socket;
      socket.onopen = () => {
        if (current.current === connection)
          socket.send(
            JSON.stringify({
              type: "start",
              vad_id: selectedVad,
              turn_id: selectedTurn,
              understanding_id: connection.model,
              progressive_replies: progressiveReplies,
              ...(archiveCall
                ? {
                    archive_call: true,
                    speak_replies: speakReplies && !!connection.playback,
                  }
                : {}),
              ...(retainAudio ? { retain_call: true } : {}),
            }),
          );
      };
      socket.onmessage = async ({ data }) => {
        if (current.current !== connection) return;
        try {
          const message = JSON.parse(data);
          if (message.type === "ready") {
            if (connection.ready) return;
            connection.ready = true;
            setEffectiveProgressive(
              typeof message.progressive_replies === "boolean"
                ? message.progressive_replies
                : null,
            );
            if (archiveCall) {
              onCallStarted?.(connection.session);
              refreshCall();
            }
            const capture = new Capture();
            connection.capture = capture;
            capture.onFrame = (frame) => {
              if (
                current.current !== connection ||
                socket.readyState !== WebSocket.OPEN
              )
                return;
              if (socket.bufferedAmount > 1280 * 100) {
                stop("failed", "Network backlog exceeded; capture aborted.");
                return;
              }
              let raw = "";
              for (const byte of new Uint8Array(
                frame.buffer,
                frame.byteOffset,
                frame.byteLength,
              ))
                raw += String.fromCharCode(byte);
              socket.send(
                JSON.stringify({
                  type: "frame",
                  sequence: connection.sequence,
                  timestamp_ms: connection.sequence * 40,
                  data: btoa(raw),
                }),
              );
              connection.sequence++;
            };
            setStatus("requesting permission");
            await capture.start((value) => {
              if (current.current === connection) setLevel(value);
            });
            if (current.current !== connection) {
              await capture.close();
              return;
            }
            setStatus("listening");
          } else if (message.type === "assistant_audio") {
            try {
              const scheduleDelay = connection.playback?.push(
                message.playback_id,
                message.sample_rate,
                message.data,
              );
              if (
                typeof scheduleDelay === "number" &&
                connection.measuredPlayback !== message.playback_id &&
                socket.readyState === WebSocket.OPEN
              ) {
                connection.measuredPlayback = message.playback_id;
                socket.send(
                  JSON.stringify({
                    type: "assistant_playback_timing",
                    playback_id: message.playback_id,
                    schedule_delay_ms: scheduleDelay,
                  }),
                );
              }
            } catch {
              connection.playback?.stop();
              setSpeakerNotice(
                "Audio playback failed. The reply is still available as text.",
              );
            }
          } else if (message.type === "assistant_audio_stop") {
            connection.playback?.stop(message.playback_id);
          } else if (message.type === "assistant_audio_done") {
            connection.playback?.done(message.playback_id);
          } else if (message.type === "assistant_audio_unavailable") {
            connection.playback?.stop();
            setSpeakerNotice(
              typeof message.message === "string"
                ? message.message
                : "Assistant speech is unavailable. Replies will still appear as text.",
            );
          } else if (message.type === "voice_status") {
            setLatest(message);
            if (
              ["SPEECH_STARTED", "SPEECH_RESUMED"].includes(message.event_type)
            ) {
              setStatus("speech detected");
              setClarification("");
            }
            if (message.event_type === "SPEECH_STARTED") setError("");
            if (
              message.event_type === "VOICE_CLARIFICATION_NEEDED" &&
              typeof message.text === "string"
            ) {
              setStatus("clarification needed");
              setClarification(message.text);
            }
            if (message.event_type === "VOICE_FINAL_TIMEOUT") {
              setStatus("listening");
              setError(
                message.message ||
                  "I couldn’t finish that turn. Please try again.",
              );
            }
            if (message.event_type === "TURN_CHECK_UNAVAILABLE")
              setStatus("waiting for a longer pause");
            if (message.event_type === "TURN_ABORTED") {
              setStatus("waiting for a pause");
              setError(
                archiveCall
                  ? "That turn was too long and was not submitted. Pause, then try a shorter turn."
                  : "That turn was too long. Nothing was saved. Pause, then try a shorter turn.",
              );
            }
            if (message.event_type === "LISTENING_REARMED")
              setStatus("listening");
            if (message.event_type === "PAUSE_CANDIDATE")
              setStatus("pause detected");
            if (
              ["TURN_CHECK_REQUESTED", "END_OF_TURN_DETECTED"].includes(
                message.event_type,
              )
            )
              setStatus("processing endpoint");
            if (
              [
                "TURN_INCOMPLETE",
                "SILENCE_CONFIRMATION_HELD",
                "SEMANTIC_UNDERSTANDING_HELD",
              ].includes(message.event_type)
            )
              setStatus("listening");
            if (message.event_type === "SILENCE_CONFIRMATION_REQUESTED")
              setStatus("processing endpoint");
          } else if (message.type === "result") {
            setStatus("listening");
            setLatest(message);
            void query.invalidateQueries();
            if (message.error) setError(message.error);
          } else if (message.type === "error")
            stop("failed", message.message || "Voice processing failed.");
        } catch (failure) {
          if (current.current === connection)
            stop(
              "failed",
              failure instanceof Error ? failure.message : String(failure),
            );
        }
      };
      socket.onerror = () => {
        if (current.current === connection)
          stop("failed", "Voice connection failed.");
      };
      socket.onclose = () => {
        if (current.current === connection)
          stop(
            "failed",
            archiveCall
              ? retainAudio
                ? "The connection closed. Check Call history for audio captured before the disconnect."
                : "The connection closed. Microphone audio was discarded; recorded text and processing events remain in Call history."
              : "Voice connection closed. Incomplete audio was discarded.",
          );
      };
    } catch (failure) {
      if (current.current === connection)
        stop(
          "failed",
          failure instanceof Error ? failure.message : String(failure),
        );
    }
  }
  const controlsReady =
    active && current.current?.ready && !!current.current.capture;
  return (
    <section className="panel">
      <header>
        <h2>{profile ? "Talk to the agent" : "Continuous perception call"}</h2>
        <span className="badge">
          {archiveCall
            ? speakReplies
              ? "Voice and text replies"
              : "Voice in · Text out"
            : "Automatic VAD + acoustic turn completion · No assistant speech"}
        </span>
      </header>
      <div className="continuous-body">
        <p>
          {archiveCall
            ? retainAudio
              ? "Start a call and speak naturally. Your microphone input is saved on this Mac. Replies always appear as text and can also play aloud."
              : "Start a call and speak naturally. Replies and processing history are saved; microphone audio is discarded."
            : profile
              ? "Click Start talking, allow microphone access, and speak naturally. Pause when you finish; the agent responds in text below."
              : "Real microphone input stays connected across turns. Speech resumption invalidates uncommitted work. Model scores are not calibrated probabilities."}
        </p>
        <p className="caption" aria-label="Progressive processing status">
          {active && current.current?.ready
            ? effectiveProgressive === null
              ? "The server has not reported the progressive reply setting."
              : effectiveProgressive
                ? "Progressive replies enabled for this call. Chunk understanding and response proposals are recorded in the turn inspector."
                : "Progressive replies disabled for this call. The agent waits for a complete turn."
            : progressiveReplies
              ? "Progressive replies requested: prepare responses from speech chunks, independently of audio recording."
              : "Progressive replies off: wait for a complete turn before preparing a response."}
        </p>
        {!profile && (
          <div className="toolbar">
            {[
              ["VAD deployment", "voice_activity_detection", vad, setVad],
              ["Turn detector", "turn_completion", turn, setTurn],
            ].map(([label, capability, value, set]) => (
              <label key={label as string}>
                {label as string}
                <select
                  disabled={active}
                  value={value as string}
                  onChange={(event) =>
                    (set as (value: string) => void)(event.target.value)
                  }
                >
                  <option value="">Select exact deployment</option>
                  {models.data?.models
                    ?.filter(
                      (model: any) =>
                        model.registry_ready &&
                        model.capabilities.includes(capability),
                    )
                    .map((model: any) => (
                      <option
                        key={model.deployment_id}
                        value={model.deployment_id}
                      >
                        {model.name}
                      </option>
                    ))}
                </select>
              </label>
            ))}
          </div>
        )}
        <div className="row">
          <span className="badge" role="status">
            {status}
          </span>
          <span className="mono">{seconds}s</span>
          <meter
            aria-label="Call microphone level"
            min={0}
            max={1}
            value={level}
          />
          <button
            aria-describedby="voice-start-help"
            disabled={
              active ||
              !!blockedReason ||
              !selectedVad ||
              !selectedTurn ||
              !understandingId
            }
            onClick={start}
          >
            <Radio size={14} />
            {profile ? "Start talking" : "Start automatic call"}
          </button>
          <button disabled={!active} onClick={() => stop()}>
            <Square size={12} />
            End call
          </button>
          <button
            disabled={!controlsReady}
            aria-pressed={muted}
            onClick={() => {
              setMuted(!muted);
              if (current.current?.capture)
                current.current.capture.muted = !muted;
            }}
          >
            <Mic size={12} />
            {muted ? "Unmute call" : "Mute call"}
          </button>
        </div>
        {archiveCall && (
          <div className="row">
            <label>
              <input
                type="checkbox"
                checked={speakReplies}
                disabled={active}
                onChange={(event) => setSpeakReplies(event.target.checked)}
              />
              Speak replies
            </label>
            {active && speakReplies && (
              <button
                aria-pressed={speakerMuted}
                onClick={() => {
                  const next = !speakerMuted;
                  current.current?.playback?.setMuted(next);
                  setSpeakerMuted(next);
                }}
              >
                {speakerMuted ? "Unmute assistant" : "Mute assistant"}
              </button>
            )}
          </div>
        )}
        {speakerNotice && (
          <p className="caption" role="status">
            {speakerNotice}
          </p>
        )}
        {blockedReason && !active && (
          <p id="voice-start-help" className="notice padded">
            {blockedReason}
          </p>
        )}
        {!archiveCall && (
          <p className="caption">
            Session: {callSession || selectedSession || "Created on start"} ·
            Incomplete audio is discarded on disconnect · 30s turn maximum
          </p>
        )}
        {clarification && (
          <p className="notice padded" role="status">
            {clarification}
          </p>
        )}
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        {!archiveCall && (
          <details className="call-diagnostics">
            <summary>Call diagnostics and interruption test</summary>{" "}
            <button
              disabled={!controlsReady}
              aria-pressed={simulation}
              onClick={() => {
                const socket = current.current?.socket;
                if (socket?.readyState !== WebSocket.OPEN) return;
                setSimulation(!simulation);
                socket.send(
                  JSON.stringify({
                    type: "simulated_playback",
                    active: !simulation,
                  }),
                );
              }}
            >
              {simulation ? "Disable" : "Enable"} simulated playback
            </button>
            {latest && (
              <details className="json">
                <summary>Latest observed voice event</summary>
                <pre>{JSON.stringify(latest, null, 2)}</pre>
              </details>
            )}
          </details>
        )}
      </div>
    </section>
  );
}
