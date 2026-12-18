import { useEffect, useState } from "react";
import { api, download } from "../api";
import { useStudio } from "../store";
import {
  parseVariables,
  templateVariables,
  type PromptRecord,
  type PromptVersion,
} from "../studioTypes";
import {
  Badge,
  Empty,
  ErrorBox,
  Json,
  ModelSelect,
  Panel,
  useData,
} from "../ui";

export function PromptStudio() {
  const registry = useData("/prompts");
  const [selected, setSelected] = useState("");
  const [version, setVersion] = useState(0);
  const detail = useData(
    selected
      ? `/prompts/${encodeURIComponent(selected)}${version ? `?version=${version}` : ""}`
      : "/prompts",
  );
  const [template, setTemplate] = useState("");
  const [description, setDescription] = useState("");
  const [variables, setVariables] = useState("{}");
  const [deployment, setDeployment] = useState("");
  const [output, setOutput] = useState<unknown>();
  const [compareVersion, setCompareVersion] = useState(0);
  const [comparison, setComparison] = useState<unknown>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const prompts: PromptRecord[] = registry.data ?? [];
  const record = prompts.find((prompt) => prompt.prompt_id === selected);
  const loaded = selected
    ? (detail.data as PromptVersion | undefined)
    : undefined;
  useEffect(() => {
    if (loaded?.template !== undefined) setTemplate(loaded.template);
  }, [loaded]);
  async function action(operation: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await operation();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    const saved = await api<PromptVersion>(
      `/prompts/${encodeURIComponent(selected)}/versions`,
      { template, change_description: description },
    );
    setVersion(saved.version);
    setOutput(saved);
    setDescription("");
    await registry.refetch();
    await detail.refetch();
    return saved.version;
  }
  const groups = [...new Set(prompts.map((prompt) => prompt.category))];
  return (
    <>
      <div className="hero">
        <div>
          <span className="eyebrow">VERSIONED APPLICATION PROMPTS</span>
          <h1>Prompt studio</h1>
          <p>
            Review every application template. Draft tests run in isolation
            through the selected Foundation deployment.
          </p>
        </div>
      </div>
      <ErrorBox error={error || registry.error || (selected && detail.error)} />
      <div className="prompt-layout">
        <aside className="prompt-tree">
          <h2>Prompt registry</h2>
          {groups.map((group) => (
            <div key={group}>
              <h3>{group}</h3>
              {prompts
                .filter((prompt) => prompt.category === group)
                .map((prompt) => (
                  <button
                    className={selected === prompt.prompt_id ? "selected" : ""}
                    key={prompt.prompt_id}
                    onClick={() => {
                      setSelected(prompt.prompt_id);
                      setVersion(prompt.active_version);
                      setOutput(undefined);
                      setComparison(undefined);
                      setError(null);
                    }}
                  >
                    {prompt.name}
                    <small>Active v{prompt.active_version}</small>
                  </button>
                ))}
            </div>
          ))}
        </aside>
        <Panel
          title={record?.name ?? "Template editor"}
          action={record && <Badge>Active v{record.active_version}</Badge>}
        >
          {record ? (
            <div className="studio-form">
              <label>
                Prompt version
                <select
                  value={version}
                  disabled={busy}
                  onChange={(event) => {
                    setVersion(Number(event.target.value));
                    setOutput(undefined);
                  }}
                >
                  {record.versions.map((item) => (
                    <option key={item.version} value={item.version}>
                      v{item.version}
                      {record.active_version === item.version
                        ? " · active"
                        : " · draft / history"}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Application template
                <textarea
                  className="prompt-editor mono"
                  aria-label="Application template"
                  value={template}
                  onChange={(event) => setTemplate(event.target.value)}
                />
              </label>
              <div className="row">
                {templateVariables(template).map((name) => (
                  <Badge key={name}>{`{{${name}}}`}</Badge>
                ))}
              </div>
              <label>
                Change description
                <input
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  placeholder="Describe this experimental revision"
                />
              </label>
              <div className="row">
                <button
                  disabled={busy || !template.trim()}
                  onClick={() =>
                    action(async () => {
                      await save();
                    })
                  }
                >
                  Save draft
                </button>
                <button
                  disabled={busy || !version}
                  onClick={() =>
                    action(async () => {
                      setOutput(
                        await api(
                          `/prompts/${encodeURIComponent(selected)}/activate`,
                          { version },
                        ),
                      );
                      await registry.refetch();
                    })
                  }
                >
                  Activate version
                </button>
                <button
                  disabled={busy || !record.versions.length}
                  onClick={() =>
                    action(async () => {
                      const seed = await api<PromptVersion>(
                        `/prompts/${encodeURIComponent(selected)}?version=1`,
                      );
                      setTemplate(seed.template);
                      setDescription("Restore seed template as a new draft");
                    })
                  }
                >
                  Restore seed template
                </button>
                <button
                  onClick={() =>
                    download(
                      { prompt_id: selected, version, template },
                      `${selected}-v${version}.json`,
                    )
                  }
                >
                  Export prompt
                </button>
              </div>
              <p className="caption">
                Activation also supports rollback: select a historical version
                and activate it. Unsaved edits do not alter a live prompt.
              </p>
              <div className="row">
                <button
                  onClick={() => useStudio.getState().go("Model Playground")}
                >
                  Open model playground
                </button>
                <button
                  onClick={() =>
                    useStudio.getState().go("Architecture Explorer")
                  }
                >
                  Open architecture
                </button>
              </div>
              <Json
                value={loaded}
                title="Version metadata / component / schema"
              />
            </div>
          ) : (
            <Empty title="Select a prompt">
              Browse registered prompts by module and category.
            </Empty>
          )}
        </Panel>
        <Panel title="Preview and isolated execution">
          <div className="studio-form">
            <label>
              Resolved variables (JSON)
              <textarea
                aria-label="Prompt variables JSON"
                rows={6}
                className="mono"
                value={variables}
                onChange={(event) => setVariables(event.target.value)}
              />
            </label>
            <ModelSelect value={deployment} onChange={setDeployment} />
            <div className="row">
              <button
                disabled={busy || !selected}
                onClick={() =>
                  action(async () => {
                    setOutput(
                      await api(
                        `/prompts/${encodeURIComponent(selected)}/preview`,
                        { version, variables: parseVariables(variables) },
                      ),
                    );
                  })
                }
              >
                Preview saved version
              </button>
              <button
                disabled={busy || !selected || !deployment}
                onClick={() =>
                  action(async () => {
                    const testVersion =
                      template !== loaded?.template ? await save() : version;
                    setOutput(
                      await api(
                        `/prompts/${encodeURIComponent(selected)}/test`,
                        {
                          version: testVersion,
                          variables: parseVariables(variables),
                          deployment_id: deployment,
                        },
                      ),
                    );
                  })
                }
              >
                Test draft
              </button>
            </div>
            <label>
              Compare with version
              <select
                value={compareVersion}
                onChange={(event) =>
                  setCompareVersion(Number(event.target.value))
                }
              >
                <option value={0}>Select historical version</option>
                {record?.versions.map((item) => (
                  <option key={item.version} value={item.version}>
                    v{item.version}
                  </option>
                ))}
              </select>
            </label>
            <button
              disabled={busy || !selected || !compareVersion}
              onClick={() =>
                action(async () => {
                  setComparison(
                    await api(
                      `/prompts/${encodeURIComponent(selected)}?version=${compareVersion}`,
                    ),
                  );
                })
              }
            >
              Compare versions
            </button>
            <p className="notice">
              Native token streaming and speech generation are unavailable.
              Tests display final returned text and measured backend metadata.
            </p>
          </div>
          {output !== undefined && (
            <Json
              value={output}
              title="Rendered prompt / model output / validation"
            />
          )}
          {comparison !== undefined && (
            <>
              <Json
                value={{ current_version: version, template }}
                title="Current editor"
              />
              <Json value={comparison} title="Comparison version" />
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
