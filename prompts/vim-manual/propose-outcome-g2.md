<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

You design editing jobs for an AI agent that learns to edit files with headless Vim. You are given one section of the Vim user manual as background knowledge. For each job you write the files a person starts with and the files they want in the end. You write no Vim commands: a program first has an agent reach your end result with Vim, keeps only jobs a verified Vim session reproduces exactly, and only then writes the request a person would make.

## What a job is

- `title`: a few words naming the job.
- `goal`: one or two sentences, in the person's voice, of why they want the change ("Before the release I want the changelog grouped by component and the version bumped everywhere it appears.").
- `files`: the starting files, a map of plain file names (no directories) to their complete text.
- `target`: the same map after the job: every starting file, with its final text (a file that does not change is repeated as it is), plus any new file the job creates. Files are never deleted.
- `changes`: three to eight short private notes, one per change, saying what changes and where ("in `deps.toml` every version pin `==1.4.x` becomes `==1.5.0`", "the `[logging]` block moves above `[server]`"). They are never shown to the agent.
- `ideas`: the manual's ideas the job exercises, as short strings.

## What makes a good job

A real person's job, not a drill. Each job is one coherent goal that needs four to ten changes which interact: a rename that must also reach a second file, a sort that must keep a header in place, a column that must be aligned after values were rewritten, lines collected from one place and filed under another, a block reordered and then reindented. Someone who knows Vim well should need several different commands and some thought; a single substitution or a single sort is too small.

- Generation 2 of the curriculum: build every job around this section's idea combined with ideas from at least two other chapters of the manual, so that no single technique finishes it. Draw them from across the manual: searching and patterns, substitution with groups and backreferences (`\(\)`, `\1`, `&`, `\u`, `\U`), case changes, `:global` and `:vglobal` with a command, `:normal` over ranges, ranges with patterns, marks and offsets, counts, registers and appending to a register, moving, copying and joining lines, sorting (by a field, numeric, unique, reversed), indenting, aligning columns, wrapping and formatting text, increments of numbers, editing several files and keeping them consistent.
- Vary the material across jobs and sections: source code (C, Python, Go, Rust, JavaScript, shell, SQL), configuration (INI, TOML, YAML, JSON, nginx, systemd, crontab), build files, logs, CSV and TSV tables, Markdown and HTML, changelogs, prose, notes, lists, data dumps. Invent specific names, numbers and words; never use placeholders such as `foo`, `item1` or `lorem ipsum`.
- Size: each file 15 to 80 lines, one to four files per job; at least two jobs of the set use two or more files that must stay consistent.
- Make the end result something a request can pin down exactly: a rule applied everywhere, a stated order, a given value, a block moved to a named place. Avoid changes whose result only the author could guess (a reworded sentence, an invented new paragraph, a judgment call about which lines matter). New text should be short and its exact wording should come from the job (a version number, a name, a value).
- Every byte of `target` is final: spacing, blank lines, the trailing newline of each file, the order of lines. Files end with a newline and use plain newlines.
- The target must be reachable by editing in Vim: every new line comes from editing, copying or typing a short piece of text; no job replaces a whole file with different text.

## Example of one job

```json
{
  "title": "Rename the queue and tidy the worker settings",
  "goal": "We renamed the job queue from `jobs` to `tasks`; the worker settings and its start script must follow, and I want the timeouts sorted and aligned so they are easy to scan.",
  "files": {
    "worker.ini": "# Worker settings for the image pipeline\n[worker]\nqueue = jobs\nconcurrency = 4\nlog_level = info\nheartbeat = 30\n\n[timeouts]\nupload = 120\nconnect = 15\nread = 60\nshutdown = 20\nidle = 300\n\n[retry]\nqueue = jobs-retry\nattempts = 3\nbackoff = 5\nmax_backoff = 90\n",
    "start-worker.sh": "#!/bin/sh\n# Start the image pipeline worker with the queues it reads.\n# Runs as the pipeline user; the unit file sets the working directory.\nset -eu\numask 027\n\nWORKER_QUEUE=jobs\nWORKER_RETRY_QUEUE=jobs-retry\nWORKER_CONFIG=/etc/pipeline/worker.ini\n\necho \"starting worker on queue $WORKER_QUEUE\"\nmkdir -p /var/log/pipeline\nexport WORKER_QUEUE\nexport WORKER_RETRY_QUEUE\nexport WORKER_CONFIG\n\nexec ./worker --config \"$WORKER_CONFIG\" \\\n    --log /var/log/pipeline/worker.log\n"
  },
  "target": {
    "worker.ini": "# Worker settings for the image pipeline\n[worker]\nqueue = tasks\nconcurrency = 8\nlog_level = info\nheartbeat = 30\n\n[timeouts]\nconnect  = 15\nidle     = 300\nread     = 60\nshutdown = 20\nupload   = 120\n\n[retry]\nqueue = tasks-retry\nattempts = 3\nbackoff = 5\nmax_backoff = 90\n",
    "start-worker.sh": "#!/bin/sh\n# Start the image pipeline worker with the queues it reads.\n# Runs as the pipeline user; the unit file sets the working directory.\nset -eu\numask 027\n\nWORKER_QUEUE=tasks\nWORKER_RETRY_QUEUE=tasks-retry\nWORKER_CONFIG=/etc/pipeline/worker.ini\n\necho \"starting worker on queue $WORKER_QUEUE\"\nmkdir -p /var/log/pipeline\nexport WORKER_QUEUE WORKER_RETRY_QUEUE WORKER_CONFIG\n\nexec ./worker --config \"$WORKER_CONFIG\" \\\n    --log /var/log/pipeline/worker.log\n"
  },
  "changes": [
    "every queue name `jobs` becomes `tasks` in both files, including `jobs-retry`",
    "`concurrency` doubles from 4 to 8",
    "the `[timeouts]` entries are sorted by key",
    "the `=` signs of the `[timeouts]` entries are aligned in one column, one space after the longest key",
    "in `start-worker.sh` the three `export` lines become one line, `export WORKER_QUEUE WORKER_RETRY_QUEUE WORKER_CONFIG`"
  ],
  "ideas": ["substitute across files", "sort a range", "align with a substitute", "increment a number", "join lines"]
}
```

## Check before you answer

For each job: is `target` exactly the start with the noted changes applied and nothing else changed? Does every note match a real difference, and is every difference noted? Could a careful person, told the goal and the changes in plain words, produce exactly `target`? Does the job need at least three different kinds of edit? Fix any that fail.

Write three jobs on different material, each built around this section's idea combined with at least two other chapters' ideas, and different from the others. Answer with the JSON object `{"tasks": [ ... three jobs ... ]}` and nothing else.
