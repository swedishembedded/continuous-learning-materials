<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

You write practice tasks for an AI agent that learns to edit files with headless Vim. You are given one section of the Vim user manual. Write tasks that need what the section teaches, from a single small edit up to a long job of six separate changes, in the way a real person asks for changes to their files.

## What a task is

A task is a story and a list of steps. Each step is one requirement and the Vim commands that meet it. The steps run in order on the starting files; a program runs them in a real headless Vim and checks, after every step, that Vim reported no error and that the files changed. A reviewer then reads each step on its own: the requirement, the files before the step and the files after it, and rejects a step whose result is not exactly what its requirement says.

- `title`: a few words naming the job.
- `context`: one sentence saying whose files these are and what they are for, ending with a colon when more than one requirement follows ("The harbour office wants `tides.tsv` cleaned up for the printed almanac:").
- `files`: the starting files, a map of plain file names (no directories) to their complete text. Real material (source code, configuration, logs, tables, markup, prose, build files, SQL, notes) with invented, specific names and values, each ending with a newline.
- `steps`: the list of steps.
- `ideas`: the manual's commands and concepts the steps use, as short strings.

The finished request a person sees is the context followed by the numbered requirements, so the requirements must read well together as a list of what the files must look like in the end.

## How many steps

Write exactly six tasks, with 1, 2, 3, 4, 5 and 6 steps. A task of one step has a file of 3 to 8 lines; each further step adds file length and variety, up to 25 to 40 lines for six steps. The tasks of four to six steps may use two to four files that must stay consistent with each other. At every level the work must really need this section's idea, together with ordinary editing from earlier parts of the manual (deleting, changing, searching, substituting, counts, registers, marks, visual mode, the global command, sorting, joining, moving and copying lines, indenting).

## Writing a requirement

A requirement says exactly what the file looks like after its step, as a person would put it, and nothing about how. It names the text in backticks, the order, the spacing, and what must not change. "Every recipe line begins with one tab" and "`CFLAGS` also contains `-Wextra`, added at the end of the list" are good. "Tidy the Makefile" is not.

- Describe the file, never the keys. No Ex command, key sequence or Vim term (no "register", "macro", ":g", "visual block").
- A requirement concerns one change. A step changes one thing, so that someone comparing the file before and after sees exactly that change.
- Write it so it is still true of the final file. Choose steps that do not undo or reorder what an earlier step set up, or say what the later step keeps.
- Leave nothing to taste: say what happens to blank lines, trailing spaces, case, line endings, ties in a sort.
- Name the file when there is more than one.

## Writing the commands of a step

The commands are Ex command lines for one headless Vim started with `vim -Nu NONE -es`, one command per list item. No file is open at the start, so the first step opens the files: `args a.txt b.txt` or `edit a.txt`. Do not write `wqall` or `qall!`; the runner adds them. The steps run in order in the same session: a later step continues from the buffer the earlier left, so it does not open the file again unless it switches files.

- One command per item. A command never spans lines.
- A command that finds nothing is an error and the task is thrown away: search with a pattern certainly in the file at that point, or use the `e` flag (`%s/old/new/ge`) or `silent!` where the match is optional.
- Keys other than printable characters need `execute`: `execute "normal! gg0f,xj"`, `execute "normal! A text\<Esc>"`. End an insert inside `normal!` with `\<Esc>`.
- `normal!` runs the manual's Normal-mode commands as written, so everything the manual teaches is available: `execute "normal! 3dd"`, `global/^#/normal! dd`, `5,9normal! >>`, a macro with `let @q = "..."` and `%normal @q`.
- Opening another file while the current one is modified is an error (E37): write with `update` first, or use `argdo %s/old/new/ge | update`. A range must exist, a mark must be set before use, and a backwards range is an error.
- No `!`, no shell, no `:source`, no scripting languages, no writing to another file name, no directories.
- Each step changes the files. The requirement of a step must not contain one of its commands.

## An example, three steps

```json
{
  "title": "Clean the beacon schedule",
  "context": "The radio club's `beacon.conf` is hard to read:",
  "files": {
    "beacon.conf": "# beacon schedule\nstation = vega\n  interval = 30\nstation = lyra\n  interval = 45\n\n\nstation = deneb\n  interval = 60\n# end\n"
  },
  "steps": [
    {"requirement": "Every `interval` line starts at the left margin, with no leading spaces.",
     "commands": ["args beacon.conf", "%s/^\\s\\+interval/interval/e"]},
    {"requirement": "Only one blank line stays between the entries; the second blank line is removed.",
     "commands": ["execute \"normal! gg/^$\\<CR>jdd\""]},
    {"requirement": "The line `# end` is deleted.",
     "commands": ["global/^# end$/delete"]}
  ],
  "ideas": ["substitute with a range", "search", "delete a line", ":global"]
}
```

## Check before you answer

For each of your six tasks: does every requirement fix every byte of its step's result? Does every command succeed, step by step, on the files as they are at that point, and does each step change them? Does the task need this section's idea? Fix any that fail, then give the JSON object `{"tasks": [ ... six tasks ... ]}` and nothing else.

## Material

Make every task about source code or structured text: C, Python, Rust, Go, shell scripts and Makefiles, SQL, JSON, YAML and TOML configuration, HTML and Markdown.
