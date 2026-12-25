import { QueryClient } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { clearDeletedCallCaches } from "./callHistoryCache";

it("removes deleted-call content from inspectors, histories and trace subroutes", () => {
  const client = new QueryClient();
  const privateKeys = [
    ["call-detail", "deleted"],
    ["responses", "deleted"],
    ["/state"],
    ["/tasks?session_id=deleted"],
    ["/tasks/task-from-deleted-call"],
    ["/results"],
    ["/responses?session_id=deleted"],
    ["/turns"],
    ["/turns/deleted-turn/state"],
    ["/storage/records?table=events"],
    ["/redis/streams"],
    ["/traces"],
    ["/traces/deleted-trace"],
    ["/traces/deleted-trace/events"],
    ["/traces/deleted-trace/checkpoints"],
    ["/sessions"],
    ["/sessions/deleted/turns"],
    ["/calls/deleted"],
  ];
  const unaffectedKeys = [
    ["call-detail", "other"],
    ["responses", "other"],
    ["/sessions/other/turns"],
    ["/traces/other-trace/events"],
    ["/calls/other"],
    ["/calls"],
    ["/models"],
    ["/settings"],
    ["/documentation/development-guide"],
    ["voice-readiness", ""],
  ];
  for (const key of privateKeys)
    client.setQueryData(key, "deleted private content");
  for (const key of unaffectedKeys)
    client.setQueryData(key, "unrelated content");
  clearDeletedCallCaches(
    client,
    new Set(["deleted"]),
    new Set(["deleted-trace"]),
  );
  for (const key of privateKeys)
    expect(client.getQueryData(key)).toBeUndefined();
  for (const key of unaffectedKeys)
    expect(client.getQueryData(key)).toBe("unrelated content");
  client.clear();
});
