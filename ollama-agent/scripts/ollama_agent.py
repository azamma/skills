#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Run a Claude Code agent on an Ollama (or any Anthropic-compatible) model.

Environment: OLLAMA_AGENT_URL, OLLAMA_AGENT_KEY, OLLAMA_AGENT_MAX (default 3).
Standard library only, so it runs the same on macOS, Linux and Windows.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import IO

DEFAULT_URL = "http://localhost:11434"
CLOUD_CATALOG = "https://ollama.com/api/tags"
SLOT_DIR = Path(tempfile.gettempdir()) / "ollama-agent-slots"
POLL_SECONDS = 5.0


def _try_lock(handle: IO[bytes]) -> bool:
    """Take an exclusive OS lock without blocking. The OS drops it if we die."""
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def try_slot(max_agents: int, slot_dir: Path = SLOT_DIR) -> IO[bytes] | None:
    """Return an open, locked slot file, or None when all slots are taken."""
    slot_dir.mkdir(parents=True, exist_ok=True)
    for number in range(1, max_agents + 1):
        # Stays open on purpose: the lock lives as long as the handle.
        handle = open(slot_dir / f"{number}.lock", "a+b")  # noqa: SIM115
        if _try_lock(handle):
            return handle
        handle.close()
    return None


def run_agent(
    model: str,
    prompt: str,
    out: str,
    tools: list[str],
    max_turns: int,
    extra: list[str],
) -> int:
    """Run `claude -p` against the gateway, save .out/.err, print a summary."""
    claude = shutil.which("claude")
    if claude is None:
        print("[ollama-agent] `claude` is not on PATH", file=sys.stderr)
        return 2

    command = [claude, "-p", "--model", model, "--output-format", "json"]
    command += ["--max-turns", str(max_turns), *extra]
    if not any(tool.startswith("mcp__") for tool in tools):
        # No MCP tool allowed: skip booting every MCP server the user has.
        command.append("--strict-mcp-config")
    # --allowedTools swallows every argument after it, so it goes last and the
    # prompt travels on stdin (which also avoids command-line length limits).
    command += ["--allowedTools", *tools]

    env = {
        **os.environ,
        "ANTHROPIC_BASE_URL": os.environ.get("OLLAMA_AGENT_URL", DEFAULT_URL),
        "ANTHROPIC_API_KEY": os.environ.get("OLLAMA_AGENT_KEY", "ollama"),
    }
    out_path, err_path = Path(f"{out}.out"), Path(f"{out}.err")
    with open(out_path, "wb") as stdout, open(err_path, "wb") as stderr:
        subprocess.run(
            command,
            input=prompt.encode("utf-8"),
            stdout=stdout,
            stderr=stderr,
            env=env,
            check=False,
        )

    try:
        result = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"[ollama-agent] no JSON in {out_path}: {error}; see {err_path}")
        return 1
    print(result.get("result", ""))
    print(
        f"\n[ollama-agent] turns={result.get('num_turns')} is_error={result.get('is_error')} "
        f"subtype={result.get('subtype')} session={result.get('session_id')} out={out_path}"
    )
    return 1 if result.get("is_error") else 0


def model_names(url: str, timeout: float) -> list[str] | None:
    """Names from an Ollama `/api/tags` endpoint, or None if unreachable."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return [model["name"] for model in json.load(response).get("models", [])]
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        return None


def show_models(title: str, url: str, timeout: float) -> None:
    names = model_names(url, timeout)
    print(title)
    print("\n".join(names) if names is not None else "(not reachable)")


def list_models(which: str) -> int:
    host = os.environ.get("OLLAMA_AGENT_URL", DEFAULT_URL)
    if which != "cloud":
        show_models(
            f"# local ({host}/api/tags): pulled or used on this machine",
            f"{host}/api/tags",
            5,
        )
    if which == "all":
        print()
    if which != "local":
        # Only fetches the public catalog; nothing about this machine is sent.
        show_models(
            f"# cloud ({CLOUD_CATALOG}): run as <name>:cloud, smoke-test before use",
            CLOUD_CATALOG,
            8,
        )
    return 0


def selfcheck() -> int:
    """The cap holds: a full set of slots refuses one more, and a release frees one."""
    with tempfile.TemporaryDirectory() as directory:
        slot_dir = Path(directory)
        first, second = try_slot(2, slot_dir), try_slot(2, slot_dir)
        assert first is not None and second is not None
        assert try_slot(2, slot_dir) is None, "third agent got past a cap of 2"
        first.close()
        third = try_slot(2, slot_dir)
        assert third is not None, "released slot was not reusable"
        second.close()
        third.close()
    print("selfcheck ok")
    return 0


def main(argv: list[str]) -> int:
    # Everything after a bare `--` goes to claude untouched.
    extra: list[str] = []
    if "--" in argv:
        split = argv.index("--")
        argv, extra = argv[:split], argv[split + 1 :]

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run one agent")
    run.add_argument("model")
    run.add_argument("spec", help="spec file, or - to read the prompt from stdin")
    run.add_argument("out", nargs="?", help="output prefix (default: a temp path)")
    run.add_argument("--tools", default="Read Grep Glob")
    run.add_argument("--max-turns", type=int, default=100)
    models = commands.add_parser("models", help="list local and cloud models")
    models.add_argument(
        "which", nargs="?", default="all", choices=["local", "cloud", "all"]
    )
    commands.add_parser("selfcheck", help="verify the concurrency cap")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    if args.command == "models":
        return list_models(args.which)
    if args.command == "selfcheck":
        return selfcheck()

    try:
        max_agents = int(os.environ.get("OLLAMA_AGENT_MAX", "3"))
    except ValueError:
        parser.error("OLLAMA_AGENT_MAX must be an integer")
    if max_agents < 1:
        parser.error("OLLAMA_AGENT_MAX must be at least 1")
    if args.spec == "-":
        prompt = sys.stdin.buffer.read().decode("utf-8")
    else:
        try:
            prompt = Path(args.spec).read_text(encoding="utf-8")
        except OSError as error:
            parser.error(f"cannot read spec: {error}")
    if not prompt.strip():
        parser.error("the spec is empty")

    out = args.out or os.path.join(tempfile.gettempdir(), f"ollama-agent-{os.getpid()}")
    # Cap on simultaneous agents: each one is a full Claude Code process, and on
    # a managed machine the antivirus scans every file it reads. The OS holds the
    # lock while `held` is open and drops it when this process exits.
    held = try_slot(max_agents)
    if held is None:
        print(
            f"[ollama-agent] {max_agents} agents running; waiting for a slot",
            file=sys.stderr,
        )
    while held is None:
        time.sleep(POLL_SECONDS)
        held = try_slot(max_agents)
    return run_agent(args.model, prompt, out, args.tools.split(), args.max_turns, extra)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
