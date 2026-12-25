# Changelog

Versions follow [semver](https://semver.org). Releases before 0.6.0 are only
described by their git tags.

## Unreleased

### Changed

- `-a` asks before `read_file` reads outside the current directory or a file whose name suggests secrets. Links are resolved first.

### Fixed

- `-a`: a command whose output is not valid UTF-8 is no longer reported to the model as an error.
- `-a`: the model is told the exit code of a command that failed with some output.

## 0.6.0 — 2026-12-24

### Added

- Raw-line shell hook, `eval "$(qp --shell-init bash)"`: quotes, `;`, `&`, `(`, `$` and globs in a prompt need no escaping.
- `r` at the `-e` confirmation: say what should change and get a new command.
- `-C/--chat`, to follow up in plain chat after another mode.
- After `-e`, the session records whether the command ran and its exit status, so `qp -f -C why did it fail` has context (#14).
- `qp --models` shows usage rank, prices and context; `--models -t` opens the picker.
- README and `--docs`: what `-e` and `-a` can execute, and which confirmations exist (#17).
- MIT license, package metadata, and a manually triggered PyPI publishing workflow.

### Changed

- `-f` resends only the last exchange (config `follow_history`), keeps the mode of the turn it follows, and is per terminal.
- `-a` stops after 4 steps by default (was 12).
- The built-in default model is `openrouter/pareto-code` (was `openai/gpt-4o-mini`).
- Attachments are no longer kept in history, so they are not sent and billed again.
- A request that was sent but got no answer is not retried.

### Fixed

- Chat replies are styled and printed as tokens arrive, not one line at a time (#5).
- `-e` no longer offers to run a command whose reply was interrupted by an error, and any reply that was cut off is reported.
- Malformed or interrupted API replies give an error message instead of a traceback, in streaming and in `-a` (#9).
- History that cannot be written gives one warning instead of nothing (#15).
- The default model is resolved when the command line is parsed, not at import (#16).
- Confirmations work when the prompt is piped in, and Ctrl-D answers them at once.
- Control and invisible characters in a proposed command are displayed, so they cannot hide part of it.
- A `-c` reply that is a JSON list no longer breaks the next `-f`.
- An `$EDITOR` that cannot be started gives an error instead of a traceback.
