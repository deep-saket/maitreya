import { useState } from "react";
import { Badge, Empty, ErrorBox, Json, Panel, useData } from "../ui";
import { useStudio } from "../store";

type RedisKey = {
  key: string;
  type: string;
  ttl: number;
  value: unknown;
  updated_at: string | null;
};
type RedisStream = {
  key: string;
  length: number;
  messages: unknown[];
  groups: unknown[];
  pending: unknown;
};
export function RedisExplorer() {
  const [prefix, setPrefix] = useState("voiceagent:v1:");
  const [cursor, setCursor] = useState("0");
  const [history, setHistory] = useState<string[]>([]);
  const [kind, setKind] = useState("all");
  const [search, setSearch] = useState("");
  const status = useData("/redis/status"),
    keys = useData(
      `/redis/keys?cursor=${encodeURIComponent(cursor)}&prefix=${encodeURIComponent(prefix)}`,
    ),
    streams = useData("/redis/streams");
  const [selected, setSelected] = useState<RedisKey>();
  const items: RedisKey[] = keys.data?.keys ?? [];
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">APPROVED NAMESPACES / READ ONLY</span>
          <h1>Redis explorer</h1>
          <p>
            Inspect live projections and stream delivery. SQLite remains
            authoritative for durable records.
          </p>
        </div>
        <button
          onClick={() => {
            void status.refetch();
            void keys.refetch();
            void streams.refetch();
          }}
        >
          Refresh Redis
        </button>
      </div>
      <ErrorBox
        error={
          status.error || keys.error || streams.error || status.data?.error
        }
      />
      <Panel
        title="Redis server"
        action={
          <Badge>{status.data?.connected ? "connected" : "unavailable"}</Badge>
        }
      >
        <Json
          value={status.data}
          title="Connection / server / version / memory / errors"
        />
        {!status.data?.connected && (
          <p className="notice padded">
            Redis is unavailable. Projections and stream inspection require the
            configured local server. No successful delivery is implied.
          </p>
        )}
      </Panel>
      <div className="toolbar">
        <label>
          Approved application prefix
          <input
            value={prefix}
            onChange={(event) => {
              setPrefix(event.target.value);
              setCursor("0");
              setHistory([]);
            }}
          />
        </label>
        <input
          aria-label="Search Redis keys"
          placeholder="Search this key page…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <label>
          Data type
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            <option value="all">All types</option>
            {[...new Set(items.map((item) => item.type))].map((type) => (
              <option key={type}>{type}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="grid two">
        <Panel title="Application keys">
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Key</th>
                  <th>Type</th>
                  <th>TTL</th>
                  <th>Last application update</th>
                </tr>
              </thead>
              <tbody>
                {items
                  .filter(
                    (item) =>
                      (kind === "all" || item.type === kind) &&
                      item.key.includes(search),
                  )
                  .map((item) => (
                    <tr key={item.key}>
                      <td>
                        <button onClick={() => setSelected(item)}>
                          {item.key}
                        </button>
                      </td>
                      <td>{item.type}</td>
                      <td>
                        {item.ttl === -1
                          ? "No expiry"
                          : item.ttl === -2
                            ? "Expired"
                            : `${item.ttl}s`}
                      </td>
                      <td>{item.updated_at ?? "Unknown"}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          {!items.length && (
            <Empty title="No application keys returned">
              Refresh after a real session event. The backend restricts all
              inspection to approved namespaces.
            </Empty>
          )}
          <div className="row padded">
            <button
              disabled={!history.length}
              onClick={() => {
                setCursor(history.at(-1) ?? "0");
                setHistory(history.slice(0, -1));
              }}
            >
              Previous page
            </button>
            <span className="caption">Cursor {cursor}</span>
            <button
              disabled={!keys.data || String(keys.data.cursor) === "0"}
              onClick={() => {
                setHistory([...history, cursor]);
                setCursor(String(keys.data.cursor));
              }}
            >
              Next page
            </button>
          </div>
        </Panel>
        <Panel title="Key inspector">
          {selected ? (
            <>
              <Json value={selected} title="Value / TTL / recorded timestamp" />
              <p className="notice padded">
                Unknown update timestamps stay unknown. Projections are
                inspected here; agent state changes use the validated
                orchestration APIs.
              </p>
              <button
                className="padded"
                onClick={() => useStudio.getState().go("SQLite Inspector")}
              >
                Compare authoritative SQLite records
              </button>
            </>
          ) : (
            <Empty title="Select an application key">
              Inspect value, type, TTL and recorded metadata.
            </Empty>
          )}
        </Panel>
      </div>
      <Panel title="Application streams">
        {(streams.data?.streams ?? []).map((stream: RedisStream) => (
          <div key={stream.key} className="stream-record">
            <div className="row padded">
              <strong className="mono">{stream.key}</strong>
              <Badge>{stream.length} messages</Badge>
            </div>
            <Json
              value={stream}
              title="Entries / IDs / payloads / consumer groups / pending acknowledgments"
            />
          </div>
        ))}
        {!streams.data?.streams?.length && (
          <Empty title="No observable streams">
            No stream entries or consumer delivery state have been returned by
            Redis.
          </Empty>
        )}
      </Panel>
    </>
  );
}
