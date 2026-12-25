import { create } from "zustand";
export type Event = {
  sequence: number;
  trace_id: string;
  event_id: string;
  component_id: string;
  event_type: string;
  execution_status: string;
  monotonic_start: number;
  monotonic_end: number;
  state_diff: Record<string, unknown>;
  [key: string]: any;
};
export function applyEvent(events: Event[], incoming: Event, sequence: number) {
  if (
    !Number.isSafeInteger(incoming.sequence) ||
    incoming.sequence < 1 ||
    incoming.sequence <= sequence ||
    events.some((e) => e.event_id === incoming.event_id)
  )
    return { events, sequence };
  return {
    events: [...events.slice(-999), incoming],
    sequence: incoming.sequence,
  };
}
export const useStudio = create<{
  page: string;
  session: string;
  trace: string;
  events: Event[];
  sequence: number;
  connected: boolean;
  go: (page: string) => void;
  selectSession: (id: string) => void;
  selectTrace: (id: string) => void;
  ingest: (event: Event) => void;
  connection: (value: boolean) => void;
  resetTelemetry: () => void;
}>((set) => ({
  page: "Agent Playground",
  session: "",
  trace: "",
  events: [],
  sequence: 0,
  connected: false,
  go: (page) => set({ page }),
  selectSession: (session) => set({ session }),
  selectTrace: (trace) => set({ trace, page: "Execution Debugger" }),
  ingest: (event) => set((s) => applyEvent(s.events, event, s.sequence)),
  connection: (connected) => set({ connected }),
  resetTelemetry: () => set({ events: [], sequence: 0 }),
}));
