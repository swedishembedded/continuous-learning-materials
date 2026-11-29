<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

# vim

The environment of every Vim task of the experiments: an agent edits files with headless Vim and nothing else.

Swedish Embedded AB implements solutions for measuring whether AI agents can drive real developer tools for its
clients. If your team needs expertise in agent tool interfaces and their evaluation then you can procure our services
by sending an email to info@swedishembedded.com.

| File | What it is |
|---|---|
| `vim_mcp.py` | the vim tools: an MCP stdio server (stdlib only). `vim` takes `commands`, a list of Ex command lines, runs them one per line, then `qall!`, as `vim -Nu NONE -i NONE -n -es -Z -S <script>` in its working directory, and replies with the exit status, what the commands printed, Vim's messages and a diff of what the call changed. Restricted mode refuses shell commands. At its start the server keeps the working directory's files (the task's original, in memory, with the change report's bounds): `diff` (optional `files`) answers with a unified diff of the working directory against it, or "no change from the original"; `reset` (optional `files`, empty for all) restores those files to the original bytes, removes files created since and replies with the reset's diff. They are the agent's version control: a failed command still keeps what earlier commands of its call wrote, and without them a slip could be neither seen against the original nor undone. Paths leaving the working directory and unknown keys are refused |
| `sven.yaml` | the agent's configuration in the image (`/etc/sven/config.yaml`): `tools.only` keeps the server's three tools (`vim-vim`, `vim-diff`, `vim-reset`) as the session's only tools |
| `Dockerfile` | the task image: Debian 13's Vim 9.1 and Python 3 at pinned versions from a fixed archive snapshot, the tool, the agent configuration and the task's starting files at `/workspace/repo` |
| `environment.toml` | what `harbor_task.py` adds to every task: the image's files and the MCP server declaration |
| `environment.yaml` | where an agent works a task for Splinter: each task's own image, the network limited to the model gateway |
| `harbor_task.py` | writes an admitted task as a standalone Harbor task (below) |
| `manual_tasks.py` | practice tasks a model authors from the Vim user manual (request, start files, commands): Vim runs the commands to compute the expected files; the `vim.manual.*` operators (`materials/operators/vim_manual.py`) |
| `manual_headings.py` | turns the Vim user manual's text into Markdown with a heading for each chapter and section, so that `source.ingest` splits it into sections |
| `backward_tasks.py` | practice tasks made outcome first (below); the `vim.backward.*` operators (`materials/operators/vim_backward.py`) |
| `tests/` | the tool's protocol and behaviour, the admission and the outcome-first pipelines, and, over any Harbor tasks found under `$MATERIALS_TASKS`, that every task's reference answer is one call of the tool that yields the task's expected files |

The tasks run on this image. The oracle and nop attempt stages of a Splinter recipe admit them: each reference earns full
credit and doing nothing does not. Every grade is the files the agent left, compared byte for byte with `tests/expected/`.

## Task layout

`harbor_task.py` writes `train/<name>/` (a generated task is practice, never an exam):

```text
environment/    Dockerfile, vim_mcp.py, sven.yaml and workspace/ (the starting files)
instruction.md  the request and the starting files
solution/       solve.sh, the reference answer
tests/          test.sh (the hidden verifier), expected/ (the expected files), materials/ (verify.sh and grade.py, its library)
task.toml       metadata (family, category, difficulty), limits and the vim tool's MCP server declaration
```

`tests/test.sh` runs `diff -rq --no-dereference --exclude=.git tests/expected .` in the workspace; the reward is 1
exactly when that finds no difference. It must be started by its absolute path, as Harbor does: it reads
`tests/expected` and `tests/materials` relative to the script's own path.

The published datasets (`swedishembedded/vim-headless-mastery`, `swedishembedded/vim-headless-mastery-manual`) were
written by an earlier tool with the same layout, under `tests/` and `task.toml` names that differ from these (the
grading library and the metadata keys carry another prefix there); Splinter reads the task family from either spelling.

## Outcome-first practice tasks

`recipes/vim-manual/workflows/backward.yaml` makes practice tasks in the opposite order from the forward recipes, which have a
model write a request and the commands that meet it. Here the result comes first, is proven reachable by search, and the
request is written last:

1. **Propose** (agent, `prompts/vim-manual/propose-outcome.md`, `schemas/vim-manual-outcomes.json`): per manual section,
   start files, the files a person wants in the end, a goal and three to eight private notes of the changes. No commands.
2. **Reproduce** (`vim.backward.reproduce`): each outcome becomes a task whose request shows the target in full and the
   difference, graded byte for byte. Refused: a target equal to the start, a malformed or oversized proposal (the
   bounds of `manual_tasks.py`), a target that drops a start file, a repeat of the same start and target. Its reference
   writes every target file whole, which proves Vim writes the target exactly.
3. **Search** (attempt stage): the teacher attempts each reproduce task four times with the vim tool.
4. **Describe** (`vim.backward.describe`, then an agent with `prompts/vim-manual/describe.md`): for each reproduce task
   some attempt passed, its vim calls are read from the trajectory (each `vim` and `reset` call the server accepted
   and ran; `diff` only reads) and replayed on the start files, one fresh headless Vim per call as the tool runs it; a
   full `reset` returns the replay to the start files and drops the calls before it, a partial one restores its files
   and a path that still needs it is dropped (a reference is pure Ex edits); only calls that change a file are
   kept, a path that does not give the target again or that types the target's unchanged lines out again is dropped,
   and the shortest remaining one is shown with the files and the notes to the writer of the request.
5. **Final tasks** (`vim.backward.tasks`): the request over the start files, the target as `tests/expected/`, and the
   replayed calls as `solution/solve.sh` (one headless Vim per call, in order), category and family `manual-backward`,
   train side only. A request outside its length bounds, holding one of the solution's commands, or copying a changed
   file whole or most of the target's new lines is refused; Vim must reproduce the target from the solution once more.

The recipe then runs the oracle and the student and teacher attempts as `transfer.yaml` does. A final task no model
solves from its request alone is left for the dataset stage to judge (only verified successes become training data).

## Tests

`make test` runs `tests/` and this directory's `tests/`. They need `vim` on `PATH`. To check a downloaded task set,
point `MATERIALS_TASKS` at it (default `tasks/`): every task's reference must be one call of the vim tool that turns its
starting files into its expected files.
