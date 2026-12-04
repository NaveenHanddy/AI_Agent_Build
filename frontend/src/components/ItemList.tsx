import type { Item } from "../api/types";
import { Badge } from "./common";
import { formatTarget, TYPE_LABELS } from "./items";

function ItemCard({ item, changed }: { item: Item; changed: boolean }) {
  return (
    <article className={`item${item.status === "removed" ? " item-removed" : ""}`} aria-label={`${item.code} ${item.title}`}>
      <header className="row">
        <strong>{item.code}</strong>
        <span>{item.title}</span>
        <span className="spacer" />
        {changed && <Badge tone="info">changed</Badge>}
        <Badge>{item.priority}</Badge>
        <Badge tone={item.source === "inferred" ? "warn" : "neutral"}>
          {item.source === "inferred" ? "inferred (not stated)" : "stated"}
        </Badge>
        {item.status === "removed" && <Badge tone="bad">removed</Badge>}
      </header>
      {item.module && <p className="muted">Module: {item.module}</p>}
      <p className="pre-line">{item.description}</p>
      {item.type === "non_functional" &&
        (item.metric && item.target ? (
          <p>
            <span className="label">Target:</span> {formatTarget(item)}
          </p>
        ) : (
          <p>
            <Badge tone="warn">needs a measurable target</Badge>
          </p>
        ))}
      {item.acceptance_criteria.length > 0 && (
        <>
          <p className="label">Acceptance criteria</p>
          <ol>
            {item.acceptance_criteria.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ol>
        </>
      )}
    </article>
  );
}

export function ItemList({ items, changed = [] }: { items: Item[]; changed?: string[] }) {
  const active = items.filter((i) => i.status === "active");
  const removed = items.filter((i) => i.status === "removed");
  return (
    <>
      {TYPE_LABELS.map(([type, label]) => {
        const ofType = active.filter((i) => i.type === type);
        return (
          <section key={type} className="card">
            <h2>{label}</h2>
            {ofType.length ? ofType.map((i) => <ItemCard key={i.code} item={i} changed={changed.includes(i.code)} />) : <p className="muted">None.</p>}
          </section>
        );
      })}
      {removed.length > 0 && (
        <section className="card">
          <h2>Removed in this version</h2>
          {removed.map((i) => (
            <ItemCard key={i.code} item={i} changed={false} />
          ))}
        </section>
      )}
    </>
  );
}
