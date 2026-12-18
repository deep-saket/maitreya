# Debugging and observability

The Engine emits typed TraceEvent records at actual node execution boundaries. Events contain monotonic duration, wall timestamp, producer sequence, component and graph IDs, correlation/causation IDs, before/after state and changed fields. Stable IDs correlate the conceptual registry with real nodes without claiming every component is a graph node.

The debugger displays the actual graph, recorded event timeline and selected invocation snapshots. Multiple invocations are separate events; nothing overwrites historical records. Model results are observable contract data, including raw permitted semantic JSON and measured gateway latency. No hidden tensors, private reasoning, fabricated token usage or cache hit metrics are shown.

Trace playback moves a cursor over recorded events without contacting models. Re-run uses retained redacted text, assigns new identities and captures current configuration. Visualization pause does not pause live work. Exports are JSON and credential-redacted.

Limitations: model/persistence spans currently use node-level boundaries rather than nested child spans. Invocation indexes are one in the acyclic graph. Field diffs recursively identify actual changed fields using escaped JSON-pointer paths; additions/removals preserve null-valued fields. Arrays are compared as field values, not edit-distance operations. Trace queries cap results at 2000 events and live history at 1000. Telemetry overhead has not been benchmarked; no performance claim is made. Pagination, gap announcements and retention are required before long research runs.
