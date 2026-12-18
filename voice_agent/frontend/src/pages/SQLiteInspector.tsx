import { useState } from "react";
import { useStudio } from "../store";
import { Empty, ErrorBox, Json, Panel, useData } from "../ui";

type TableInfo = {
  name: string;
  row_count: number;
  columns: unknown[];
  sql: string;
};
export function SQLiteInspector() {
  const schema = useData("/storage/tables");
  const [table, setTable] = useState("");
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Record<string, unknown>>();
  const active = table || schema.data?.tables?.[0]?.name || "sessions";
  const records = useData(
    `/storage/records?table=${encodeURIComponent(active)}&offset=${offset}&limit=25`,
  );
  const tables: TableInfo[] = schema.data?.tables ?? [];
  const rows: Record<string, unknown>[] = records.data?.rows ?? [];
  const columns = rows.length ? Object.keys(rows[0]) : [];
  const trace =
    typeof selected?.trace_id === "string" ? selected.trace_id : undefined;
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">AUTHORITATIVE SQLITE / READ ONLY</span>
          <h1>SQLite inspector</h1>
          <p>
            Browse approved application tables, schema constraints and persisted
            record versions.
          </p>
        </div>
        <button
          onClick={() => {
            void schema.refetch();
            void records.refetch();
          }}
        >
          Refresh database
        </button>
      </div>
      <ErrorBox error={schema.error || records.error} />
      <div className="toolbar">
        <label>
          Approved table
          <select
            value={active}
            onChange={(event) => {
              setTable(event.target.value);
              setOffset(0);
              setSelected(undefined);
            }}
          >
            {tables.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name} · {item.row_count} rows
              </option>
            ))}
          </select>
        </label>
        <input
          aria-label="Filter records"
          placeholder="Filter records on this page…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      <Panel title={`Database · ${schema.data?.database ?? "checking"}`}>
        <Json
          value={tables.find((item) => item.name === active)}
          title="Approved schema / columns / primary keys / uniqueness constraints"
        />
      </Panel>
      <Panel
        title={`${active || "Records"} · ${records.data?.total ?? 0} total`}
      >
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Inspect</th>
                {columns.map((column) => (
                  <th key={column}>{column}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows
                .filter((row) =>
                  JSON.stringify(row)
                    .toLowerCase()
                    .includes(search.toLowerCase()),
                )
                .map((row, index) => (
                  <tr key={index}>
                    <td>
                      <button onClick={() => setSelected(row)}>
                        Open record
                      </button>
                    </td>
                    {columns.map((column) => (
                      <td key={column} className="record-cell">
                        {typeof row[column] === "string"
                          ? String(row[column]).slice(0, 140)
                          : JSON.stringify(row[column])?.slice(0, 140)}
                      </td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        {!rows.length && (
          <Empty title="No persisted records">
            This approved table has no rows on the selected page.
          </Empty>
        )}
        <div className="row padded">
          <button
            disabled={!offset}
            onClick={() => setOffset(Math.max(0, offset - 25))}
          >
            Previous page
          </button>
          <span className="caption">Offset {offset} · 25 records per page</span>
          <button
            disabled={offset + 25 >= (records.data?.total ?? 0)}
            onClick={() => setOffset(offset + 25)}
          >
            Next page
          </button>
        </div>
      </Panel>
      {selected && (
        <Panel
          title="Authoritative record"
          action={
            trace && (
              <button onClick={() => useStudio.getState().selectTrace(trace)}>
                Open originating trace
              </button>
            )
          }
        >
          <Json value={selected} title="Complete persisted record" />
          <div className="row padded">
            <button onClick={() => useStudio.getState().go("Redis Explorer")}>
              Inspect related live projections
            </button>
            <span className="caption">
              Redis may lag SQLite. No projection consistency is inferred from a
              single independent refresh.
            </span>
          </div>
        </Panel>
      )}
    </>
  );
}
