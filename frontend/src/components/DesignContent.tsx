import type { ReactNode } from "react";

import type { StaleSection } from "../api/types";
import { Badge } from "./common";
import { MermaidDiagram } from "./MermaidDiagram";

type Content = Record<string, any>;

/** Out-of-date badge for a section id (change requests, task 22). */
function Stale({ id, stale }: { id?: string; stale: Map<string, StaleSection> }) {
  const entry = id ? stale.get(id) : undefined;
  if (!entry) return null;
  return (
    <span title={entry.reason}>
      <Badge tone="warn">out of date</Badge>
    </span>
  );
}

function Codes({ codes }: { codes?: string[] }) {
  if (!codes?.length) return null;
  return <span className="muted"> · {codes.join(", ")}</span>;
}

function Section({ title, children, empty }: { title: string; children: ReactNode; empty?: boolean }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {empty ? <p className="muted">None.</p> : children}
    </section>
  );
}

function List({ items }: { items?: string[] }) {
  if (!items?.length) return null;
  return <span className="muted"> (alternatives: {items.join(", ")})</span>;
}

function Uncovered({ content }: { content: Content }) {
  const uncovered: { code: string; reason: string }[] = content.uncovered_requirements ?? [];
  const questions: { id: string; question: string; why_it_matters: string }[] = content.open_questions ?? [];
  return (
    <>
      <Section title="Requirements not covered" empty={!uncovered.length}>
        <ul>
          {uncovered.map((u) => (
            <li key={u.code}>
              <strong>{u.code}</strong>: {u.reason}
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Open questions" empty={!questions.length}>
        <ul>
          {questions.map((q) => (
            <li key={q.id}>
              <strong>{q.id}.</strong> {q.question}
              {q.why_it_matters && <span className="muted"> Why it matters: {q.why_it_matters}</span>}
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

/** Every text here is model output or an edit: it is rendered as React text, never as HTML. */
export function ArchitectureView({ content, stale }: { content: Content; stale: Map<string, StaleSection> }) {
  return (
    <>
      <Section title="Overview">
        <p className="pre-line">{content.overview || "—"}</p>
        {content.high_level && (
          <>
            <p className="label">High-level design</p>
            <p className="pre-line">{content.high_level}</p>
          </>
        )}
      </Section>
      <Section title="Technology stack" empty={!content.technology_stack?.length}>
        <table>
          <thead>
            <tr>
              <th>Layer</th>
              <th>Choice</th>
              <th>Reason</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {(content.technology_stack ?? []).map((t: any, i: number) => (
              <tr key={i}>
                <td>{t.layer}</td>
                <td>
                  {t.choice}
                  <List items={t.alternatives} />
                </td>
                <td>{t.reason}</td>
                <td>{t.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
      <Section title="Components">
        {(content.components ?? []).map((c: any) => (
          <article key={c.id || c.name} className="design-item" aria-label={c.name}>
            <p>
              <strong>
                {c.id} {c.name}
              </strong>{" "}
              <Badge>{c.type}</Badge> <Stale id={c.id} stale={stale} />
              <Codes codes={c.requirement_codes} />
            </p>
            <p className="pre-line">{c.responsibility}</p>
            {c.interfaces?.length > 0 && <p className="muted">Interfaces: {c.interfaces.join(", ")}</p>}
            {(content.low_level ?? [])
              .filter((l: any) => l.component === c.name)
              .map((l: any, i: number) => (
                <p key={i} className="pre-line">
                  <span className="label">Low-level: </span>
                  {l.details}
                </p>
              ))}
          </article>
        ))}
      </Section>
      <Section title="Integrations" empty={!content.integrations?.length}>
        {(content.integrations ?? []).map((i: any) => (
          <article key={i.id || i.name} className="design-item" aria-label={i.name}>
            <p>
              <strong>
                {i.id} {i.name}
              </strong>{" "}
              <Badge>{i.direction}</Badge> <Stale id={i.id} stale={stale} />
              <Codes codes={i.requirement_codes} />
            </p>
            <p className="pre-line">{i.purpose}</p>
          </article>
        ))}
      </Section>
      <Section title="Infrastructure" empty={!content.infrastructure?.length}>
        {(content.infrastructure ?? []).map((i: any) => (
          <article key={i.id || i.item} className="design-item" aria-label={i.item}>
            <p>
              <strong>
                {i.id} {i.item}
              </strong>{" "}
              <Stale id={i.id} stale={stale} />
              <Codes codes={i.requirement_codes} />
            </p>
            <p className="pre-line">{i.requirement}</p>
          </article>
        ))}
      </Section>
      <Section title="Diagrams" empty={!content.diagrams?.length}>
        {(content.diagrams ?? []).map((d: any, i: number) => (
          <MermaidDiagram key={i} code={d.mermaid} title={`${d.title} (${d.kind === "data_flow" ? "data flow" : "components"})`} />
        ))}
      </Section>
      <Section title="Decisions" empty={!content.decisions?.length}>
        {(content.decisions ?? []).map((d: any) => (
          <article key={d.id || d.title} className="design-item" aria-label={d.title}>
            <p>
              <strong>
                {d.id} {d.title}
              </strong>
            </p>
            <p className="pre-line">{d.decision}</p>
            <p className="muted">
              Reason: {d.reason}
              {d.alternatives?.length > 0 && <> · Alternatives: {d.alternatives.join(", ")}</>}
            </p>
          </article>
        ))}
      </Section>
      <Uncovered content={content} />
    </>
  );
}

export function DatabaseView({ content, stale }: { content: Content; stale: Map<string, StaleSection> }) {
  return (
    <>
      <Section title="Overview">
        <p className="pre-line">{content.overview || "—"}</p>
      </Section>
      <Section title="Entities">
        <ul>
          {(content.entities ?? []).map((e: any) => (
            <li key={e.id || e.name}>
              <strong>
                {e.id} {e.name}
              </strong>{" "}
              <Stale id={e.id} stale={stale} />
              {e.description && `: ${e.description}`}
              <Codes codes={e.requirement_codes} />
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Tables">
        {(content.tables ?? []).map((t: any) => (
          <article key={t.id || t.name} className="design-item" aria-label={t.name}>
            <p>
              <strong>
                {t.id} {t.name}
              </strong>{" "}
              <span className="muted">stores {t.entity}</span> <Stale id={t.id} stale={stale} />
              <Codes codes={t.requirement_codes} />
            </p>
            {t.description && <p className="pre-line">{t.description}</p>}
            <table>
              <thead>
                <tr>
                  <th>Column</th>
                  <th>Type</th>
                  <th>Null</th>
                  <th>Default</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {t.columns.map((c: any) => (
                  <tr key={c.name}>
                    <td>
                      {c.name}
                      {t.primary_key?.includes(c.name) && <Badge tone="info">PK</Badge>}
                      {c.unique && <Badge>unique</Badge>}
                    </td>
                    <td>{c.type}</td>
                    <td>{c.nullable ? "yes" : "no"}</td>
                    <td>{c.default || "—"}</td>
                    <td>{c.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {t.foreign_keys?.map((fk: any, i: number) => (
              <p key={`fk${i}`} className="muted">
                Foreign key ({fk.columns.join(", ")}) → {fk.references_table} ({fk.references_columns.join(", ")}), on delete{" "}
                {fk.on_delete.replace("_", " ")}
              </p>
            ))}
            {t.indexes?.map((ix: any, i: number) => (
              <p key={`ix${i}`} className="muted">
                {ix.unique ? "Unique index" : "Index"} ({ix.columns.join(", ")})
              </p>
            ))}
            {t.checks?.map((ck: any) => (
              <p key={ck.name} className="muted">
                Check {ck.name}: <code>{ck.expression}</code>
              </p>
            ))}
          </article>
        ))}
      </Section>
      <Section title="Relationships" empty={!content.relationships?.length}>
        <ul>
          {(content.relationships ?? []).map((r: any, i: number) => (
            <li key={i}>
              {r.from_table} → {r.to_table} <Badge>{r.cardinality.replace(/_/g, " ")}</Badge>
              {r.description && <span className="muted"> {r.description}</span>}
            </li>
          ))}
        </ul>
      </Section>
      <Section title="ER diagram">
        <MermaidDiagram code={content.er_diagram ?? ""} title="Entity relationships" />
      </Section>
      <Uncovered content={content} />
    </>
  );
}
