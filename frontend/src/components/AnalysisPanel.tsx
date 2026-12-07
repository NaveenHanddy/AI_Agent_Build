import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import { ACTIVE_RUN, RESUMABLE_RUN, type Analysis, type Project, type Version } from "../api/types";
import { usePolling } from "../hooks/usePolling";
import { Badge, FormError, formatDate, STATUS_TONE } from "./common";
import { RequirementFiles } from "./RequirementFiles";

const POLL_MS = 2000;

const STATUS_TEXT: Record<string, string> = {
  pending: "Waiting for a worker…",
  running: "Analysing…",
  succeeded: "Finished.",
  failed: "Failed.",
  cancelled: "Cancelled.",
  interrupted: "Interrupted: the worker stopped.",
};

export function AnalysisPanel({ project }: { project: Project }) {
  const canEdit = project.role !== "viewer" && project.status === "active";
  const [text, setText] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [run, setRun] = useState<Analysis | null>(null);
  const [latest, setLatest] = useState<Version | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadLatestVersion = useCallback(async () => {
    const versions = await api.listVersions(project.id);
    setLatest(versions.length ? await api.getVersion(versions[0].id) : null);
  }, [project.id]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const usage = await api.getUsage(project.id);
        if (!cancelled && usage.runs.length) setRun(await api.getAnalysis(usage.runs[0].id));
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [project.id, loadLatestVersion]);

  // Load the newest version on open and whenever a run succeeds, including a run that has
  // already finished by the time start or resume returns (then there is nothing to poll).
  const succeededVersion = run?.status === "succeeded" ? run.version_id : null;
  useEffect(() => {
    loadLatestVersion().catch((err) => setError(errorMessage(err)));
  }, [loadLatestVersion, succeededVersion]);

  const active = run !== null && ACTIVE_RUN.includes(run.status);
  usePolling(
    async () => {
      if (!run) return;
      try {
        setRun(await api.getAnalysis(run.id));
      } catch (err) {
        setError(errorMessage(err));
      }
    },
    POLL_MS,
    active,
  );

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  function submitText(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      const input = await api.submitRequirement(project.id, text);
      setSaved(`Saved requirement text #${input.id}. You can now run the analysis.`);
      setText("");
    });
  }

  const questions = latest?.content.clarification_questions ?? [];
  const filledAnswers = questions
    .filter((q) => answers[q.id]?.trim())
    .map((q) => ({ question_id: q.id, answer: answers[q.id].trim() }));

  return (
    <>
      {canEdit && (
        <section className="card" onInput={() => setError(null)}>
          <h2>Requirement text</h2>
          <p className="muted">
            Describe the software in plain language. Do not paste real secrets or personal data: obvious ones are
            masked before the model sees them, but masking cannot catch everything.
          </p>
          <form onSubmit={submitText} className="form">
            <label>
              Requirements
              <textarea value={text} onChange={(e) => setText(e.target.value)} rows={10} required />
            </label>
            <div className="row">
              <button type="submit" disabled={busy || !text.trim()}>
                Save text
              </button>
              <span className="muted">{text.length} characters</span>
            </div>
          </form>
          {saved && <p className="success">{saved}</p>}
        </section>
      )}
      <RequirementFiles project={project} canEdit={canEdit} />

      <section className="card">
        <div className="row">
          <h2>Analysis</h2>
          <span className="spacer" />
          {canEdit && (
            <button type="button" disabled={busy || active} onClick={() => void act(async () => setRun(await api.startAnalysis(project.id)))}>
              Analyse latest text
            </button>
          )}
        </div>
        <FormError message={error} />
        {run ? (
          <div aria-live="polite">
            <p>
              Run #{run.id} <Badge tone={STATUS_TONE[run.status]}>{run.status}</Badge>{" "}
              <span>{STATUS_TEXT[run.status]}</span>
              {run.step && <span className="muted"> Step: {run.step}.</span>}
            </p>
            {run.error && <p className="error">{run.error}</p>}
            <p className="muted">
              Started {formatDate(run.started_at)} · {run.model_calls} model calls · {run.input_tokens + run.output_tokens}{" "}
              tokens
            </p>
            {run.status === "succeeded" && run.reused_from_run_id && (
              <p className="notice">
                The input has not changed since run #{run.reused_from_run_id}, so its result was reused without
                calling the model.{" "}
                {canEdit && (
                  <button
                    type="button"
                    className="link-button"
                    disabled={busy}
                    onClick={() => void act(async () => setRun(await api.startAnalysis(project.id, [], true)))}
                  >
                    Analyse again anyway
                  </button>
                )}
              </p>
            )}
            {run.status === "succeeded" && run.version_id && (
              <p>
                <Link to={`/versions/${run.version_id}`}>Review the draft →</Link>
              </p>
            )}
            {canEdit && active && (
              <button type="button" className="secondary" disabled={busy} onClick={() => void act(async () => setRun(await api.cancelAnalysis(run.id)))}>
                Cancel
              </button>
            )}
            {canEdit && RESUMABLE_RUN.includes(run.status) && (
              <button type="button" disabled={busy} onClick={() => void act(async () => setRun(await api.resumeAnalysis(run.id)))}>
                Resume
              </button>
            )}
          </div>
        ) : (
          <p className="muted">No analysis has run yet.</p>
        )}
      </section>

      {questions.length > 0 && (
        <section className="card" onInput={() => setError(null)}>
          <h2>Clarification questions (version {latest?.number})</h2>
          <p className="muted">Answer what you can, then analyse again to get an improved draft.</p>
          {questions.map((q) => (
            <label key={q.id} className="question">
              <strong>
                {q.id}. {q.question}
              </strong>
              {q.why_it_matters && <span className="muted"> Why it matters: {q.why_it_matters}</span>}
              {canEdit && (
                <textarea
                  rows={2}
                  value={answers[q.id] ?? ""}
                  onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
                  aria-label={`Answer to ${q.id}`}
                />
              )}
            </label>
          ))}
          {canEdit && (
            <button
              type="button"
              disabled={busy || active || filledAnswers.length === 0}
              onClick={() => void act(async () => setRun(await api.startAnalysis(project.id, filledAnswers)))}
            >
              Analyse again with answers
            </button>
          )}
        </section>
      )}
    </>
  );
}
