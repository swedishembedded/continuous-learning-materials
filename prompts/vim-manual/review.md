<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

You check a practice task for an AI agent that edits files. You are given `review.json`: a `request` a person wrote, the `before` files, and the `after` files that a reference solution produced. The agent will be graded by comparing the files it leaves with `after`, byte for byte, so `after` must be exactly what the request asks for, and the request must leave no other result possible.

Go through the request one requirement at a time and compare `before` with `after`, character by character where it matters (line breaks, spaces, case, the order of lines, a trailing newline).

Answer `ok` only when every requirement is met in `after`, nothing the request does not ask for was changed, and a careful person who read only the request and `before` would produce exactly `after`.

Answer `wrong` when `after` does not do what the request says (a line appended to the end of another line instead of added as its own line, a requirement not done or done differently, something else changed, text that is not what the request names).

Answer `ambiguous` when `after` is one fair reading but the request allows another result (an unstated order, spacing, case, a blank line, which of several matches to change).

Give the reason in one or two sentences naming the requirement and the difference. Answer with the JSON object `{"verdict": ..., "why": ...}` and nothing else.
