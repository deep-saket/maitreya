import { useQuery } from "@tanstack/react-query";
import { Box, Copy, Mic, Radio, Square, Upload } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Capture, readWav, wav } from "./audio";

export function useData(path: string) {
  return useQuery({ queryKey: [path], queryFn: () => api(path) });
}
export function Json({
  value,
  title = "JSON",
}: {
  value: unknown;
  title?: string;
}) {
  return (
    <details className="json" open>
      <summary>
        {title}
        <button
          aria-label="Copy JSON"
          onClick={(e) => {
            e.preventDefault();
            navigator.clipboard.writeText(JSON.stringify(value, null, 2));
          }}
        >
          <Copy size={12} />
        </button>
      </summary>
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <Box size={28} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
export function Badge({ children }: { children: React.ReactNode }) {
  return (
    <span
      className={
        "badge " +
        (children === "implemented" ||
        children === "committed" ||
        children === "completed" ||
        children === "available"
          ? "success"
          : children === "failed"
            ? "danger"
            : "")
      }
    >
      {children}
    </span>
  );
}
export function ErrorBox({ error }: { error: unknown }) {
  return error ? (
    <div role="alert" className="error">
      {error instanceof Error ? error.message : String(error)}
    </div>
  ) : null;
}
export function Panel({
  title,
  children,
  action,
}: {
  title: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <section className="panel">
      <header>
        <h2>{title}</h2>
        {action}
      </header>
      {children}
    </section>
  );
}
export function ModelSelect({
  value,
  onChange,
  capability = "chat",
  disabled = false,
  label = "Foundation deployment",
}: {
  value: string;
  onChange: (id: string) => void;
  capability?: string;
  disabled?: boolean;
  label?: string;
}) {
  const { data } = useData("/models");
  return (
    <label>
      {label}
      <select
        disabled={disabled}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">Select a deployment</option>
        {data?.models
          ?.filter(
            (m: any) => m.registry_ready && m.capabilities.includes(capability),
          )
          .map((m: any) => (
            <option key={m.deployment_id} value={m.deployment_id}>
              {m.name} · {m.deployment_id.slice(0, 8)}
            </option>
          ))}
      </select>
    </label>
  );
}
export function AudioInput({
  onAudio,
  onActivityChange,
  disabled = false,
}: {
  onAudio: (audio: string, boundary: string) => Promise<void>;
  onActivityChange?: (active: boolean) => void;
  disabled?: boolean;
}) {
  const capture = useRef<Capture | null>(null);
  const generation = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState("idle");
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<unknown>();
  const [seconds, setSeconds] = useState(0);
  const [call, setCall] = useState(false);
  const [muted, setMuted] = useState(false);
  const acquiring = [
    "recording",
    "buffer full",
    "requesting permission",
  ].includes(status);
  const working = acquiring || status === "processing";

  useEffect(() => {
    onActivityChange?.(working);
  }, [working, onActivityChange]);
  useEffect(() => () => onActivityChange?.(false), [onActivityChange]);

  useEffect(
    () => () => {
      generation.current += 1;
      const current = capture.current;
      capture.current = null;
      current?.discard();
      void current?.close();
    },
    [],
  );
  useEffect(() => {
    if (status !== "recording") return;
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [status]);

  async function start(continuous = false) {
    if (capture.current || disabled) return;
    const operation = ++generation.current;
    const current = new Capture();
    capture.current = current;
    current.onLimit = () => {
      if (generation.current !== operation) return;
      setCall(false);
      setStatus("buffer full");
      setSeconds(30);
      setLevel(0);
      setError(
        new Error(
          "30-second buffer limit reached. Process or cancel this turn.",
        ),
      );
    };
    setError(null);
    setCall(continuous);
    setMuted(false);
    setStatus("requesting permission");
    setSeconds(0);
    try {
      await current.start(setLevel);
      if (generation.current !== operation) return;
      setStatus("recording");
    } catch (failure) {
      await current.close();
      if (generation.current !== operation) return;
      capture.current = null;
      setError(failure);
      setStatus("failed");
      setCall(false);
    }
  }
  async function finish() {
    const current = capture.current;
    if (!current || !["recording", "buffer full"].includes(status)) return;
    const operation = generation.current;
    const continueCapture = call && status === "recording";
    const audio = wav(current.take());
    if (!continueCapture) {
      capture.current = null;
      await current.close();
      setLevel(0);
    }
    setStatus("processing");
    setError(null);
    try {
      await onAudio(audio, "manual_stop");
      if (generation.current !== operation) return;
      if (continueCapture && !current.active) {
        setStatus("buffer full");
        setSeconds(30);
      } else {
        setStatus(continueCapture ? "recording" : "committed");
        setSeconds(0);
      }
    } catch (failure) {
      current.discard();
      await current.close();
      if (generation.current !== operation) return;
      capture.current = null;
      setError(failure);
      setStatus("failed");
      setCall(false);
      setLevel(0);
    }
  }
  async function cancel() {
    generation.current += 1;
    const current = capture.current;
    capture.current = null;
    current?.discard();
    setStatus("idle");
    setCall(false);
    setMuted(false);
    setLevel(0);
    setSeconds(0);
    setError(null);
    await current?.close();
  }
  return (
    <div className="audio-controls">
      <div className="row">
        <Badge>{status}</Badge>
        <span className="mono">{seconds}s / 30s</span>
        <meter min={0} max={1} value={level} aria-label="Microphone level" />
        <span className="caption">
          VAD probability: unavailable in manual capture
        </span>
      </div>
      <div className="row">
        <button disabled={disabled || working} onClick={() => start()}>
          <Mic size={14} />
          Record
        </button>
        <button
          disabled={disabled || !["recording", "buffer full"].includes(status)}
          onClick={finish}
        >
          <Square size={12} />
          {call ? "Commit this turn" : "Stop & process"}
        </button>
        <button
          disabled={!acquiring || status === "processing"}
          onClick={cancel}
        >
          Cancel / end
        </button>
        <button disabled={disabled || working} onClick={() => start(true)}>
          <Radio size={14} />
          Start perception call
        </button>
        {call && (
          <button
            disabled={status !== "recording"}
            aria-pressed={muted}
            onClick={() => {
              setMuted(!muted);
              if (capture.current) capture.current.muted = !muted;
            }}
          >
            {muted ? "Unmute" : "Mute"}
          </button>
        )}
        <button
          disabled={disabled || working}
          onClick={() => fileInput.current?.click()}
        >
          <Upload size={14} />
          Upload PCM WAV
        </button>
        <input
          ref={fileInput}
          hidden
          type="file"
          accept=".wav,audio/wav"
          aria-label="Upload PCM WAV file"
          disabled={disabled || working}
          onChange={async (event) => {
            const input = event.currentTarget;
            const file = input.files?.[0];
            input.value = "";
            if (!file) return;
            setStatus("processing");
            setError(null);
            const operation = generation.current;
            try {
              await onAudio(await readWav(file), "upload");
              if (generation.current === operation) setStatus("committed");
            } catch (failure) {
              if (generation.current === operation) {
                setError(failure);
                setStatus("failed");
              }
            }
          }}
        />
        <button disabled>Assistant speech unavailable</button>
      </div>
      {call && (
        <p className="notice">
          Perception only · manual turn boundaries. Finish each turn explicitly;
          microphone stays open between turns. Automatic endpointing is
          available in the separate continuous-call panel.
        </p>
      )}
      <ErrorBox error={error} />
    </div>
  );
}
