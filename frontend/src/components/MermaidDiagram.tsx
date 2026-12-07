import { useEffect, useState } from "react";

type Mermaid = (typeof import("mermaid"))["default"];

let loading: Promise<Mermaid> | null = null;
let counter = 0;

/** Mermaid is loaded on first use (it is large) and set up once with the strict security level. */
function loadMermaid(): Promise<Mermaid> {
  loading ??= import("mermaid").then(({ default: mermaid }) => {
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      htmlLabels: false,
      flowchart: { htmlLabels: false },
      theme: "default",
    });
    return mermaid;
  });
  return loading;
}

/**
 * A Mermaid diagram from design content (model output or an edit). The backend allows only plain
 * flowchart and erDiagram text; Mermaid renders it with securityLevel "strict", and the SVG is shown
 * as an <img>, where it cannot run scripts or load anything. The source is always available as text.
 */
export function MermaidDiagram({ code, title }: { code: string; title: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setSrc(null);
    setFailed(false);
    loadMermaid()
      .then((mermaid) => mermaid.render(`mermaid-diagram-${++counter}`, code))
      .then(({ svg }) => {
        if (!cancelled) setSrc(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  return (
    <figure className="diagram">
      <figcaption>{title}</figcaption>
      {src && <img src={src} alt={title} />}
      {!src && !failed && <p className="muted">Drawing the diagram…</p>}
      {failed && <p className="error">This diagram could not be drawn. Its source is below.</p>}
      <details>
        <summary>Mermaid source</summary>
        <pre>{code}</pre>
      </details>
    </figure>
  );
}
