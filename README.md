<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Copyright (c) 2026 Martin Schröder <info@swedishembedded.com> -->

# continuous-learning-materials

The materials a third party needs to repeat the experiments of the paper *Continuous Learning from Executable Environments: Autonomous Skill Acquisition, Retention, and Transfer in
Language Models* (the Lua
program-output prediction family and the Vim source-to-transfer family): the task authoring operators, prompts, schemas and
recipes of the Vim experiments, and the Lua program generator, its check and the examiner that decides. Nothing else of the
repository they were taken from is here.

Swedish Embedded AB implements solutions for continuous learning of local models from verified experience, examined by an
independent party, for its clients. If your team needs expertise in reproducible, independently examined model-improvement
experiments then you can procure our services by sending an email to info@swedishembedded.com.

**License.** GPL-3.0-only for everything in this repository (`LICENSE`; files that cannot carry a header are covered by
`REUSE.toml`). The code exists for the paper's reproducibility.

**Orchestration is Splinter's.** There is no second orchestrator here. A recipe is run by Splinter (the paper's artefacts appendix names its
repository and revision; `splinter.recipe/v2`); the programs in `operators/` are Splinter operators (`splinter.operator/v1`) that it runs as stages;
`scripts/run.sh` only configures one `splinter study run` or `splinter run` call.

## What is where

| Path | What | Paper |
|---|---|---|
| `studies/transfer.yaml` | the transfer experiment: arms B, C, D, F, G and the student-only arm S on 3 seeds each, C-s1, D-s1 and G-s3 also measured for retention; every cell a run of `recipes/vim-manual/transfer.yaml` | results: RQ2, RQ3, RQ5 |
| `recipes/vim-manual/transfer.yaml` | one arm: the material authored (`workflows/forward.yaml`, or `workflows/backward.yaml` for G), the oracle, the student's eight and the teacher's four attempts (Splinter's `std:experience.student-teacher@1`), the 10% holdout, the LoRA and its measurement on the exams and the held-out tasks (`std:learning.sft@1`), and the optional retention measurement (`std:assessment.retention@1`) | method; design |
| `recipes/vim-manual/workflows/forward.yaml` | forward authoring: tasks authored section by section from the Vim manual, repaired, reviewed and admitted by Vim | method, authoring from a manual |
| `recipes/vim-manual/workflows/backward.yaml` | outcome-first authoring: outcome proposed, proven reachable by search, request written last | method, outcome-first authoring |
| `studies/calibration.yaml`, `recipes/vim-manual/calibration.yaml` | calibration: the base model and the teacher on the 100 exams | results: RQ2 |
| `recipes/vim-manual/loop.yaml` | generations 1 to 3 of the outcome-first loop in one run: generation 1 with its release, then generations 2 and 3 (Splinter's `std:learning.generation@1`), each with its retention measurements and its release | results: RQ4 |
| `operators/`, `materials/operators/`, `bin/run-operator` | the seven Vim operators (`vim.manual.{tasks,refusals,review,fixes}`, `vim.backward.{reproduce,describe,tasks}`) and the program that runs them | method |
| `prompts/`, `schemas/` | the author's, repairer's, reviewer's and request writer's prompts and the output schemas the agent stages check | method |
| `presets/`, `eval/`, `environments/vim/environment.yaml` | the agent's settings, the evaluation plans (four attempts on the exams and on the held-out authored tasks), where an attempt runs | design |
| `environments/vim/` | the Vim task environment: the tool the agent edits with, the image, task admission, the outcome-first pipeline ([README](environments/vim/README.md)) | design, environments |
| `environments/predict/` | the Lua environment: the program generator, the exam, the check ([README](environments/predict/README.md)) | method, generating practice; examination |
| `recipes/predict/learn.yaml`, `operators/predict.tasks.yaml`, `environments/predict/environment.yaml` | not a recipe of the paper: learning to predict Lua output on Splinter's standard workflows, the generator (`materials/operators/predict_tasks.py`) its only domain code: practice and an exam drawn from two seeds (no exam program a practice one), a curriculum of what the student can just learn, experience, an SFT arm. Checked under Splinter: the oracle passes every drawn task in its sandbox and an agent that does nothing fails every one | |
| `materials/examination/` | the examiner: protocols, paired verdicts, group comparisons, overlap audit | method, the independent examination |
| `materials/` | the small helpers they share: statistics, signatures, JSON, errors | |
| `tests/`, `environments/*/tests/` | the tests (`make test`) | |

## Where the inputs come from

A recipe starts from data that is published elsewhere; it is placed under the repository's root, where the recipes name it
(`tasks/`, `data/` and `runs/` are not tracked).

| Path | What | Source |
|---|---|---|
| `data/vim-manual/` | the Vim 9.1 user manual as Markdown with a `#` heading per chapter and a `##` per section (`environments/vim/manual_headings.py IN.md OUT.md` makes the headings from the manual's text) | the manual `usr_*.txt` of Vim 9.1 |
| `tasks/course/eval/`, `tasks/course/train/` | the hand-written Vim course: 100 held-out exams and its practice exercises. `collections/course.yaml` names `tasks/course` | the Hugging Face dataset `swedishembedded/vim-headless-mastery` (`eval/`, `train/`) |
| `tasks/forward/train/`, `tasks/backward/train/` | the tasks the paper's runs authored (1026 forward, 467 outcome-first), for runs that start from them instead of authoring afresh | the Hugging Face dataset `swedishembedded/vim-headless-mastery-manual` (`train-forward/`, `train-backward/`) |

```bash
mkdir -p data tasks/course
git clone https://huggingface.co/datasets/swedishembedded/vim-headless-mastery data/vim-headless-mastery
cp -r data/vim-headless-mastery/eval data/vim-headless-mastery/train tasks/course/
```

The datasets are cloned with git (`git lfs`, `hf auth login` for a private dataset), as the paper's reproduction appendix does.
The recipes of the arms and the loop do not start from the published tasks: they author them (the first stages of every recipe),
so a run of them needs the manual and a model that can author. The appendix's shorter route (the published tasks, an
`attempt.collect` stage and the datasets it lists) uses recipes it generates, not these.

## Running a recipe

Splinter finds this repository's operators by itself: `operators/NAME.yaml` declares the ports, the parameters and the `command`
(`./bin/run-operator MODULE --mode MODE`, a stdlib-only launcher that puts the repository on the import path and runs
`materials.operators.MODULE`), and `code`, the repository paths the operator is made of (pinned: a change to them is a change
of every product it made). The operator modules hold the wiring of a request to the Vim environment's functions alone: they
read and write Splinter's products through its operator SDK (`splinter_operator`), which Splinter puts on their import path
when it runs them. The operators read their inputs and write their product only where Splinter points them, run
Vim as `vim` from `PATH` (Debian's Vim 9.1 in the paper), and need nothing else installed. Run Splinter from this
repository's root so that the paths of a recipe (`prompts/`, `schemas/`, `presets/`, `eval/`, `environments/`) resolve.

```bash
make plan FILE=studies/transfer.yaml                   # splinter study plan: every cell checked
make run RUN=transfer FILE=studies/transfer.yaml       # splinter study run -> runs/transfer/CELL
make run RUN=transfer FILE=studies/transfer.yaml CELLS="b-s1 g-s1"   # only those cells
splinter study plan studies/transfer.yaml --expanded --cell c-s1     # one cell, stage by stage
```

The machine side is the model servers: `connections.yaml` names one OpenAI-compatible server for the models the recipes call
`brain:...` (the paper served Qwen3-4B, Qwen3-8B and the Qwen3.8-27B-FP8 author with brain, behind a router); the environment
variables of `scripts/run.sh` point it at yours and at the store a training job writes its adapter to. The versions
the paper used (Splinter, sven, brain) are in its artefacts appendix.

Every study passes `splinter study plan`, and the loop `splinter validate`, once its inputs are in place (the manual and the
course tasks). A study's
cells run in its order, each a fork of the cells before it: the first cell of each authoring method authors the material and
collects the attempts on it, and every later arm of that method reuses them unchanged, so each arm trains on the same tasks
and trajectories. The loop is one run (`make run RUN=loop FILE=recipes/vim-manual/loop.yaml`): each generation's
champion is the release stage above it (`champion:.#release`, `champion:.#release-g2`), so a generation starts once the
one before it has been decided.

## The Vim environment

See [`environments/vim/README.md`](environments/vim/README.md). Every task is a Harbor task (`environment/`, `instruction.md`,
`solution/`, `tests/`, `task.toml`) whose agent has one tool, headless Vim, and whose grade is the files it leaves compared
byte for byte with the expected ones. The authoring operators run Vim on the model's proposed commands to compute the expected
files, so a task is admitted only when its reference reproduces the result.

## The Lua environment and the examiner

`environments/predict/` generates and checks the Lua exam (see its README). The examiner, `python -m materials.examination`,
puts the exam to candidates served by OpenAI-compatible servers someone else started, grades each reply by the check, and
computes the verdicts the paper reports:

```bash
python3 -m materials.examination keygen private/verdict.key              # your own signing key
python3 -m materials.examination examine --collection private/exam/predict-NAME --private private \
    --brain /path/to/serving-binary --api-key-file private/api.key --endpoint http://127.0.0.1:8811/v1 \
    --base-model MODEL --candidate candidate.json --training-tasks training-tasks.jsonl --out verdict.json
python3 -m materials.examination examine-groups --plan group-plan.toml --out groups.json ...   # lineage-level comparison
```

As the examiner of a Splinter protected plan it is the operator `exam.sealed` (`operators/exam.sealed.yaml`): `sealed: true`
in `recipes/predict/learn.yaml` has it examine the trained candidate on the sealed exam (`eval/predict-sealed.yaml`, whose
public key a repetition puts at `keys/examiner.pub`). The exam, the private directory and the servers are the examiner
machine's grant to the operator, as variables and the paths they name; the learner's recipe reads none of them:

```yaml
operators:                       # the examiner machine's splinter configuration
  exam.sealed:
    network: true
    read: [/srv/exam, /srv/serving]
    write: [/srv/examiner-private]
    env: [EXAMINER_COLLECTION, EXAMINER_PRIVATE, EXAMINER_BRAIN, EXAMINER_API_KEY_FILE, EXAMINER_ENDPOINT, EXAMINER_BASE_MODEL]
```

- `examine` is one candidate against its predecessor (the base model served as it is, or another candidate): the paired
  sign test over the items, the family-clustered gain, the audit of the candidate's training programs against the exam, and
  the burn record of a sealed exam. `examine-groups` compares groups of candidates by a plan (the mean share right of one
  group against another's, bootstrap and family-clustered intervals, strata by the base model's answer and by template
  set); `candidates` examines an inbox of candidates into an outbox and decides a plan over the verdicts. The statistics
  are in `materials/stats.py`; the grading in `materials/examination/protocols.py` and `environments/predict/protocols.toml`.
- A verdict made by this code is signed with an Ed25519 key (`materials/signing.py`). **The paper's Lua group verdicts
  (`data/rsi5-groups-G*.json` of the paper) carry an HMAC-SHA256 code made with the examiner's secret key: a shared-secret
  code that only the key's holder can check, so they cannot be verified publicly, and this repository does not carry that
  older scheme.** The verdict computation is the code here; a repetition signs its own verdicts with its own key (`keygen`,
  `verify`), and the aggregates the paper reports are in its evidence files. No key, seed or sealed exam is in this
  repository.
- The group verdict code (`groups.py`, `plan.py`, `candidates.py`) is the last revision of the examiner that held it. It follows the
  build that decided the paper's Lua run by later additions only (the `weight` option of a group plan, whose default is the
  earlier behaviour).
- The paper's exam is sealed: it was drawn from a seed only the examiner holds, so it is not published and cannot be redrawn;
  `generate-exam` draws a new one.

## Tests

`make test` (needs `uv` for the pinned dependencies, and `vim` on `PATH`; the tests that run an operator as Splinter does
also need its SDK, from a `splinter` on `PATH` or `SPLINTER_OPERATOR_SDK=DIR` as `splinter operator-sdk --out DIR`
writes it) runs everything: the Vim tool and task
admission, the outcome-first pipeline, the exam generator and check, the examiner, and the repository's own checks
(`tests/test_repository.py`: every file a recipe or operator names is in the repository, the license headers, and that the
name of the private repository these materials came from appears nowhere, nor an internal path, host name or date). Tests
that need something this repository does not hold skip, and say so: the pinned Lua 5.1.5 build (see
[`environments/predict/README.md`](environments/predict/README.md) and `environments/predict/tests/conftest.py`), the
counterfactual Lua dialect interpreters, and the published Vim tasks (`MATERIALS_TASKS=tasks make test/vim` checks that
the reference answer of every downloaded task is one call of the tool that yields its expected files).

## How this differs from the runs

The code is the code of the runs with these changes, each for the repository to stand alone:

- Names. The package, the operator command, the schema strings, the metadata keys of a generated task (`family`,
  `category`, `difficulty`, ... in `task.toml`; Splinter reads the family from either spelling), the verifier library a task
  ships (`tests/materials/`) and the tool's path in the image (`/opt/materials/vim/vim_mcp.py`) have other names than in the
  published datasets, which keep the earlier ones. A task this repository writes is therefore not byte-identical to a published
  one, and a recipe's stage hashes differ from the runs'.
- Task writing. The earlier tool laid each admitted task out in its own collection format, built a git snapshot of its
  starting files and compiled that into a Harbor task. `environments/vim/manifests.py` writes a Splinter task manifest
  (the same instruction, starting files, reference and expected bytes), which Splinter compiles into the Harbor task;
  its verifier compares the workspace the agent worked in with the expected files, as the earlier `tests/test.sh` did,
  and writes the reward alone (not the earlier grading library's report).
- The exam courses. The recipes compiled the course's source tasks into the exams in a stage; they now pin the published
  compiled tasks (`collections/course.yaml`, above), which are the same tasks. The retention forks therefore evaluate on the
  public practice exercises of the course, not on the 228 practice tasks of the runs (the 60 composite tasks are not
  published).
- The runs' preset (`sven-no-thinking.yaml`) turned the model's reasoning off and capped the agent's tool rounds at the
  registered 60; the paper's appendix writes an earlier one without the cap (the recipes' turn budget is 60 in both). The
  profiles now state both (`thinking: false`, `budget.turns`), which Splinter writes into the copy of `presets/sven.yaml` it
  gives the agent. The teacher, whose runs had no cap, now stops at its budget too: an attempt past it was judged over budget
  either way, so no outcome changes, only the turns it no longer spends.
- The loop's three generations, three recipes each holding the ones before, are one recipe: each generation's champion
  is the release stage above it in the same run (`champion:.#STAGE`) where the runs named the earlier generation's run.
- The transfer experiment and the calibration are written as studies (`studies/`) over one recipe each, built on Splinter's
  standard workflows, where the runs had one generated recipe per arm and seed and a fork of each for retention. Every
  cell, and the loop, compiles to the stages, parameters and bindings of the recipe it replaces (`--expanded`), under
  other stage keys (`material.proposed` for `proposed`), so a stage's hash differs from the runs' for that reason too. They
  need a Splinter build that reads studies (`splinter.study/v1`).

## Not here

The tasks, trajectories, datasets and adapters of the runs (published separately), the exam seed and the sealed exams, every
signing key, the pinned Lua binary, the counterfactual dialect interpreters, the reinforcement-learning and hindsight
recipes, the earlier authoring generations (tier-based, range) that the paper does not report, and the other environments
and machinery of the repository these materials came from.
