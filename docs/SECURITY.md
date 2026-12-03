# Security rules
- Secrets come from environment variables; never logged or stored in the database in plain text.
- Check project access on every endpoint and background task.
- Viewers cannot edit; only owners approve or archive.
- Requirement text is untrusted: no tool use or code execution from it.
- Mask keys, passwords, tokens and personal identifiers before sending text to a cloud model.
- Limit input size, tokens per run, retries and run time.
- Escape all model output in the UI.
- Generated code is not executed in Stage 1.
- Reference checklist: OWASP Top 10 for Agentic Applications.
