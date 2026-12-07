import { useState } from "react";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { ItemInput, ItemType, Version } from "../api/types";
import { FormError } from "./common";
import { TYPE_LABELS, TYPE_NAMES } from "./items";

interface EditableItem extends ItemInput {
  key: string;
}

let nextKey = 0;
const newKey = () => `new-${++nextKey}`;

function lines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function blankItem(type: ItemType): EditableItem {
  return {
    key: newKey(),
    type,
    module: "",
    title: "",
    description: "",
    priority: "should",
    source: "stated",
    status: "active",
    acceptance_criteria: [],
    metric: "",
    target: "",
    unit: "",
  };
}

interface Props {
  version: Version;
  onSaved: (version: Version, createdNewDraft: boolean) => void;
  onCancel: () => void;
}

/** Edit a whole version. Saving a draft changes it; saving an approved version creates a new draft. */
export function VersionEditor({ version, onSaved, onCancel }: Props) {
  const [items, setItems] = useState<EditableItem[]>(() => version.items.map((item) => ({ ...item, key: item.code })));
  const [criteria, setCriteria] = useState<Record<string, string>>(() =>
    Object.fromEntries(version.items.map((item) => [item.code, item.acceptance_criteria.join("\n")])),
  );
  const [overview, setOverview] = useState(version.content.overview);
  const [assumptions, setAssumptions] = useState(version.content.assumptions.join("\n"));
  const [dependencies, setDependencies] = useState(version.content.dependencies.join("\n"));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function update(key: string, changes: Partial<EditableItem>) {
    setItems((current) => current.map((item) => (item.key === key ? { ...item, ...changes } : item)));
  }

  function remove(item: EditableItem) {
    if (item.code) update(item.key, { status: "removed" });
    else setItems((current) => current.filter((i) => i.key !== item.key));
  }

  function add(type: ItemType) {
    const item = blankItem(type);
    setItems((current) => [...current, item]);
  }

  async function save() {
    setBusy(true);
    setError(null);
    const payload: ItemInput[] = items.map(({ key, ...item }) => ({
      ...item,
      acceptance_criteria: lines(criteria[key] ?? ""),
      ...(item.code ? { code: item.code } : {}),
    }));
    try {
      const { version: saved, createdNewDraft } = await api.editVersion(
        version.id,
        { ...version.content, overview, assumptions: lines(assumptions), dependencies: lines(dependencies) },
        payload,
        version.updated_at,
      );
      onSaved(saved, createdNewDraft);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="editor" onInput={() => setError(null)}>
      {version.status === "approved" && (
        <p className="notice">Version {version.number} is approved and stays unchanged. Saving creates a new draft.</p>
      )}
      <section className="card form">
        <h2>Overview</h2>
        <label>
          Overview
          <textarea value={overview} onChange={(e) => setOverview(e.target.value)} rows={4} />
        </label>
        <label>
          Assumptions (one per line)
          <textarea value={assumptions} onChange={(e) => setAssumptions(e.target.value)} rows={3} />
        </label>
        <label>
          Dependencies (one per line)
          <textarea value={dependencies} onChange={(e) => setDependencies(e.target.value)} rows={3} />
        </label>
      </section>

      {TYPE_LABELS.map(([type, label]) => (
        <section key={type} className="card">
          <h2>{label}</h2>
          {items
            .filter((item) => item.type === type)
            .map((item) => (
              <fieldset key={item.key} className={`item form${item.status === "removed" ? " item-removed" : ""}`}>
                <legend>{item.code ?? "New requirement"}</legend>
                {item.status === "removed" ? (
                  <div className="row">
                    <span>
                      {item.title} <em>(removed)</em>
                    </span>
                    <span className="spacer" />
                    <button type="button" className="link-button" onClick={() => update(item.key, { status: "active" })}>
                      Restore {item.code}
                    </button>
                  </div>
                ) : (
                  <>
                    <label>
                      Title
                      <input value={item.title} onChange={(e) => update(item.key, { title: e.target.value })} maxLength={300} />
                    </label>
                    <label>
                      Description
                      <textarea value={item.description} onChange={(e) => update(item.key, { description: e.target.value })} rows={3} />
                    </label>
                    <div className="row">
                      <label className="inline">
                        Type{" "}
                        <select value={item.type} onChange={(e) => update(item.key, { type: e.target.value as ItemType })}>
                          {TYPE_LABELS.map(([value]) => (
                            <option key={value} value={value}>
                              {TYPE_NAMES[value]}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="inline">
                        Module <input value={item.module} onChange={(e) => update(item.key, { module: e.target.value })} />
                      </label>
                      <label className="inline">
                        Priority{" "}
                        <select value={item.priority} onChange={(e) => update(item.key, { priority: e.target.value as ItemInput["priority"] })}>
                          <option value="must">must</option>
                          <option value="should">should</option>
                          <option value="could">could</option>
                        </select>
                      </label>
                      <label className="inline">
                        Source{" "}
                        <select value={item.source} onChange={(e) => update(item.key, { source: e.target.value as ItemInput["source"] })}>
                          <option value="stated">stated</option>
                          <option value="inferred">inferred</option>
                        </select>
                      </label>
                    </div>
                    {item.type === "non_functional" && (
                      <div className="row">
                        <label className="inline">
                          Metric{" "}
                          <input
                            value={item.metric}
                            onChange={(e) => update(item.key, { metric: e.target.value })}
                            maxLength={200}
                            placeholder="p95 page load time"
                          />
                        </label>
                        <label className="inline">
                          Target{" "}
                          <input value={item.target} onChange={(e) => update(item.key, { target: e.target.value })} maxLength={100} placeholder="2" />
                        </label>
                        <label className="inline">
                          Unit{" "}
                          <input value={item.unit} onChange={(e) => update(item.key, { unit: e.target.value })} maxLength={50} placeholder="seconds" />
                        </label>
                      </div>
                    )}
                    <label>
                      Acceptance criteria (one per line)
                      <textarea
                        value={criteria[item.key] ?? ""}
                        onChange={(e) => setCriteria({ ...criteria, [item.key]: e.target.value })}
                        rows={3}
                      />
                    </label>
                    <button type="button" className="link-button" onClick={() => remove(item)}>
                      Remove {item.code ?? "new requirement"}
                    </button>
                  </>
                )}
              </fieldset>
            ))}
          <button type="button" className="secondary" onClick={() => add(type)}>
            Add {TYPE_NAMES[type].toLowerCase()} requirement
          </button>
        </section>
      ))}

      <div className="sticky-actions">
        <button type="button" onClick={() => void save()} disabled={busy}>
          {version.status === "approved" ? "Save as new draft" : "Save changes"}
        </button>
        <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        {/* After the buttons, so a message appearing doesn't push them sideways. */}
        <FormError message={error} />
      </div>
    </div>
  );
}
