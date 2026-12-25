import {
  QueryClient,
  QueryClientProvider,
  useQueryClient,
} from "@tanstack/react-query";
import {
  Activity,
  AudioLines,
  BookOpen,
  Box,
  ChevronRight,
  Circle,
  Database,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Menu,
  PanelLeftClose,
  Settings2,
  Workflow,
  ListChecks,
  Library,
  FileCode2,
  Server,
  Puzzle,
} from "lucide-react";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { useStudio } from "./store";

import "@xyflow/react/dist/style.css";
import { Architecture } from "./pages/Architecture";
import { Debugger } from "./pages/Debugger";
import { Documentation } from "./pages/Documentation";
import { Evaluation } from "./pages/Evaluation";
import { Overview } from "./pages/Overview";
import { Playground } from "./pages/Playground";
import { Sessions } from "./pages/Sessions";
import { Settings } from "./pages/Settings";
import { StateExplorer } from "./pages/StateExplorer";
import "./style.css";
import { KnowledgeCatalogue } from "./pages/KnowledgeCatalogue";
import { Capabilities } from "./pages/Capabilities";
import { TaskManager } from "./pages/TaskManager";
import { PromptStudio } from "./pages/PromptStudio";
import { RedisExplorer } from "./pages/RedisExplorer";
import { SQLiteInspector } from "./pages/SQLiteInspector";
const client = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
const pages = [
  ["Agent Playground", AudioLines],
  ["Overview", LayoutDashboard],
  ["Architecture Explorer", Workflow],
  ["Execution Debugger", GitBranch],
  ["State Explorer", Database],
  ["Task Manager", ListChecks],
  ["Capability Registry", Puzzle],
  ["Research Knowledge Catalogue", Library],
  ["Prompt Studio", FileCode2],
  ["Redis Explorer", Server],
  ["SQLite Inspector", Database],
  ["Model Playground", Box],
  ["Sessions and Replay", Activity],
  ["Evaluation", FlaskConical],
  ["Documentation", BookOpen],
  ["Settings", Settings2],
] as const;
function Telemetry() {
  const query = useQueryClient();
  useEffect(() => {
    let cancelled = false;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    function connect() {
      if (cancelled) return;
      const connection = new WebSocket(
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/v1/ws/telemetry?after=${useStudio.getState().sequence}`,
      );
      socket = connection;
      connection.onopen = () => {
        if (!cancelled && socket === connection)
          useStudio.getState().connection(true);
      };
      connection.onmessage = ({ data }) => {
        if (cancelled || socket !== connection) return;
        try {
          const envelope = JSON.parse(data);
          if (envelope.type === "snapshot") {
            if (envelope.reset_required) useStudio.getState().resetTelemetry();
            void query.invalidateQueries();
          } else if (envelope.type === "event") {
            useStudio.getState().ingest(envelope.event);
            if (
              [
                "TURN_COMMITTED",
                "TASK_COMPLETED",
                "TASK_FAILED",
                "RESPONSE_PUBLISHED",
                "RESPONSE_PUBLISHED_UI",
              ].includes(envelope.event.event_type)
            )
              void query.invalidateQueries();
          }
        } catch {
          connection.close();
        }
      };
      connection.onclose = () => {
        if (cancelled || socket !== connection) return;
        useStudio.getState().connection(false);
        timer = setTimeout(connect, 2000);
      };
    }
    connect();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onclose = null;
        socket.close();
      }
      useStudio.getState().connection(false);
    };
  }, [query]);
  return null;
}
function App() {
  const { page, go, connected } = useStudio();
  const [collapsed, setCollapsed] = useState(false);
  const icons = pages.find((p) => p[0] === page);
  const Icon = icons?.[1] ?? Activity;
  return (
    <div className={"app " + (collapsed ? "collapsed" : "")}>
      <Telemetry />
      <nav>
        <div className="brand">
          <div className="brand-mark">
            <AudioLines size={21} />
          </div>
          {!collapsed && (
            <div>
              <strong>
                maitreya<span>STUDIO</span>
              </strong>
              <small>Voice agent development</small>
            </div>
          )}
        </div>
        <button
          className="collapse"
          aria-label="Toggle navigation"
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed ? <Menu size={16} /> : <PanelLeftClose size={16} />}
        </button>
        {!collapsed && <span className="nav-label">WORKSPACE</span>}
        <div className="nav-items">
          {pages.map(([name, I]) => (
            <button
              key={name}
              title={name === "Agent Playground" ? "Calls" : name}
              className={page === name ? "active" : ""}
              onClick={() => go(name)}
            >
              <I size={17} />
              {!collapsed && (
                <span>{name === "Agent Playground" ? "Calls" : name}</span>
              )}
            </button>
          ))}
        </div>
        <div className="nav-footer">
          <span className="dot" />
          {!collapsed && (
            <>
              <span>Local environment</span>
              <small>v0.1 · Foundation gateway</small>
            </>
          )}
        </div>
      </nav>
      <div className="workspace">
        <header className="topbar">
          <div>
            <Icon size={14} />
            <span>Workspace</span>
            <ChevronRight size={12} />
            <strong>{page === "Agent Playground" ? "Calls" : page}</strong>
          </div>
          <div>
            <span className={"dot " + (connected ? "" : "off")} />
            <span>{connected ? "Telemetry live" : "Connecting"}</span>
            <span className="separator" />
            <span className="mono">LOCAL</span>
          </div>
        </header>
        <main>
          {page === "Overview" ? (
            <Overview />
          ) : page === "Agent Playground" ? (
            <Playground key="agent" />
          ) : page === "Architecture Explorer" ? (
            <Architecture />
          ) : page === "Execution Debugger" ? (
            <Debugger />
          ) : page === "State Explorer" ? (
            <StateExplorer />
          ) : page === "Task Manager" ? (
            <TaskManager />
          ) : page === "Capability Registry" ? (
            <Capabilities />
          ) : page === "Research Knowledge Catalogue" ? (
            <KnowledgeCatalogue />
          ) : page === "Prompt Studio" ? (
            <PromptStudio />
          ) : page === "Redis Explorer" ? (
            <RedisExplorer />
          ) : page === "SQLite Inspector" ? (
            <SQLiteInspector />
          ) : page === "Model Playground" ? (
            <Playground key="model" isolated />
          ) : page === "Sessions and Replay" ? (
            <Sessions />
          ) : page === "Evaluation" ? (
            <Evaluation />
          ) : page === "Documentation" ? (
            <Documentation />
          ) : (
            <Settings />
          )}
        </main>
        <footer className="statusbar">
          <span>
            <Circle size={8} /> Agent research studio
          </span>
          <span>Backend authoritative · No synthetic operational data</span>
        </footer>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </React.StrictMode>,
);
