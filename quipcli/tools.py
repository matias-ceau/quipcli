"""Local tools for --agent's tool-calling loop, plus OpenRouter's hosted
server tools (executed entirely on OpenRouter's side — see server_tools()).

Local tools mirror execute.py's confirm-before-running UX so agent mode
never runs a command or writes a file without an explicit [Y/n]. Reading asks
too, except for ordinary files under the current directory."""

import json
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import IO

_MAX_OUTPUT_CHARS = 4000

# Names, of a file or of any directory above it, that usually hold secrets.
_SENSITIVE_NAMES = (
    ".env*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.kdbx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*credentials*",
    "*secret*",
    ".netrc",
    ".pgpass",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".ssh",
    ".gnupg",
    ".aws",
    ".kube",
    ".docker",
    ".password-store",
)


def _open_tty() -> IO[str]:
    """The controlling terminal, for talking to the user when stdin is a pipe."""
    return open("/dev/tty")


def _tty_stdin() -> IO[str] | None:
    """A terminal handle to give a child process (the command to run, or
    $EDITOR) as stdin when ours is a spent pipe; None when stdin already is
    a terminal or there is no terminal at all."""
    if sys.stdin.isatty():
        return None
    try:
        return _open_tty()
    except OSError:
        return None


def _ask(prompt: str) -> str:
    # The prompt goes to stderr (like the command preview above it) so it
    # stays visible when stdout is redirected, e.g. `qp -a ... > answer.md`.
    print(prompt, end="", file=sys.stderr, flush=True)
    try:
        return input()
    except EOFError:
        if sys.stdin.isatty():
            raise  # Ctrl-D at the prompt: that is the answer
        # `git diff | qp -e …`: stdin was the piped prompt and is exhausted,
        # so the answer has to come from the terminal itself.
        try:
            tty = _open_tty()
        except OSError:
            raise EOFError from None
        with tty:
            line = tty.readline()
        if not line:
            raise EOFError from None
        return line.rstrip("\n")


def _visible(text: str) -> str:
    """Text as shown before a confirmation. Control and other invisible
    characters (escape sequences, \\r, bidi overrides) are spelled out, so a
    reply can't make the terminal display something else than what will run."""
    return "".join(
        c
        if c in "\n\t" or c.isprintable()
        else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def _confirm(prompt: str) -> bool:
    try:
        choice = _ask(prompt).strip().lower()
    except EOFError, KeyboardInterrupt:
        print("\nAborted.", file=sys.stderr)
        return False
    return choice in ("y", "yes", "")


def _truncate(text: str, limit: int = _MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def _truncate_middle(text: str, limit: int = _MAX_OUTPUT_CHARS) -> str:
    """Keep the start and — mostly — the end of a command's output: errors
    and summaries are at the bottom, the top says what was running."""
    if len(text) <= limit:
        return text
    head = limit // 4
    tail = limit - head
    dropped = len(text) - limit
    return f"{text[:head]}\n...[{dropped} characters truncated]...\n{text[-tail:]}"


def run_shell(args: dict) -> str:
    command = args.get("command", "")
    print(f"\n\033[1;32m$ {_visible(command)}\033[0m", file=sys.stderr)
    if not _confirm("Run this command? [Y/n] "):
        return "User declined to run this command."
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            errors="replace",  # the command ran: its output must not become an error
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "Error: command timed out after 120s."
    output = (result.stdout + result.stderr).strip()
    output = _truncate_middle(output)
    if not output:
        return f"(exit code {result.returncode}, no output)"
    if result.returncode:
        return f"{output}\n(exit code {result.returncode})"
    return output


def _reading_needs_confirmation(path: Path, real: Path) -> bool:
    """Whether the user must agree before `path` is sent to the model.

    `real` is `path` with links and `..` resolved: that is the file read."""
    cwd, home = Path.cwd(), Path.home().resolve()
    # Started in ~ or above, the current directory covers personal files.
    if home.is_relative_to(cwd) or not real.is_relative_to(cwd):
        return True
    names = (*real.relative_to(cwd).parts, path.name)
    return any(fnmatch(n.lower(), p) for n in names for p in _SENSITIVE_NAMES)


def read_file(args: dict) -> str:
    path = Path(args.get("path", "")).expanduser()
    try:
        real = path.resolve()
        print(f"\n\033[2m→ reading: {_visible(str(real))}\033[0m", file=sys.stderr)
        if _reading_needs_confirmation(path, real) and not _confirm(
            "Send this file to the model? [Y/n] "
        ):
            return "User declined to share this file."
        text = real.read_text(errors="replace")
    except OSError as e:
        return f"Error reading file: {e}"
    return _truncate(text, _MAX_OUTPUT_CHARS * 4)


def write_file(args: dict) -> str:
    path = Path(args.get("path", "")).expanduser()
    content = args.get("content", "")
    print(
        f"\n\033[1;33m→ write:\033[0m {_visible(str(path))} ({len(content)} chars)",
        file=sys.stderr,
    )
    if not _confirm("Write this file? [Y/n] "):
        return "User declined to write this file."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    except OSError as e:
        return f"Error writing file: {e}"
    return f"Wrote {len(content)} characters to {path}"


_LOCAL_TOOLS = {
    "run_shell": run_shell,
    "read_file": read_file,
    "write_file": write_file,
}

_LOCAL_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": (
                "Run a shell command on the user's machine and return its "
                "stdout/stderr. Requires the user's explicit confirmation "
                "before running — the call may be declined."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to run.",
                    },
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Read the contents of a local text file. Outside the current "
                "directory, or if the file may hold secrets, the user is "
                "asked first and may decline."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the file, absolute or relative to the cwd.",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write text content to a local file, creating parent "
                "directories as needed. Requires the user's explicit "
                "confirmation before writing — the call may be declined."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to write to."},
                    "content": {
                        "type": "string",
                        "description": "Full text content to write.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
]

# Hosted server tools — executed by OpenRouter itself, never surfaced to us
# as a tool_call we need to run. See docs/guides/features/server-tools.
_SERVER_TOOL_SCHEMAS = [
    {"type": "openrouter:web_search"},
    {"type": "openrouter:web_fetch"},
]


def default_tools(include_server_tools: bool = True) -> list[dict]:
    tools = list(_LOCAL_TOOL_SCHEMAS)
    if include_server_tools:
        tools += _SERVER_TOOL_SCHEMAS
    return tools


def execute_tool_call(name: str, arguments_json: str) -> str:
    fn = _LOCAL_TOOLS.get(name)
    if fn is None:
        return f"Error: unknown tool '{name}'."
    try:
        args = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError, TypeError:
        return "Error: invalid arguments JSON."
    try:
        return fn(args)
    except Exception as e:  # noqa: BLE001 — any tool failure must become a message, not crash the agent loop
        return f"Error executing tool: {e}"
