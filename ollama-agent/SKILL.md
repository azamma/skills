---
name: ollama-agent
description: Run a Claude Code agent (tools, MCP servers, file access) on a non-Anthropic model served by Ollama — DeepSeek, GLM, Kimi, Qwen, gpt-oss or any `*:cloud` model. Use when the user asks to delegate a task that needs tools to one of those models, names one for agentic work, or wants several cheap agents fanned out. For text that fits whole in the prompt, use `ollama-delegate` instead.
---

# Ollama agent

Ollama exposes an Anthropic-compatible Messages API at `http://localhost:11434`,
for local models and for Ollama Cloud models (`<name>:cloud`).
`scripts/ollama_agent.py` points `claude -p` there, so the model gets the Claude
Code harness. Your Agent
tool's `model` field only accepts Anthropic models; this is the route to a
non-Anthropic agent.

## Pick the path

| The task needs… | Use |
|---|---|
| tools: files, code search, MCP servers, writing outputs | this skill |
| only text you can paste in full (summaries, classification, rewrites) | `ollama-delegate`, or a plain call to Ollama's `/api/chat` |
| deep reasoning, risky multi-file code changes | a Claude subagent |

Cloud flash models are good at bounded work: replicate an approved design
across frames, measure a canvas, draft a plan, run a premortem, review against a
checklist. They are weak at ambiguous instructions and at judging their own
output, so write a concrete spec and verify the result yourself.

## Where the data goes

- **Local models** (no `:cloud` suffix) keep prompts, files and tool output on
  this machine. Prefer one when the content is sensitive.
- **`:cloud` models run on Ollama's servers.** The spec and every file or tool
  result the agent reads leave the machine. Before delegating private code or
  data, tell the user and get an OK, unless they already chose that model for
  that task.
- A gateway set with `OLLAMA_AGENT_URL` (and `OLLAMA_AGENT_KEY` if it needs a
  real key) follows its own data policy.

## Before the first call

1. Check Ollama is up: `curl -fsS --max-time 5 http://localhost:11434/api/version`.
   If it fails, ask the user to start it and wait.
2. Pick the model. Use the name the user gave, exactly. If they gave none, run
   `uv run scripts/ollama_agent.py models` and ask them to choose. It lists the local daemon's
   models, then Ollama Cloud's catalog (run those as `<name>:cloud`). A cloud
   model that was never used is missing from the local list and still works.
3. Smoke-test it:
   `echo "Reply with the single word: pong" | uv run scripts/ollama_agent.py run <model> -`.
   Done when it prints `pong`. A catalog name with its own tag (`name:0813`) may
   need a different suffix; the smoke test tells you.

## Running an agent

Write the task to a spec file in a temp directory, then run the script (path
relative to this skill's folder) with `run_in_background: true`:

```bash
uv run scripts/ollama_agent.py run <model> <spec.md> [out-prefix] \
  --tools "Read Grep Glob Write mcp__<server>__<tool>" --max-turns 200
```

It saves `<out-prefix>.out` (JSON) and `.err`, and prints the final text plus
`turns`, `is_error`, `subtype`, `session` and the `.out` path. With no prefix it
writes to a fresh private temp directory. Keep the prefix out of shared
directories such as `/tmp`.

The model sees only the spec, never this conversation. Fill every line of this
skeleton:

```markdown
You are working in <repo path>. <One-line goal>.
Read first: <doc paths>. Rules: <the few that matter, concrete>.
Touch only: <ids / files>. Leave untouched: <what must stay as it is>.
Do: <ordered steps>.
Verify: <how, in a separate call>.
Write your report in <language> to <absolute path>: <sections wanted>.
```

- **Least tools.** Grant only what the task needs. The built-in tools you name
  in `--tools` are the only ones the child has; everything else is removed.
  Read-only work (plans, premortems, reviews) gets `Read Grep Glob Write` with
  the output path spelled out.
- **Smallest directory.** Point the agent at the smallest directory that answers
  the question and name the files or packages to start from. Every file it reads
  is scanned by the machine's antivirus.
- **MCP servers start only when `--tools` names an `mcp__` tool.** The user's
  claude.ai-hosted connectors are unavailable to the child either way; locally
  configured servers work.
- **Turn budget.** A model that runs out of turns exits "successfully" without
  its output (`subtype: error_max_turns`, or the out file missing). Give
  generous `--max-turns` and ask it to write the file early and update it.
  Resume with `-- --resume <session>`.
- **Expected noise in `.err`:** `[claude-code:unrecognized_model]` and "claude.ai
  connectors are disabled".
- **Cost in the JSON is computed with Anthropic prices.** Ollama Cloud bills its
  own way.

## Parallel work

Launch one background call per agent and let them queue: the script runs 3 at a
time (`OLLAMA_AGENT_MAX`) and the rest wait for a slot. Each agent is a full
Claude Code process, and eleven at once saturated a 10-core Mac. Raise the cap
only when the user asks.

- **One writer per shared resource.** A design file edited through MCP, a single
  file, the git index: run writers in sequence, readers in parallel.
- **Code changes go through git hygiene.** Give each agent its own files, tell
  it to `git add` only those and to retry if the index is locked. For bigger
  code changes, use a Claude subagent or a `git worktree` per agent.
- **Independent reviewers** (two premortems) get the same spec and separate out
  files.

## After it returns

The final text is a claim. The work is done when you have checked all three:

1. `is_error` is false, `subtype` is `success`, and every promised file exists.
2. The substance holds: re-read the edited nodes, run the tests, open the
   exported PNG, spot-check `file:line` citations.
3. Your report to the user says what you verified and what you left unverified.
   Relay open questions with your own recommendation.
