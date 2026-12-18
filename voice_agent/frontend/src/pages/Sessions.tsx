import { useRef, useState } from "react";
import { api } from "../api";
import { readWav } from "../audio";
import { useQueryClient } from "@tanstack/react-query";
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
export function Sessions() {
  const sessions = useData("/sessions"),
    traces = useData("/traces"),
    fixtures = useData("/audio-fixtures");
  const query = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [name, setName] = useState("");
  const [approved, setApproved] = useState(false);
  const [deployment, setDeployment] = useState("");
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState(""),
    [error, setError] = useState<unknown>();
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">HISTORICAL RECORDS</span>
          <h1>Sessions & replay</h1>
          <p>
            Trace playback uses captured events. Re-run creates new IDs with
            current configuration.
          </p>
        </div>
      </div>
      <input
        aria-label="Search sessions"
        placeholder="Search session or request ID…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      <ErrorBox error={error || traces.error || fixtures.error} />
      <Panel title="Retained evaluation audio fixtures">
        <div className="padded stack">
          <p>
            Live microphone input and ordinary uploads are not retained. This
            separate research store persists only a recording you explicitly
            approve below. Playback is the original retained input, never
            assistant speech.
          </p>
          <div className="toolbar">
            <label>
              Fixture name
              <input
                maxLength={80}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <label>
              Approved PCM WAV
              <input
                ref={fileInput}
                type="file"
                accept=".wav,audio/wav"
                disabled={busy}
                onChange={(event) => {
                  const selected = event.target.files?.[0];
                  setFile(selected);
                  if (selected) setName(selected.name.slice(0, 80));
                  setApproved(false);
                }}
              />
            </label>
          </div>
          <label className="row">
            <input
              type="checkbox"
              checked={approved}
              disabled={busy}
              onChange={(event) => setApproved(event.target.checked)}
            />
            I approve retaining this evaluation recording in local SQLite
            storage.
          </label>
          <button
            disabled={busy || !approved || !file || !name.trim()}
            onClick={async () => {
              if (!file) return;
              setBusy(true);
              setError(null);
              try {
                await api("/audio-fixtures", {
                  name: name.trim(),
                  audio: await readWav(file),
                  approved: true,
                });
                setFile(undefined);
                setName("");
                setApproved(false);
                if (fileInput.current) fileInput.current.value = "";
                await fixtures.refetch();
              } catch (failure) {
                setError(failure);
              } finally {
                setBusy(false);
              }
            }}
          >
            Store approved fixture
          </button>
          <ModelSelect
            disabled={busy}
            value={deployment}
            onChange={setDeployment}
          />
          {fixtures.data?.length ? (
            fixtures.data.map((fixture: any) => (
              <article className="turn" key={fixture.id}>
                <div className="row between">
                  <h3>{fixture.name}</h3>
                  <Badge>Explicitly retained</Badge>
                </div>
                <p className="caption">
                  {fixture.duration.toFixed(2)} s · {fixture.created_at}
                </p>
                <audio
                  controls
                  preload="none"
                  aria-label={`Original evaluation input: ${fixture.name}`}
                  src={`/api/v1/audio-fixtures/${fixture.id}/audio`}
                />
                <button
                  disabled={busy || !deployment}
                  onClick={async () => {
                    setBusy(true);
                    setError(null);
                    try {
                      const result = await api(
                        `/audio-fixtures/${fixture.id}/runs`,
                        { deployment_id: deployment },
                      );
                      await query.invalidateQueries();
                      useStudio.getState().selectTrace(result.trace_id);
                    } catch (failure) {
                      setError(failure);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Re-run retained audio as new execution
                </button>
              </article>
            ))
          ) : (
            <Empty title="No retained evaluation audio">
              Recordings only appear after explicit retention approval.
            </Empty>
          )}
        </div>
      </Panel>
      <Panel title="Execution history">
        {traces.data?.length ? (
          <table>
            <thead>
              <tr>
                <th>Session</th>
                <th>Request</th>
                <th>Status</th>
                <th>Replay</th>
              </tr>
            </thead>
            <tbody>
              {traces.data
                .filter((t: any) => JSON.stringify(t).includes(search))
                .map((t: any) => (
                  <tr key={t.id}>
                    <td className="mono">{t.session_id.slice(0, 12)}</td>
                    <td className="mono">{t.request_id.slice(0, 12)}</td>
                    <td>
                      <Badge>{t.status}</Badge>
                    </td>
                    <td>
                      <div className="row">
                        <button
                          onClick={() => useStudio.getState().selectTrace(t.id)}
                        >
                          Trace playback
                        </button>
                        <button
                          disabled={busy || !t.input.replay_available}
                          title={
                            t.input.replay_available
                              ? "Run retained redacted text with current settings"
                              : "Raw audio was not retained"
                          }
                          onClick={async () => {
                            setBusy(true);
                            setError(null);
                            try {
                              const r = await api("/replay", {
                                trace_id: t.id,
                                mode: "rerun",
                              });
                              useStudio.getState().selectTrace(r.trace_id);
                            } catch (e) {
                              setError(e);
                            } finally {
                              setBusy(false);
                            }
                          }}
                        >
                          Re-run input
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        ) : (
          <Empty title="No historical executions">
            Sessions and traces appear after an input is submitted.
          </Empty>
        )}
      </Panel>
      <Json value={sessions.data ?? []} title="Session records" />
    </>
  );
}
