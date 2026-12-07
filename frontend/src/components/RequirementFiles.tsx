import { useCallback, useEffect, useState, type FormEvent } from "react";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Project, RequirementFile } from "../api/types";
import { FormError, formatDate } from "./common";

const TYPE_NAMES: Record<string, string> = {
  "application/pdf": "PDF",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word",
  "text/markdown": "Markdown",
  "text/plain": "Text",
};

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Upload a requirement document (editors) and list earlier uploads (everyone). Task 16. */
export function RequirementFiles({ project, canEdit }: { project: Project; canEdit: boolean }) {
  const [files, setFiles] = useState<RequirementFile[]>([]);
  const [chosen, setChosen] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => setFiles(await api.listRequirementFiles(project.id)), [project.id]);

  useEffect(() => {
    load().catch((err) => setError(errorMessage(err)));
  }, [load]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!chosen) return;
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const { file, requirement } = await api.uploadRequirementFile(project.id, chosen);
      setSaved(
        `Extracted ${file.characters} characters from ${file.name} (requirement text #${requirement.id}). You can now run the analysis.`,
      );
      setChosen(null);
      setInputKey((k) => k + 1);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Requirement files</h2>
      {canEdit && (
        <form onSubmit={submit} onInput={() => setError(null)} className="form">
          <p className="muted">
            Upload a PDF, Word (DOCX), Markdown or text file of up to 10 MB, such as an existing SRS. Its text is saved
            as requirement text and analysed like pasted text. Scanned PDFs (images) can&apos;t be read.
          </p>
          <label>
            File
            <input
              key={inputKey}
              type="file"
              accept=".pdf,.docx,.md,.markdown,.txt,application/pdf,text/plain,text/markdown"
              onChange={(e) => setChosen(e.target.files?.[0] ?? null)}
            />
          </label>
          <div className="row">
            <button type="submit" disabled={busy || !chosen}>
              {busy ? "Uploading…" : "Upload file"}
            </button>
          </div>
        </form>
      )}
      {saved && <p className="success">{saved}</p>}
      <FormError message={error} />
      {files.length === 0 ? (
        <p className="muted">No files uploaded yet.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>File</th>
              <th>Type</th>
              <th>Size</th>
              <th>Text</th>
              <th>Uploaded</th>
            </tr>
          </thead>
          <tbody>
            {files.map((f) => (
              <tr key={f.id}>
                <td>
                  <a href={api.requirementFileUrl(f.id)} download>
                    {f.name}
                  </a>
                </td>
                <td>{TYPE_NAMES[f.content_type] ?? f.content_type}</td>
                <td>{formatSize(f.size_bytes)}</td>
                <td>
                  {f.characters} characters (#{f.requirement_id})
                </td>
                <td>
                  {f.uploaded_by.username}, {formatDate(f.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
