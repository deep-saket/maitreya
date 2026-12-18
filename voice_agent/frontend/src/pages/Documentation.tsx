import { ArrowUpRight } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";

import { ErrorBox, useData } from "../ui";
export function Documentation() {
  const docs = useData("/documentation");
  const [id, setId] = useState(
      sessionStorage.getItem("studio-doc") ?? "development-guide",
    ),
    [search, setSearch] = useState("");
  const doc = useData(`/documentation/${id}`);
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">VERSION CONTROLLED KNOWLEDGE</span>
          <h1>Documentation</h1>
          <p>
            Implementation contracts, ownership, decisions and work still to do.
          </p>
        </div>
        <a className="button" href="/docs" target="_blank">
          OpenAPI reference <ArrowUpRight size={14} />
        </a>
      </div>
      <div className="docs-layout">
        <aside>
          <input
            aria-label="Search documentation"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find a document…"
          />
          {docs.data
            ?.filter((d: any) =>
              d.title.toLowerCase().includes(search.toLowerCase()),
            )
            .map((d: any) => (
              <button
                key={d.id}
                className={id === d.id ? "selected" : ""}
                onClick={() => setId(d.id)}
              >
                {d.title}
              </button>
            ))}
        </aside>
        <article className="markdown">
          <ErrorBox error={doc.error} />
          <ReactMarkdown>{doc.data?.markdown ?? "Loading…"}</ReactMarkdown>
        </article>
      </div>
    </>
  );
}
