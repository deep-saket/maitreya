import { Json } from "./ui";

export function StateDiff({
  value,
}: {
  value: Record<string, { operation: string; before: unknown; after: unknown }>;
}) {
  const entries = Object.entries(value);
  return (
    <section className="mutation-view">
      <h3>State changes</h3>
      {entries.length ? (
        entries.map(([path, change]) => (
          <details key={path} className="mutation">
            <summary>
              <span className={"mutation-kind " + change.operation}>
                {change.operation}
              </span>
              <code>{path}</code>
            </summary>
            <Json
              title="Changed field values"
              value={{ before: change.before, after: change.after }}
            />
          </details>
        ))
      ) : (
        <p className="caption">This event did not mutate state.</p>
      )}
    </section>
  );
}
