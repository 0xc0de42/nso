# Development conventions

- Use Python 3.12 and uv workspaces. Keep dependencies locked.
- Keep APIs typed, prefer immutable domain values, and make failures explicit.
- Separate domain logic from I/O at meaningful boundaries; avoid speculative
  abstractions.
- Use cryptographic primitive libraries, not prebuilt session or ratchet engines.
- The relay must never receive private keys, plaintext, or session secrets.
- Do not log secrets; do not commit key material or private assignment documents.
- Keep all implementation plans local, regardless of name, format or location.
  Never stage, commit, push or include them in submission archives.
  Use `<topic>_IMPLEMENTATION_PLAN.md` so Git ignores new plans automatically.
- Add tests for normal operation and failure paths before introducing behavior.
- Run Ruff lint/format, mypy strict, and pytest before submitting changes.
- Document deviations and assumptions; never claim production security.

## Typing and error handling

- Use Python 3.12's `typing` module and import newer typing features such as
  `TypeIs` from `typing_extensions` (distributed as `typing-extensions`).
- Use `option` for both `Option` and `Result` in domain APIs.
  - Return `Option[T]` when absence is normal, such as a missing directory entry.
    Use `Some(value)` or a typed empty value such as `Option[int].NONE()`.
    Strict mypy infers the module-level `NONE` as `Option[None]`.
  - Return `Result[T, E]` when callers need to know why an operation failed.
    Use `Ok(value)` and `Err(error)` with a concrete error type for `E`.
- Handle both outcomes explicitly. Preserve error details when converting
  domain results to CLI messages or HTTP responses, while keeping secrets private.
- Declare each package as a direct dependency of the workspace member that
  imports it and update `uv.lock` when introducing the import.
