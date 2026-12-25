import type { QueryClient } from "@tanstack/react-query";

/** Remove cached projections that can still contain a successfully deleted call. */
export function clearDeletedCallCaches(
  client: QueryClient,
  calls: ReadonlySet<string>,
  traces: ReadonlySet<string>,
) {
  client.removeQueries({
    predicate: ({ queryKey }) => {
      const [key, id] = queryKey;
      if (key === "call-detail" || key === "responses")
        return typeof id === "string" && calls.has(id);
      if (typeof key !== "string" || !key.startsWith("/")) return false;
      const path = key.split("?", 1)[0];
      const [, family, identity] = path.split("/");
      if (
        [
          "state",
          "tasks",
          "results",
          "responses",
          "turns",
          "storage",
          "redis",
        ].includes(family)
      )
        return true;
      if (family === "traces") return !identity || traces.has(identity);
      if (family === "sessions") return !identity || calls.has(identity);
      if (family === "calls") return !!identity && calls.has(identity);
      return false;
    },
  });
}
