# Development conventions

- Use Python 3.12 and uv workspaces. Keep dependencies locked.
- Keep APIs typed, prefer immutable domain values, and make failures explicit.
- Separate domain logic from I/O at meaningful boundaries; avoid speculative
  abstractions.
- Use cryptographic primitive libraries, not prebuilt session or ratchet engines.
- The relay must never receive private keys, plaintext, or session secrets.
- Do not log secrets; do not commit key material or private assignment documents.
- Add tests for normal operation and failure paths before introducing behavior.
- Run Ruff lint/format, mypy strict, and pytest before submitting changes.
- Document deviations and assumptions; never claim production security.
