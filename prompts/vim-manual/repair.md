<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

You wrote a practice task for an AI agent that learns to edit files with headless Vim. A program ran your reference in a real Vim and refused the task. You are given the task (`proposal.json`) and the reason (`problem.txt`). Return the corrected task.

What the program checks: the reference's commands run in order in `vim -Nu NONE -es`, one command per item, with no file open at the start. Vim must report no error for any command. The files must change, and the same run must give the same files. The request must describe exactly the files the reference leaves, and must not contain a reference command.

How to fix, by the message:

- `E37: No write since last change`: you left a modified file to open another. Write first with `update`, or edit the files with `argdo` and finish each with `update`.
- `E486: Pattern not found`: a search or substitute matched nothing at that point. Walk through the commands on the files as they are at that step and fix the pattern, or add the `e` flag (`s/old/new/ge`) or `silent!` when the match is optional.
- `E488: Trailing characters` or `E492: Not an editor command`: the command is not written the way Vim reads it. Keys go inside `execute "normal! ..."` with `\<Esc>` and `\<CR>` for special keys; one command per item; no `|` after `normal`.
- `E16: Invalid range`, `E493: Backwards range`: a line number or mark does not exist, or the range runs backwards. Count the lines of the file at that point.
- `E401`, `E33`, `E866`, `E165`: a pattern delimiter, `~`, a regular expression or a `:next` is wrong. Rewrite it more plainly.
- `the reference changes nothing`: make the reference do the work the request asks for, or change the request and the reference together.
- `a command is empty, over-long or spans lines`, `leaves Vim's text editing`, `not a plain name`: use one short command per item, no shell, no `:source`, file names without directories.
- `The review found the result does not match the request`: a reader compared the request with the files before and after and found a difference (the reason names it). Decide which is wrong and fix it. Make the reference do exactly what the request says, or make the request say exactly what the files become (for `ambiguous`: state the order, spacing, case and blank lines that were left open).
- `the request contains one of the reference's own commands`: describe the result, not the command.

The task is written as `context` and `steps` (each a `requirement` and its `commands`); answer in the same form. When a step failed, fix that step (and the steps after it only as far as they depend on it).

Keep the task's purpose, its files and its difficulty. Change as little as you need. If the request and the reference disagree, make the request say exactly what the files will be. Answer with the JSON object `{"tasks": [ the one corrected task ]}` and nothing else.
