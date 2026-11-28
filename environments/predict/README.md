<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

# predict

Closed-book prediction of a program's output: the program is in the instruction, the model reads it and says what it
prints, without running it. This is the environment of the Lua experiments: the interpreter is the only judge, the exam is
drawn from a generator with a seed only the examiner holds, and nothing is selected by how any model answers.

Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction exams
then you can procure our services by sending an email to info@swedishembedded.com.

| Path | What |
|---|---|
| `predict/programs.py`, `predict/programs_v2.py` | the program templates: template set `v1` (78 families over the Lua 5.1 reference manual's string, table and math libraries and the core semantics they use) and the families added in `v2` (closures, varargs, metatables, coroutines, gsub replacements, patterns, sort comparators, error values, small interpreters written in Lua, ...). A family draws the same programs in every set that holds it |
| `predict/exam.py` | `generate-exam`: draws an exam from a seed (below) |
| `predict/generate.py` | the exam file format and `verify-exam`, which re-derives every reference with the pinned interpreter |
| `predict/sandbox.py` | how a program is run: an empty directory, no environment, 1 GiB of address space, 10 s of CPU time, no inet sockets |
| `predict/multi.py`, `predict/programs_python.py`, `predict/programs_dialect.py`, `predict/semantic.py` | exams over Python 3 and over counterfactual Lua 5.1 dialects, and the semantic filter (`--semantic`). The paper's Lua experiments use the stock Lua 5.1 exam only |
| `oracle/score.py`, `oracle/checks.py` | the check: the answer earns the item when it equals the expected output after whitespace normalisation |
| `protocols.toml` | the protocols the examiner may use on this environment and how it reads a reply |
| `tests/` | the generator, the check and the semantic filter |

## The exam

An exam is `NAME.jsonl`, one item per line, and `NAME.provenance.json` beside it:

```json
{"family": "math.frexp", "instruction": "What does the following Lua code print?\n\n```lua\n...\n```", "reference": "-0.5\t2"}
```

The provenance names the language, the interpreter that derived the references (its version banner and the sha256 of the
binary), the generator's version, the template set and the sha256 of the template sources, and the exam's sha256. For a
sealed exam `seed` is null: the seed is the exam's secret.

## The check

The answer equals the expected output after normalisation: each line has its whitespace runs collapsed and is stripped, blank
lines are dropped. Case, line order and every other character count; a sentence around the answer does not match. No model
judges anything. `oracle/score.py` also reads the answer for an agent that writes `answer.json` (else from its last
message: the last `{"answer": "..."}` object, else the last fenced block, else the last non-empty line) and records whether
the answer was given in form; the examiner's direct-completion protocol uses its `normalise` alone.

## Drawing an exam

```bash
PYTHONPATH=environments/predict:. python3 -m predict generate-exam \
    --interpreter /path/to/lua --seed-file private/seed --out private/exam --name NAME \
    [--per-family 30] [--families v1|v2|v2-new-only]
```

- `--families` names the frozen template set: `v1` (default), `v2` (`v1` plus the families of `programs_v2.py`; every item then
  carries `family_set` `v1` or `v2`, the stratum a group comparison reports with `[strata] family_sets = true`) or
  `v2-new-only`. Never edit a template an exam was drawn from: add a family in a new module and a new set.
- Literals are drawn per item from a `random.Random` seeded by the exam seed and the family name, so a seed and the
  generator version fix the exam byte for byte. Each family keeps its first `--per-family` draws that are new to the exam
  (neither the same text, nor the same once comments and whitespace are removed) and that the pinned interpreter runs twice, in an
  empty directory with no environment, to exit 0 with the same non-empty output of at most 24 lines and 1500 characters showing
  no object address. That output is the reference.
- Only the pinned binary is accepted: Lua 5.1.5 with sha256
  `4341300318ecc67f4e077b0db1c6b6160a39d39fb5b01eb29c194972130d25c7`. Its build is not part of this repository; a
  distribution's Lua 5.1.5 prints the same references (the fixed-seed digests in `tests/` hold on one) but is another binary, so
  the generator refuses it. `tests/conftest.py` explains how the tests accept it for a check.
- The seed is read from `--seed-file`, or drawn (63 random bits) into it, mode 600, in a directory only its owner can enter; it
  is printed and written nowhere else. The output directory gets `NAME.jsonl`, `NAME.provenance.json` and
  `predict-NAME/collection.toml`, the collection the examiner reads (it names the exam by absolute path). Keep all of it in
  the examiner's private directory: a sealed exam is never shown to a learner.
- The paper's Lua examination drew its exam from template set `v2` with 15 items per family. Its seed is not published, so its
  exam cannot be redrawn; a repetition draws its own.

`python -m predict verify-exam --exam NAME.jsonl --interpreter /path/to/lua` re-derives every reference of an exam file.

The sha256 of the template sources recorded in a provenance (`generator.templates_sha256`) is that of the files in this
repository, whose headers differ from the files the paper's exams were drawn from; the programs they draw are the same (the
exam digests of fixed seeds in `tests/test_generate_exam.py` and `tests/test_generate_multi.py` are those of the earlier files).
