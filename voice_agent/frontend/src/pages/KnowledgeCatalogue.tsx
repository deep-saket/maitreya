import { useState } from "react";
import { api, download } from "../api";
import { Badge, Empty, ErrorBox, Json, Panel, useData } from "../ui";

type CatalogueMetadata = {
  catalogue_id: string;
  catalogue_version: string;
  schema_version: string;
  scope: unknown;
  review_status: string;
  content_hash: string;
  source_filename: string;
  immutable: boolean;
  experimental: boolean;
  question_count: number;
  source_count: number;
  active: boolean;
};
type KnowledgeEntry = {
  knowledge_key: string;
  question: string;
  answer: string;
  aliases: string[];
  enabled: boolean;
  experimental: boolean;
  evidence_refs: unknown[];
};
type Paper = {
  source_id: string;
  title: string;
  url: string;
  arxiv_id: string;
  first_preprint_year: number;
  knowledge_keys: string[];
};
export function KnowledgeCatalogue() {
  const catalogues = useData("/catalogues");
  const [version, setVersion] = useState("");
  const active = version || catalogues.data?.active_version || "";
  const [search, setSearch] = useState("");
  const knowledge = useData(
    `/knowledge?${active ? `catalogue_version=${encodeURIComponent(active)}&` : ""}q=${encodeURIComponent(search)}`,
  );
  const papers = useData(
    active
      ? `/knowledge-sources?catalogue_version=${encodeURIComponent(active)}`
      : "/knowledge-sources",
  );
  const [selected, setSelected] = useState<KnowledgeEntry>();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [aliases, setAliases] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [nextVersion, setNextVersion] = useState("");
  const [matchingText, setMatchingText] = useState("");
  const [semantic, setSemantic] = useState("");
  const [match, setMatch] = useState<unknown>();
  const [diff, setDiff] = useState<unknown>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const versions: CatalogueMetadata[] = catalogues.data?.versions ?? [];
  const metadata = versions.find((item) => item.catalogue_version === active);
  const entries: KnowledgeEntry[] = knowledge.data?.entries ?? [];
  async function operation(run: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      await run();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }
  function choose(entry: KnowledgeEntry) {
    setSelected(entry);
    setQuestion(entry.question);
    setAnswer(entry.answer);
    setAliases(entry.aliases.join("\n"));
    setEnabled(entry.enabled);
  }
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">REPLACEABLE RESEARCH DEMO</span>
          <h1>Research knowledge catalogue</h1>
          <p>
            Browse stored answers and evidence. Matching experiments create no
            durable task.
          </p>
        </div>
        <Badge>
          {catalogues.data?.enabled ? "Plugin enabled" : "Plugin disabled"}
        </Badge>
      </div>
      <ErrorBox
        error={error || catalogues.error || knowledge.error || papers.error}
      />
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
      <div className="toolbar">
        <label>
          Catalogue version
          <select
            value={active}
            onChange={(event) => {
              setVersion(event.target.value);
              setSelected(undefined);
              setDiff(undefined);
            }}
          >
            {versions.map((item) => (
              <option
                key={item.catalogue_version}
                value={item.catalogue_version}
              >
                {item.catalogue_version}
                {item.active ? " · active" : ""}
                {item.immutable ? " · original" : " · experimental"}
              </option>
            ))}
          </select>
        </label>
        <input
          aria-label="Search knowledge"
          placeholder="Search questions, answers and aliases…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <button
          disabled={busy || !active || metadata?.active}
          onClick={() =>
            operation(async () => {
              await api(
                `/catalogues/${encodeURIComponent(active)}/activate`,
                {},
              );
              await catalogues.refetch();
              setMessage(`Activated catalogue ${active} for new requests.`);
            })
          }
        >
          Activate version
        </button>
        <button
          disabled={busy}
          onClick={() =>
            operation(async () => {
              const result = await api("/catalogues/rollback", {});
              await catalogues.refetch();
              setVersion(result.catalogue_version);
              setMessage("Rolled back the active catalogue.");
            })
          }
        >
          Roll back
        </button>
      </div>
      <Panel
        title="Catalogue provenance"
        action={
          <button
            disabled={!metadata}
            onClick={() =>
              operation(async () => {
                download(
                  await api(`/catalogues/${encodeURIComponent(active)}`),
                  `catalogue-${active}.json`,
                );
              })
            }
          >
            Export version
          </button>
        }
      >
        <Json
          value={metadata}
          title="Catalogue / schema / scope / source / hash / counts"
        />
      </Panel>
      <Panel title={`Questions · ${entries.length} shown`}>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Knowledge key</th>
                <th>Canonical question</th>
                <th>Answer preview</th>
                <th>Sources / aliases</th>
                <th>Version</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.knowledge_key}>
                  <td>
                    <button onClick={() => choose(entry)}>
                      {entry.knowledge_key}
                    </button>
                    {entry.experimental && <Badge>experimental</Badge>}
                    {!entry.enabled && <Badge>disabled</Badge>}
                  </td>
                  <td>{entry.question}</td>
                  <td>
                    {entry.answer.slice(0, 160)}
                    {entry.answer.length > 160 ? "…" : ""}
                  </td>
                  <td>
                    {entry.evidence_refs.length} sources ·{" "}
                    {entry.aliases.length} aliases
                  </td>
                  <td>{active}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!entries.length && (
          <Empty title="No matching questions">
            The catalogue remains authoritative. Try a different search or
            import a validated catalogue.
          </Empty>
        )}
      </Panel>
      <div className="grid two">
        <Panel title={selected?.knowledge_key ?? "Question inspector"}>
          {selected ? (
            <div className="studio-form">
              <h3>{selected.question}</h3>
              <p className="stored-answer">{selected.answer}</p>
              <Json
                value={selected}
                title="Aliases / evidence / paper references / provenance"
              />
              <label>
                Canonical question
                <textarea
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                />
              </label>
              <label>
                Stored answer
                <textarea
                  rows={7}
                  value={answer}
                  onChange={(event) => setAnswer(event.target.value)}
                />
              </label>
              <label>
                Aliases (one per line)
                <textarea
                  value={aliases}
                  onChange={(event) => setAliases(event.target.value)}
                />
              </label>
              <label className="check-label">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(event) => setEnabled(event.target.checked)}
                />{" "}
                Entry enabled
              </label>
              <label>
                New experimental version
                <input
                  value={nextVersion}
                  onChange={(event) => setNextVersion(event.target.value)}
                  placeholder="Unique version identifier"
                />
              </label>
              <button
                disabled={
                  busy ||
                  !nextVersion.trim() ||
                  !question.trim() ||
                  !answer.trim()
                }
                onClick={() =>
                  operation(async () => {
                    const result = await api("/catalogues/derive", {
                      base_version: active,
                      catalogue_version: nextVersion,
                      entries: {
                        [selected.knowledge_key]: {
                          question,
                          answer,
                          aliases: aliases
                            .split("\n")
                            .map((alias) => alias.trim())
                            .filter(Boolean),
                          enabled,
                        },
                      },
                    });
                    await catalogues.refetch();
                    setVersion(result.catalogue_version);
                    setSelected(undefined);
                    setMessage(
                      "Created an experimental derived version. Edited answers require review; the source catalogue is preserved.",
                    );
                  })
                }
              >
                Save derived experimental version
              </button>
              <p className="notice">
                Edited answers are experimental. Creating a version does not
                activate it or mark it source verified.
              </p>
            </div>
          ) : (
            <Empty title="Select a question">
              Inspect the complete stored answer and all evidence references.
            </Empty>
          )}
        </Panel>
        <Panel title="Matching playground">
          <div className="studio-form">
            <label>
              Text question
              <textarea
                aria-label="Matching question"
                value={matchingText}
                onChange={(event) => setMatchingText(event.target.value)}
              />
            </label>
            <label>
              Optional existing semantic understanding (JSON)
              <textarea
                value={semantic}
                onChange={(event) => setSemantic(event.target.value)}
                placeholder="Paste a semantic snapshot to test it in isolation"
              />
            </label>
            <button
              disabled={
                busy || !active || (!matchingText.trim() && !semantic.trim())
              }
              onClick={() =>
                operation(async () => {
                  setMatch(
                    await api("/matching", {
                      text: matchingText,
                      ...(semantic.trim()
                        ? { semantic: JSON.parse(semantic) }
                        : {}),
                      ...(active ? { catalogue_version: active } : {}),
                    }),
                  );
                })
              }
            >
              Test matching without task creation
            </button>
            {match !== undefined && (
              <Json
                value={match}
                title="Normalized query / candidates / scores / decision / measured latency"
              />
            )}
          </div>
        </Panel>
      </div>
      <Panel title="Research papers">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Source</th>
                <th>Title</th>
                <th>Associated questions</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(papers.data?.sources ?? []).map((paper: Paper) => (
                <tr key={paper.source_id}>
                  <td className="mono">{paper.source_id}</td>
                  <td>
                    {paper.title}
                    <small>
                      {paper.arxiv_id} · {paper.first_preprint_year}
                    </small>
                  </td>
                  <td>
                    {paper.knowledge_keys.map((key) => (
                      <button
                        key={key}
                        onClick={() => {
                          const entry = entries.find(
                            (item) => item.knowledge_key === key,
                          );
                          if (entry) choose(entry);
                          setSearch(key);
                        }}
                      >
                        {key}
                      </button>
                    ))}
                  </td>
                  <td>
                    {/^https?:\/\//.test(paper.url) && (
                      <a href={paper.url} target="_blank" rel="noreferrer">
                        Open source ↗
                      </a>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="caption">
          Sources open only when selected. No background web research is
          performed.
        </p>
      </Panel>
      <Panel title="Import and review">
        <div className="studio-form">
          <label>
            Validated replacement catalogue (JSON)
            <input
              type="file"
              accept="application/json,.json"
              disabled={busy}
              aria-label="Import catalogue JSON"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (!file) return;
                void operation(async () => {
                  const result = await api("/catalogues/import", {
                    catalogue: JSON.parse(await file.text()),
                    source_filename: file.name,
                  });
                  await catalogues.refetch();
                  setVersion(result.catalogue_version);
                  setMessage(
                    "Imported a validated catalogue version. Review before activation.",
                  );
                });
              }}
            />
          </label>
          <button
            disabled={
              busy ||
              !active ||
              !catalogues.data?.active_version ||
              active === catalogues.data.active_version
            }
            onClick={() =>
              operation(async () => {
                setDiff(
                  await api(
                    `/catalogues/${encodeURIComponent(active)}/diff?base_version=${encodeURIComponent(catalogues.data.active_version)}`,
                  ),
                );
              })
            }
          >
            Review differences against active version
          </button>
          {diff !== undefined && (
            <Json value={diff} title="Catalogue differences" />
          )}
        </div>
      </Panel>
    </>
  );
}
