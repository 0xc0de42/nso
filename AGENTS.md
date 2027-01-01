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
- Add tests for normal operation and failure paths before introducing behavior.
- Run Ruff lint/format, mypy strict, and pytest before submitting changes.
- Document deviations and assumptions; never claim production security.

## Application startup

Use the same separation of responsibilities for the client and server.

- `main.py` calls `config.load_config()`, handles the outcome, configures logging
  and starts the application. If startup fails, report all available errors
  together without exposing input values and exit with a nonzero status.
- Keep nonsecret settings in each application's root `dev.toml` and `prod.toml`.
  `startup/config.py` selects the profile and validates immutable settings.
  Read the installed package version there. Print only explicitly approved
  public fields at server startup. Keep deployment secrets in the application's
  gitignored `.env` and use secret types when a credential is introduced.
- Expose `--env`, `--version` and `--help` (`-h`). Help and version flags must
  work without loading the environment. Keep per-setting overrides out of the CLI.
- `env.py` resolves the selector from `--env`, then the application's process
  variable, then its own `.env` file. Only the client selector defaults to
  `prod` when omitted. Reject empty or invalid selectors. Add deployment secret
  fields to `env.py` only when needed and never include their values in output.

## Error handling

- Only `main.py` may use `try/except` in application code or decide to terminate
  the process. Catch specific exceptions and keep the protected operation small.
- In other modules, represent expected failures with `Result[T, E]`. Return
  `Ok(value)` on success or `Err(error)` with a concrete error type on failure.
  Propagate errors until the caller can handle them.
- Translate domain results into CLI messages or HTTP responses at the relevant
  interface. A failed request must not terminate the relay. Keep secrets out
  of diagnostics and responses.

## Typing and dependencies

- Use Python 3.12's `typing` module and import newer typing features such as
  `TypeIs` from `typing_extensions` (distributed as `typing-extensions`).
- Use `typing.Optional[T]` for nullable Python values, including CLI arguments,
  configuration overrides and wire fields. Avoid `T | None` and `None | T`.
- Use `option` for both `Option` and `Result` in domain APIs.
- Return `Option[T]` when absence is normal, such as a missing directory entry.
  Use `Some(value)` or a typed empty value such as `Option[int].NONE()`.
  Strict mypy infers the module-level `NONE` as `Option[None]`.
- Declare each package as a direct dependency of the workspace member that
  imports it and update `uv.lock` when introducing the import.
