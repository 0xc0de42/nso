# Development conventions

- Use Python 3.12 and uv workspaces. Keep dependencies locked.
- Keep APIs typed, prefer immutable domain values, and make failures explicit.
- Separate domain logic from I/O at meaningful boundaries; avoid speculative
  abstractions.
- Use cryptographic primitive libraries, not prebuilt session or ratchet engines.
- Each user's private keys must stay on that user's device. The relay must
  never receive any user's private keys or session secrets, regardless of
  profile or encryption mode.
- Encrypt message content before sending it to the relay. The only exception
  is synthetic message text in local integration runs with the explicit
  `dev` profile and `PLAIN` mode. Relay logs remain metadata-only in every mode.
- Do not log secrets; do not commit key material or private assignment documents.
- Keep all implementation plans local, regardless of name, format or location.
  Never stage, commit, push or include them in submission archives.
- Add tests for normal operation and failure paths before introducing behavior.
- Run Ruff lint/format, mypy strict, and pytest before submitting changes.
- Document deviations and assumptions; never claim production security.

## Boundaries, atomic operations and test isolation

- Validate at boundaries. Convert incoming JSON, TOML and environment values
  into validated types before passing them to domain operations.
- Avoid regular expressions when possible. Prefer string methods, explicit
  character sets or a dedicated parser. Use a regex only when it makes the
  rule clearer and easier to maintain.
- Make compound operations atomic. Claiming a one-time pre-key and draining a
  mailbox must each complete as one operation, including under concurrent calls.
- Keep tests isolated. Supply each test's environment, state and fixtures
  explicitly. Do not depend on developer-local `.env` files or shared mutable
  state, and restore any process-level changes after the test.

## Immutable values and invariants

- Use `slots=True` for dataclasses wherever compatible, including mutable
  dataclasses. Document exceptions when dynamic attributes, inheritance or
  framework integration require an instance dictionary.
- Prefer `@dataclass(frozen=True, slots=True)` for domain values and snapshots
  whose identity and contents should remain stable after construction.
  Candidates include validated configuration selections, identifiers, structured
  errors and session state snapshots.
- Establish invariants at construction. Validate individual fields and
  relationships between fields, including the requirement that the production
  client uses encrypted mode. Freezing a value does not validate its contents.
- Keep Pydantic models with `frozen=True` where parsing, validation or wire
  serialization is already needed. Do not duplicate an existing validated model
  with a dataclass solely to change its representation.
- Frozen containers are shallow. Prefer immutable fields such as tuples,
  frozensets, bytes and other immutable values. Copy or normalize mutable inputs
  so callers cannot change validated data through an alias.
- Create and validate a new value for a state transition. Commit the replacement
  only after the operation succeeds. A failed operation must leave the prior
  state intact.
- Keep mutable stores, queues and framework objects under explicit ownership.
  Freezing a wrapper does not make its contents immutable or thread-safe.
- Exclude secret fields from generated representations with `repr=False` or
  the equivalent model option. Keep secrets out of serialization and diagnostics.
- Test invalid construction, cross-field constraints, mutation through nested
  values and failure paths where they affect the invariant being protected.

## Application startup

Use the same separation of responsibilities for the client and server.

- `main.py` calls `config.load_runtime_config()`, handles the outcome
  and starts the application. If startup fails, report all available errors
  together without exposing input values and exit with a nonzero status.
- Keep nonsecret settings in each application's root `dev.toml` and `prod.toml`,
  except the client pre-key batch size, which is required from
  `NSO_CLIENT_PREKEY_BATCH_SIZE` in the process environment or client `.env`.
  `startup/config.py` selects the profile and validates immutable settings.
  Read the installed package version there. Print only explicitly approved
  public fields at server startup. Keep deployment secrets in the application's
  gitignored `.env` and use secret types when a credential is introduced.
- Expose `--env`, `--version` and `--help` (`-h`). Help and version flags must
  work without loading the environment. Keep per-setting overrides out of the CLI.
- `env.py` resolves the selector from `--env`, then the application's process
  variable, then its own `.env` file. Only the client selector defaults to
  `prod` when omitted. Reject empty or invalid selectors. Require a positive
  integer pre-key batch size with no code default. The process environment
  takes precedence over `.env`; the example file sets it to `1000`. Add deployment secret
  fields to `env.py` only when needed and never include their values in output.

## Shared resources and logging

- Use a singleton when a resource needs one shared identity per application
  process, such as the application logger. Prefer existing library registries
  over custom singleton classes. Make ownership and initialization explicit,
  and isolate shared state in tests. Keep request and session state scoped to
  their owners rather than making them process-wide.
- Let `startup/config.py` provide the application logger alongside validated
  settings in a frozen, slotted runtime configuration. Initialize logging only
  after validation, use the profile's log level, and reuse handlers on repeated
  initialization. Configure logging only during startup, before worker threads
  begin. Workers use the configured logger; concurrent setup and live
  reconfiguration are unsupported. The logger remains a mutable resource. Keep help and version
  flags free of logging setup, leave root logging untouched, and log only
  explicitly approved public configuration fields.

- Share logger setup and formatting through `nso-logging`. Log message events
  through the active runtime's message logger. Only explicit client `PLAIN`
  debugging may include complete synthetic message contents. `ENCRYPTED` mode
  must exclude content before creating a log record, regardless of log level.
  The relay remains metadata-only. Never log keys, credentials or session
  secrets in either mode, and do not put payloads in ordinary logger calls.

## Error handling

- Only `main.py` may decide to terminate the process. External input adapters
  may catch specific parsing or validation exceptions around the input conversion
  alone and return typed `Err` values without exposing the input. Keep other
  application exception handling in `main.py`. The shared `nso-http` adapter may catch specific transport
  and JSON-decoding exceptions solely to return typed `Err` values. It must
  not log or exit. Keep each protected operation small and allow unexpected
  programming errors to propagate.
- The nso-protocol input adapter may catch documented cryptography errors
  only at a single external key decoding, DH agreement, signature verification,
  authentication or authenticated unpadding operation. Convert failures to
  typed Err values without logging, exiting or exposing input. Never wrap a
  whole session transition or catch unexpected programming errors.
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
