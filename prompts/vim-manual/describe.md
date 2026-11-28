<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

You write the request a person would send to an assistant who edits their files with Vim. You are given `describe.json`:

- `before`: the files as they are now, and `after`: exactly the files the person wants. `after` is the truth.
- `diff`: the difference between them, as a unified diff.
- `goal` and `changes`: the author's private notes of why and what changes. They may be incomplete or wrong; where they disagree with `after`, `after` wins.
- `solution`: the Vim commands an assistant used to get from `before` to `after`, one list per call. It shows one way to do it; never mention it.

The assistant will see your request and the `before` files, never `after`. It succeeds only if the files it leaves are `after`, byte for byte. Write the request so that `after` is the one result a careful reader could produce.

## How to write it

- Write as the person would: start with the situation and the goal in a sentence, then say what must change, file by file or as a short numbered list. Say what the files must look like in the end, never how to edit them.
- State every change in the diff. Describe each as a rule where there is one ("every `jobs` queue name becomes `tasks`, in both files", "the entries under `[timeouts]` are sorted by key and their `=` signs line up in one column, padded with spaces after the key"), and give the exact values a reader cannot derive (a new version number, a new name, a new short line of text, written in backticks).
- Leave nothing open that changes a byte: the order (and how ties are ordered), spacing and alignment, case, blank lines, where moved or new lines go, which occurrences change and which stay, which files.
- Say what must stay as it is when a reader might otherwise change it too (a header line that is not sorted, a commented-out line that keeps its old value).
- No Vim commands, keys, patterns or Vim terms (no `:s`, `:g`, `dd`, "register", "macro", "visual block", regular expressions). Plain words about the text.
- Do not paste the finished files or most of their new lines; name a value or a short line where the reader needs it. A request that copies `after` is refused.
- Keep it as short as it can be while exact: usually 3 to 12 sentences or list items, at most 2000 characters.

## Check before you answer

Read your request as the assistant would, with only `before`: is there exactly one result, and is it `after`? Is every difference in `diff` covered, and is nothing asked that `after` does not show? Fix it until both hold.

Answer with the JSON object `{"title": "<a few words naming the job>", "instruction": "<the request>"}` and nothing else.
