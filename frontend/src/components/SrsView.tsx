import Markdown from "react-markdown";

import { api } from "../api/endpoints";
import { useLoad } from "../hooks/useLoad";
import { ErrorMessage, Loading } from "./common";

/**
 * The SRS markdown. The backend escapes content, and here raw HTML is skipped and unsafe
 * URLs are removed (react-markdown's defaults), so nothing in it can run as HTML or script.
 */
export function SrsView({ versionId, projectName }: { versionId: number; projectName: string }) {
  const { data: srs, error, loading } = useLoad(() => api.getSrs(versionId), [versionId]);
  if (loading) return <Loading />;
  if (!srs) return <ErrorMessage message={error} />;

  function download() {
    if (!srs) return;
    const url = URL.createObjectURL(new Blob([srs.markdown], { type: "text/markdown" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${projectName.replace(/[^\w-]+/g, "_")}-SRS-v${srs.number}.md`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="card">
      <div className="row">
        <h2>Software Requirements Specification</h2>
        <span className="spacer" />
        <button type="button" className="secondary" onClick={download}>
          Download .md
        </button>
      </div>
      <div className="markdown" data-testid="srs">
        <Markdown skipHtml>{srs.markdown}</Markdown>
      </div>
    </section>
  );
}
