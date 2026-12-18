import { Background, Controls, MiniMap, ReactFlow } from "@xyflow/react";
import { ChevronRight, Maximize2 } from "lucide-react";
import { useRef, useState } from "react";
import { useStudio } from "../store";
import { api } from "../api";

import { Badge, Empty, ErrorBox, Json, useData } from "../ui";
export function Architecture() {
  const [level, setLevel] = useState("system"),
    [selected, setSelected] = useState<any>(),
    [search, setSearch] = useState(""),
    [edgeType, setEdgeType] = useState("all"),
    [source, setSource] = useState<any>(),
    [operationError, setOperationError] = useState<unknown>();
  function navigate(next: string) {
    setLevel(next);
    setSelected(null);
    setSource(undefined);
    setEdgeType("all");
    setSearch("");
    setOperationError(null);
  }
  const { data, error } = useData(
    level === "graph" || level === "orchestration"
      ? level === "graph"
        ? "/graphs/understanding"
        : "/graphs/orchestration"
      : `/architecture?level=${level}`,
  );
  const ref = useRef<HTMLDivElement>(null);
  const nodes = (data?.nodes ?? [])
    .filter((n: any) => n.label.toLowerCase().includes(search.toLowerCase()))
    .map((n: any, i: number) => ({
      id: n.id,
      position: { x: (i % 4) * 235, y: Math.floor(i / 4) * 135 },
      data: {
        label: (
          <>
            <strong>{n.label}</strong>
            <small>{n.status ?? "actual graph node"}</small>
          </>
        ),
      },
      className:
        n.status === "planned" || n.status === "unavailable" ? "planned" : "",
    }));
  const ids = new Set(nodes.map((n: any) => n.id));
  const edges = (data?.edges ?? [])
    .filter(
      (e: any) =>
        ids.has(e.source) &&
        ids.has(e.target) &&
        (edgeType === "all" || e.label === edgeType),
    )
    .map((e: any, i: number) => ({
      ...e,
      id: String(i),
      animated: false,
      style: { stroke: e.conditional ? "#728aab" : "#555" },
      label: e.label,
    }));
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">ARCHITECTURE REGISTRY V1</span>
          <h1>Architecture explorer</h1>
          <p>
            Conceptual system relationships and the actual compiled execution
            graph.
          </p>
        </div>
        <button
          onClick={async () => {
            try {
              await ref.current?.requestFullscreen();
            } catch (failure) {
              setOperationError(failure);
            }
          }}
        >
          <Maximize2 size={14} />
          Fullscreen
        </button>
      </div>
      <div className="toolbar">
        <button
          onClick={() => {
            navigate("system");
          }}
        >
          System
        </button>
        <ChevronRight size={14} />
        <button
          onClick={() => {
            navigate("module-1");
          }}
        >
          Module 1
        </button>
        <ChevronRight size={14} />
        <button
          onClick={() => {
            navigate("graph");
          }}
        >
          Actual LangGraph
        </button>
        <button onClick={() => navigate("module-2")}>Module 2</button>
        <button onClick={() => navigate("module-3")}>Module 3</button>
        <button onClick={() => navigate("orchestration")}>
          Task LangGraph
        </button>
        <input
          aria-label="Search nodes"
          placeholder="Search nodes…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          aria-label="Edge filter"
          value={edgeType}
          onChange={(e) => setEdgeType(e.target.value)}
        >
          <option value="all">All relationships</option>
          {Array.from(
            new Set<string>((data?.edges ?? []).map((e: any) => e.label)),
          ).map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </div>
      <ErrorBox error={operationError || error} />
      <div className="graph-layout" ref={ref}>
        <div className="graph">
          <div className="graph-caption">
            <Badge>{data?.kind}</Badge>
            <span>
              Click a node to inspect · Double-click Module 1 to drill down
            </span>
          </div>
          <ReactFlow
            key={level + search}
            nodes={nodes}
            edges={edges}
            fitView
            colorMode="dark"
            onNodeClick={(_, n) => {
              setSource(undefined);
              setSelected(data.nodes.find((v: any) => v.id === n.id));
            }}
            onNodeDoubleClick={(_, n) => {
              if (["module-1", "module-2", "module-3"].includes(n.id)) {
                navigate(n.id);
              }
            }}
          >
            <Background color="#292929" gap={20} />
            <Controls />
            <MiniMap nodeColor="#454545" maskColor="#0a0a0aaa" />
          </ReactFlow>
        </div>
        <aside className="inspector">
          <span className="eyebrow">COMPONENT INSPECTOR</span>
          {selected ? (
            <>
              <h2>{selected.label}</h2>
              <Badge>{selected.status ?? "actual graph node"}</Badge>
              <p>{selected.description}</p>
              {selected.id === "module-1" && (
                <button
                  onClick={() => {
                    navigate("module-1");
                  }}
                >
                  Open Module 1 <ChevronRight size={14} />
                </button>
              )}
              <Json value={selected} title="Registry metadata" />
              <button
                disabled={["__start__", "__end__"].includes(selected.id)}
                onClick={async () => {
                  try {
                    setSource(
                      await api(`/source/${encodeURIComponent(selected.id)}`),
                    );
                    setOperationError(null);
                  } catch (failure) {
                    setOperationError(failure);
                  }
                }}
              >
                Inspect source reference
              </button>
              {source && (
                <details className="json" open>
                  <summary>{source.path}</summary>
                  <pre>{source.content}</pre>
                </details>
              )}
              <button
                onClick={() => {
                  useStudio.getState().go("Documentation");
                  sessionStorage.setItem(
                    "studio-doc",
                    selected.documentation ?? "langgraph-execution",
                  );
                }}
              >
                Open documentation
              </button>
            </>
          ) : (
            <Empty title="Select a component">
              Inspect contracts, ownership, status, source and documentation.
            </Empty>
          )}
        </aside>
      </div>
    </>
  );
}
