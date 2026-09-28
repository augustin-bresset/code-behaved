# Benchmark: SWE-bench Verified

These are the 500 human-validated instances of [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified): real GitHub issues from 12 large Python projects. Each instance has a gold patch, a test patch, and the tests that must go from failing to passing (`FAIL_TO_PASS`) or keep passing (`PASS_TO_PASS`). They are imported as code-behaved tasks, so every method, regime and metric of the benchmark applies. Localizers such as LocAgent, CoSIL, OrcaLoca and SweRank publish their numbers on this dataset.

`tasks.jsonl` holds the imported tasks. The gold units are the functions, methods and classes the gold patch changes at the exact changed lines (context lines never count). Tasks whose fix changes no function, only module-level code, are left out of localization runs.

## Pipeline

```bash
# 1. Import: dataset from the Hugging Face datasets server, bare clones of the
#    12 repositories (~2 GB), one checkout per base commit.
code-behaved-bench swebench verified -o bench/swebench-verified/tasks.jsonl -j 4

# 2. Index every base commit (static graph, git history). Each worker holds a
#    whole project in memory (~0.6 GB for django): keep -j modest.
code-behaved-bench prepare bench/swebench-verified/tasks.jsonl --no-trace -j 3

# 3. Localization from the issue text: no execution needed.
code-behaved-bench run bench/swebench-verified/tasks.jsonl -o results.jsonl

# 4. Execution (optional): trace each instance's tests in its official image,
#    with the trace layers. Needs Docker and the `swebench` extra:
#    pip install 'code-behaved[swebench]'. The same command resumes a run.
code-behaved-bench swebench-trace bench/swebench-verified/tasks.jsonl -l all -j 2 --remove-images
code-behaved-bench run bench/swebench-verified/tasks.jsonl -o results.jsonl   # + issue+test regimes
```

**How execution works.** SWE-bench environments run Python 3.5 to 3.11, which rules out `sys.monitoring`. `swebench-trace`:
1. takes the instance's official evaluation script (swebench 3.0.17): apply the test patch, run the repository's test command on the test files, restore them;
2. runs it in the official image `swebench/sweb.eval.x86_64.<instance>` (about 1 GB each);
3. mounts `tracing/legacy`, a self-contained `sys.setprofile` tracer written in Python 3.5 syntax. It is switched on for the test command only, not for the `pip install` or git steps. It recognizes tests by watching `test*` functions of test files start and return, so pytest, django's `runtests.py` and sympy's `bin/test` need no hook;
4. matches the official statuses parsed from the log to the traced tests. The names can be pytest ids, django's `test (module.Class)`, or sympy's bare names;
5. ingests everything with its outcome. The `FAIL_TO_PASS` tests that fail on the base code become the task's reproduction, which the failing-test regimes and `suspects` use. With the layers, the failing tests' tracebacks are kept too.

Frames of interpreters before 3.11 have no `co_qualname`, so they are matched to graph nodes by file and first line.

## State (2026-09-26)

- **Import.** The 500 instances are imported. By repository: django 231, sympy 75, sphinx 44, matplotlib 34, scikit-learn 32, astropy 22, xarray 22, pytest 19, pylint 10, requests 8, seaborn 2, flask 1.
- **Tracing, validated on the three kinds of runner:**

  | instance(s) | runner | traced | reproduced | time |
  |---|---|---|---|---|
  | 7 requests instances | pytest | 6/7 | 5 | 6–40 s each |
  | django-11099 | runtests | 22 tests | 2 of 3 FAIL_TO_PASS | 18 s |
  | sympy-20590 | bin/test | 23 tests | 1/1 | 58 s |

  - requests: one instance hangs on tests that need the network.
  - django-11099: the third FAIL_TO_PASS test already passes on the base code in this environment, as the official log shows.
- **Trace layers (2026-09-27).** The 109 traced tasks were traced again with every layer (`-l all`): 100 are reproduced by a failing test, 90 of them with the failing test's traceback, and 15 crash inside project code (the `+stack` regimes).
- **Known limits:**
  - Tests that need the network (some of requests) error out, and are excluded from the passing side.
  - The traced tests are those of the files the test patch touches, since the official evaluation runs only those, and they all go into the index. So the behavioral graphs (observed calls, NPMI) of the issue-only regime come from tests the fix chose, the failing ones included, which run the gold code. Mined tasks trace the whole suite and keep the fix's tests out, in a copy of the index (`repro.db`). The effect on fusion looks small, since fusing structure alone gives the same recall@8ktok as fusing every graph. But the reach diagnostic of the behavioral graphs (observed ×78, NPMI top-5 ×91) is inflated. The failing-test regimes are not affected: there the failing test is known, and the other tests of its files make the passing side.

## Results: localization

`report.md` holds the full report: 481 tasks with gold units, of which 109 are traced and 99 reproduced by a failing test.

**From the issue alone, all 481 tasks.** Acc@k counts a task solved when all its gold functions are in the top k.

| method | acc@1 | acc@5 | acc@10 | MRR | recall@8ktok | file acc@1 | file acc@5 |
|---|---|---|---|---|---|---|---|
| grep | 0.08 | 0.15 | 0.24 | 0.19 | 0.18 | 0.17 | 0.39 |
| BM25 | 0.19 | 0.36 | 0.46 | 0.39 | 0.58 | 0.40 | 0.69 |
| BM25 + static calls | 0.15 | 0.33 | 0.43 | 0.35 | 0.54 | 0.37 | 0.68 |
| BM25 + fusion (structure) | 0.17 | 0.38 | 0.49 | 0.38 | 0.61 | 0.41 | 0.71 |
| BM25 + fusion (+ git history) | 0.17 | 0.39 | 0.49 | 0.38 | 0.60 | 0.41 | 0.70 |
| dense (CodeRankEmbed) | **0.22** | **0.44** | 0.51 | **0.44** | 0.73 | 0.51 | 0.77 |
| dense + fusion (structure)* | 0.21 | 0.42 | 0.52 | 0.43 | 0.75 | **0.52** | **0.79** |
| dense + fusion (+ git history)* | 0.21 | 0.42 | **0.52** | 0.43 | **0.76** | **0.52** | **0.79** |

\* dense scores squared before fusion (`--dense-power 2`, see below). Full report: `report-dense2.md`.

- **Reference points.** Our BM25 matches the published one. SweRank (ICLR 2026) reports, on SWE-bench Lite (274 tasks with changed functions):

  | method | file acc@1 | file acc@5 | function acc@5 | function acc@10 |
  |---|---|---|---|---|
  | BM25 | 38.7 % | 61.7 % | 45.3 % | 52.9 % |
  | CodeRankEmbed | 52.6 % | 84.7 % | 71.9 % | 78.8 % |
  | SweRankEmbed-Small | 66.4 % | 90.9 % | 79.6 % | 85.0 % |

  Dense retrievers are far ahead of any lexical baseline.
- **Graphs over BM25.** A single graph hurts (static calls: −0.04 MRR, significant). Fusing structure gains +0.03 recall@8ktok (significant, 47 wins / 18 losses) but not MRR.
- **Dense over BM25:** +0.04 MRR, +0.16 recall@8ktok and +0.11 file acc@1, all significant.
  - At the file level our dense matches SweRank's CodeRankEmbed: file acc@1 0.51 here against 52.6% there.
  - At the function level it stays well below: acc@5 0.44 against 71.9%. Here acc@k needs every gold unit, classes included, and the tasks are the Verified ones rather than Lite.
- **Graphs over dense (calibrated):** +0.02 to +0.03 recall@8ktok (significant), −0.01 MRR (not significant). Uncalibrated they cost 0.04 MRR (significant); squaring gains +0.03 to +0.05 MRR on every fused method.
- **Behavior on the 109 traced tasks.** Fusion with behavior and learned weights reaches +0.06 recall@8ktok (13 wins / 1 loss). At this scale the behavioral neighbourhoods are the most precise: observed calls are gold ×78 more often than random, NPMI top-5 ×91, against ×17–27 for structure. But the traced tests are the ones the fix's test patch touches, the failing ones included (see Known limits).

**With the failing test (99 reproduced tasks).**

| method | acc@1 | acc@5 | MRR | recall@8ktok | file acc@1 |
|---|---|---|---|---|---|
| BM25 (issue) | 0.19 | 0.40 | 0.36 | 0.58 | 0.43 |
| SBFL (Ochiai) | 0.18 | 0.32 | 0.30 | 0.59 | 0.33 |
| BM25 + SBFL | 0.30 | **0.53** | 0.53 | 0.73 | 0.59 |
| BM25 + SBFL + graphs | 0.30 | 0.51 | 0.51 | 0.78 | 0.59 |
| dense (issue) | 0.26 | 0.46 | 0.44 | 0.70 | 0.58 |
| dense + SBFL* | **0.38** | 0.48 | **0.55** | 0.84 | **0.62** |
| dense + SBFL + graphs* | 0.34 | 0.51 | 0.52 | **0.85** | 0.60 |

Paired against SBFL: BM25 + SBFL gains +0.23 MRR (66 wins / 17 losses), and with graphs +0.19 recall@8ktok (27 / 3). The failing execution remains the largest gain on the standard benchmark too, including over the dense retriever. Against dense:
- dense + SBFL: acc@1 +0.12 [+0.04, +0.20], MRR +0.11 [+0.03, +0.18], recall@8ktok +0.14 [+0.07, +0.21];
- against BM25 + SBFL: acc@1 +0.08 and recall@8ktok +0.11 (significant), MRR +0.02 (not significant).

**Over a dense retriever (100 traced tasks, 91 with a failing test).** CodeRankEmbed, the dense baseline of SweRank, is used as the text signal in place of BM25 (`dense` extra: CPU torch, units cut at 512 tokens, vectors cached in SQLite). Encoding the 131k distinct units of these tasks took 7 h on the CPU. Full report: `report-dense-traced.md`.

| query | method | acc@1 | acc@5 | MRR | recall@8ktok | file acc@1 | file acc@5 |
|---|---|---|---|---|---|---|---|
| issue | BM25 | 0.20 | 0.41 | 0.38 | 0.60 | 0.44 | 0.78 |
| issue | dense | **0.27** | **0.51** | **0.47** | 0.72 | **0.60** | 0.83 |
| issue | dense + fusion (all graphs) | 0.21 | 0.48 | 0.42 | **0.78** | 0.58 | **0.86** |
| issue + test | BM25 + SBFL | 0.32 | **0.54** | **0.54** | 0.73 | **0.60** | 0.82 |
| issue + test | dense | 0.27 | 0.48 | 0.44 | 0.70 | 0.58 | 0.82 |
| issue + test | dense + SBFL | **0.34** | 0.48 | 0.52 | 0.82 | 0.59 | **0.85** |
| issue + test | dense + SBFL + graphs | 0.29 | 0.49 | 0.50 | **0.86** | 0.57 | 0.84 |

Paired against dense, Δ mean [95% CI] (wins / ties / losses):

| query | method | MRR | recall@8ktok |
|---|---|---|---|
| issue | + fusion (all graphs) | −0.053 [−0.101, −0.006] | +0.059 [+0.018, +0.108] (9/90/1) |
| issue + test | + SBFL | +0.077 [−0.009, +0.166] | +0.124 [+0.035, +0.219] (19/65/7) |
| issue + test | + SBFL + graphs | +0.053 [−0.033, +0.146] | +0.160 [+0.071, +0.255] (22/62/7) |

- **The dense retriever is the stronger text signal.** Against BM25: +0.09 MRR and +0.11 recall@8ktok (significant), file acc@1 0.60 against 0.44. It stays below SweRank's published CodeRankEmbed numbers. Their setting differs: Lite rather than Verified, functions only, and their own truncation.
- **The failing execution still adds recall over a dense retriever:** +0.12 recall@8ktok with SBFL, +0.16 with SBFL and graphs. dense + SBFL + graphs has the best recall@8ktok of the whole benchmark, 0.86. Its MRR gain (+0.08) is no longer significant, whereas over BM25 SBFL gains +0.18.
- **Graphs trade precision for recall over dense:** −0.05 MRR and +0.06 recall@8ktok, both significant. Over BM25 they cost no MRR. The fusion recipe is the one built for BM25, and normalised dense scores decay more slowly down the ranking. The 2nd, 10th and 100th units score 0.97, 0.80 and 0.57 of the top one, against 0.84, 0.60 and 0.37 for BM25 (medians over 10 tasks). So graph votes and SBFL reorder dense's top more easily.

**Dense scores calibrated to BM25's decay (`--dense-power 2`).** Squaring the normalised cosines leaves the dense ranking unchanged. It brings their decay to BM25's (0.94, 0.64 and 0.32 at ranks 2, 10 and 100). The exponent comes from score shapes, not from gold labels. It was chosen after the uncalibrated run above, so it still has to be confirmed on the mined benchmarks. Full report: `report-dense2-traced.md`.

| query | method | acc@1 | acc@5 | MRR | recall@8ktok | file acc@1 |
|---|---|---|---|---|---|---|
| issue | dense | 0.27 | 0.51 | 0.47 | 0.72 | 0.60 |
| issue | dense + fusion (all graphs) | 0.27 | 0.51 | 0.47 | **0.78** | **0.64** |
| issue + test | BM25 + SBFL | 0.32 | **0.54** | 0.54 | 0.73 | 0.60 |
| issue + test | dense + SBFL | **0.40** | 0.51 | **0.55** | 0.84 | **0.64** |
| issue + test | dense + SBFL + graphs | 0.36 | 0.52 | 0.53 | **0.86** | 0.63 |

Paired against dense, Δ mean [95% CI] (wins / ties / losses):

| query | method | MRR | acc@1 | recall@8ktok |
|---|---|---|---|---|
| issue | + fusion (all graphs) | +0.001 [−0.031, +0.032] | +0.00 | +0.066 [+0.025, +0.116] (10/90/0) |
| issue + test | + SBFL | **+0.110 [+0.031, +0.194]** (43/32/16) | **+0.12 [+0.03, +0.21]** | **+0.141 [+0.073, +0.224]** (18/69/4) |
| issue + test | + SBFL + graphs | +0.086 [+0.008, +0.170] | +0.09 [+0.00, +0.19] | **+0.162 [+0.074, +0.255]** (22/63/6) |

- **With the calibration, the failing execution adds significantly on every measure over a strong dense retriever.**
  - Tasks with the bug ranked first go from 27% to 40%.
  - MRR: +0.11. recall@8ktok: +0.14.
  - dense + SBFL also beats BM25 + SBFL on recall@8ktok (+0.11, significant) and acc@1 (+0.08).
- **Graphs become a free recall gain:** +0.07 recall@8ktok, 10 wins and no loss, with MRR unchanged (it had lost 0.05 uncalibrated). Over dense + SBFL, graphs add only +0.02 recall (not significant).
- **Check on independent data: the mined apairo and sqlglot bugs** (`bench/{apairo,sqlglot}/report-dense{1,2}.md`). Over 24 cells, fused dense methods × 4 query forms × 2 repositories:
  - Power 2 against power 1: MRR better in 15 (5 significant) and never significantly worse. recall@8ktok is even (11 better, 12 worse, 1 significant each way). So the calibration carries over, for precision.
  - SBFL over dense is significant on MRR in all 4 mined settings (+0.16 to +0.21) at either power.
  - Dense itself does not beat BM25 on commit-message queries. apairo MRR: 0.48 against 0.50 (title), 0.44 against 0.52 (masked). sqlglot MRR: 0.40 against 0.35 (title), 0.39 against 0.37 (masked). Its lead is on issue text, the kind of text it was trained on.

## Results: SBFL on the trace layers

Plain SBFL scores a function by whether the failing tests ran it. The trace layers split a function into finer elements, each with a spectrum of its own: its lines, its branch arcs, its calling contexts, the shapes it returns, and the exceptions it raises, catches or lets through. An element scores Ochiai, and a function scores its best element (`layer_spectra.py`), as statement-level SBFL is lifted to methods. Full report: `report-layers.md`, over the 109 traced tasks, 99 of them with a failing test.

| method (issue + failing test) | acc@1 | acc@5 | MRR | recall@8ktok | file acc@1 |
|---|---|---|---|---|---|
| SBFL (functions) | 0.18 | 0.32 | 0.30 | 0.59 | 0.33 |
| SBFL (lines) | 0.27 | 0.43 | 0.42 | 0.71 | 0.46 |
| dense | 0.26 | 0.46 | 0.44 | 0.70 | 0.58 |
| dense + SBFL (functions) | 0.38 | 0.47 | 0.54 | 0.84 | 0.62 |
| dense + SBFL (lines) | **0.46** | 0.58 | 0.63 | 0.84 | 0.68 |
| dense + SBFL (arcs) | **0.46** | **0.61** | **0.65** | 0.84 | **0.69** |

Means over each method's tasks: 99, or 98 with lines and 97 with arcs. A layer is missing where the failing tests left nothing in it. Each layer paired against the function spectrum with the same text signal, on the tasks both have (Δ mean [95% CI]):

| layer | with | acc@1 | MRR | recall@8ktok |
|---|---|---|---|---|
| lines | none | **+0.08** [+0.02, +0.14] | **+0.12** [+0.06, +0.18] | **+0.12** [+0.05, +0.20] |
| lines | BM25 | **+0.08** [+0.02, +0.15] | **+0.07** [+0.02, +0.12] | +0.04 [−0.01, +0.10] |
| lines | dense | **+0.07** [+0.02, +0.13] | **+0.08** [+0.03, +0.13] | −0.01 [−0.05, +0.04] |
| arcs | none | **+0.09** [+0.01, +0.18] | **+0.13** [+0.05, +0.21] | +0.07 [−0.03, +0.16] |
| arcs | dense | +0.07 [−0.01, +0.16] | **+0.10** [+0.02, +0.17] | −0.00 [−0.06, +0.05] |
| calling contexts | none | **−0.08** [−0.15, −0.01] | **−0.11** [−0.17, −0.06] | −0.03 [−0.10, +0.05] |
| calling contexts | dense | −0.01 [−0.08, +0.06] | +0.02 [−0.05, +0.08] | −0.04 [−0.11, +0.02] |
| return shapes | dense | +0.00 [−0.06, +0.06] | −0.01 [−0.06, +0.05] | −0.04 [−0.10, +0.02] |
| exceptions (78 tasks) | none | **+0.13** [+0.03, +0.24] | +0.11 [−0.00, +0.23] | −0.11 [−0.25, +0.03] |
| exceptions (78 tasks) | dense | −0.08 [−0.18, +0.03] | −0.04 [−0.13, +0.06] | +0.01 [−0.07, +0.08] |
| every layer, pooled | dense | +0.01 [−0.06, +0.08] | +0.05 [−0.00, +0.11] | +0.00 [−0.06, +0.07] |

- **Lines and branch arcs make the failing execution sharper.** With the dense retriever, the tasks whose bug ranks first go from 38% to 46%, and MRR from 0.54 to 0.63. This is the classic result of fault localization, where statement-level spectra beat method-level ones, found again on the standard benchmark. Recall within a budget stays the same: the gain is at the top of the ranking.
- **The other layers add nothing over the text.** Calling contexts, return shapes and exceptions do not help, and pooling every layer does worse than lines alone. A function scores its best element, and a calling context or a return shape is often seen by the failing test alone, so many functions tie at the top score.
- **The report's table is biased.** It averages over the 77 tasks where every layer exists, and the exception layer exists only where the failing test meets an exception. The paired deltas above use the tasks each pair shares; the report now gives them too.
- **Caveat.** 18 new methods were measured at once. Lines and arcs were the hypothesis set beforehand; the other layers are exploratory.

**Check on the mined bugs.** `prepare -l` and `reproduce -l` trace the mined tasks' suites and fix tests with the layers. The fix's tests go into a copy of the index (`repro.db`), so the text-only regimes do not see them.
- **apairo** (38 reproduced tasks, `bench/apairo/report-layers.md`):
  - lines against functions, without text: MRR +0.11 [+0.01, +0.23];
  - dense + lines against dense + functions, masked query: acc@1 +0.11 [+0.03, +0.21], MRR +0.12 [+0.05, +0.21]; title query: MRR +0.09 [+0.01, +0.18];
  - arcs match lines on MRR, but lose recall@8ktok, by up to 0.06, significantly in three of the five pairs.
- **sqlglot** (40 reproduced tasks, `bench/sqlglot/report-layers.md`). Its suites were traced with lines only: with every layer, five at a time, they ran out of memory.
  - Without text, lines and arcs beat functions again: lines acc@1 +0.13 [+0.03, +0.25]; arcs acc@1 +0.15 [+0.05, +0.28], MRR +0.16 [+0.02, +0.31].
  - Over dense they add nothing: acc@1 +0.00 [−0.10, +0.10] and MRR −0.01 to +0.01 with either query. With BM25 the gain is positive but not significant.
- **So the finer spectrum always sharpens the execution alone.** Over a dense retriever it pays on SWE-bench and apairo, and not on sqlglot. Why is not measured; sqlglot's bugs rarely crash (3 of 40) and produce wrong output instead.

## Results: a cascade, the top K reordered by an LLM

Cheap retrieval narrows the code to K candidates, then an LLM reorders them. Each stage sits at the cost it needs, as "The Embedder's Dilemma" (COLM 2026) recommends: embeddings for candidates, an LLM for reasoning over the shortlist.

```bash
code-behaved-bench rerank traced.jsonl -o rerank-haiku.jsonl --thinking 0 -j 4 --max-cost 13 \
    -s dense:30 -s dense:30:test -s dense+sbfl-lines:30 \
    -s dense+sbfl-lines:30:context -s dense+sbfl-lines:10:context
```

- **The LLM** is Claude Haiku 4.5, through `claude -p` without tools or thinking. It reads the issue and the K candidates' source (80 lines at most each), and returns every candidate in the order it would change them.
- **`test`** adds the failing tests' names and the test patch.
- **`context`** adds a note on each candidate: whether the failing tests run it, which of its lines they run and few passing tests do (marked `!`), whether it is on a traceback, and which other candidates it calls or is called by. That is the small subgraph the LLM reasons on.

99 reproduced tasks, one answer per task and stage, 495 answers, $11.88 in all (`rerank-haiku.jsonl`, `report-rerank.md`).

| first stage | K | LLM told | acc@1 | acc@5 | MRR | file acc@1 | gold in candidates | $ / task |
|---|---|---|---|---|---|---|---|---|
| dense | – | – | 0.26 | 0.46 | 0.44 | 0.58 | | |
| dense + SBFL (lines) | – | – | 0.45 | 0.58 | 0.62 | 0.68 | | |
| dense | 30 | issue | 0.48 | 0.60 | 0.70 | 0.75 | 0.70 | 0.024 |
| dense | 30 | issue, tests | 0.53 | 0.62 | 0.73 | 0.79 | 0.70 | 0.026 |
| dense + SBFL (lines) | 30 | issue, tests | 0.64 | 0.74 | 0.85 | 0.87 | 0.85 | 0.027 |
| dense + SBFL (lines) | 30 | issue, tests, context | **0.65** | **0.75** | **0.86** | **0.88** | 0.85 | 0.029 |
| dense + SBFL (lines) | 10 | issue, tests, context | 0.60 | 0.69 | 0.80 | 0.85 | 0.75 | 0.015 |

"Gold in candidates" is the share of the gold units among the K candidates: the ceiling the first stage sets.

Paired, Δ mean [95% CI] (wins/losses):

| comparison | acc@1 | MRR |
|---|---|---|
| Haiku over its first stage: dense, K = 30 | **+0.22** [+0.13, +0.31] (24/2) | **+0.26** [+0.18, +0.34] (40/4) |
| telling Haiku the failing tests (dense, K = 30) | **+0.04** [+0.01, +0.08] (4/0) | **+0.03** [+0.01, +0.06] (7/1) |
| first stage with the line spectrum, same prompt | **+0.11** [+0.03, +0.19] (14/3) | **+0.12** [+0.04, +0.20] (24/10) |
| context notes on the candidates | +0.01 [−0.03, +0.05] (3/2) | +0.01 [−0.02, +0.04] (6/4) |
| K = 10 against K = 30 (with context) | **−0.05** [−0.09, −0.01] (0/5) | **−0.06** [−0.11, −0.02] (2/10) |

- **The LLM stage is the largest gain of the benchmark.** Over the dense top 30, Haiku nearly doubles acc@1 (0.26 → 0.48) and raises MRR by 0.26, for $0.024 a task. That is a tenth of a Haiku agent run on the same tasks ($0.28).
- **The cheap stage sets the ceiling, and the execution raises it.** With the same prompt, a first stage that adds the line spectrum gains 0.11 acc@1.
  - The code to change is among the 30 candidates in 85% of cases, against 70%.
  - When it is all there, Haiku ranks it first about as often either way: 0.80 with the line spectrum, against 0.81 with dense alone.
  - So the gain is the ceiling, not a better reading. The execution works best as a filter in front of the LLM.
- **The subgraph as context adds nothing measurable.** The notes on execution and call links leave acc@1 unchanged (+0.01). Haiku without thinking gets what it needs from the issue, the test patch and the code; a stronger model might use the notes.
- **K is a cost lever with a price.** K = 10 halves the cost and loses 0.05 acc@1, because the ceiling drops from 0.85 to 0.75. With fewer distractors, Haiku ranks the gold first more often when it is there (0.86).
- **Thinking is not measured yet.** Claude Code's default thinking budget tripled the cost of an answer ($0.08: 7k to 24k output tokens). On a 5-task pilot, it changed nothing with the line spectrum, and one task with dense alone (MRR 0.60 against 0.44), which is too few to tell. The campaign runs without it; with it, the whole set would cost about $40.
- **Caveats.**
  - SWE-bench Verified is public, so Haiku may have seen these fixes. The check below, on bugs it cannot have seen, gives the same picture.
  - There is one answer per task and stage, and answers vary from one call to the next.
  - Only the tasks reproduced by a failing test are asked.

**Check on bugs Haiku cannot have seen.** Every mined fix of apairo (May to September 2026) and sqlglot (August and September 2026) is later than Haiku 4.5's release in October 2025. The same five stages ran on their reproduced tasks, asked with the masked commit message. A stage told of the tests reads the fix commit's diff of its test files, never the fix itself (`bench/{apairo,sqlglot}/rerank-haiku.jsonl`, `report-rerank.md`; 390 answers, $9.92).

| MRR | SWE-bench (99) | apairo (38) | sqlglot (40) |
|---|---|---|---|
| dense | 0.44 | 0.38 | 0.27 |
| dense + SBFL (lines), no LLM | 0.62 | 0.70 | 0.48 |
| dense → Haiku @30 | 0.70 | 0.73 | 0.43 |
| dense → Haiku @30, told the tests | 0.73 | 0.75 | 0.47 |
| dense + SBFL (lines) → Haiku @30 | 0.85 | **0.92** | **0.67** |
| the same, with context notes | **0.86** | 0.87 | 0.66 |
| the same, K = 10 | 0.80 | 0.84 | 0.61 |

apairo's tasks change 4.7 gold units on average, so its acc@1 stays low (0.18 at best) and MRR is the measure there. On sqlglot, acc@1 goes from 0.12 (dense) to 0.40 (dense + SBFL (lines) → Haiku @30).

Paired, MRR Δ mean [95% CI]:

| comparison | SWE-bench | apairo | sqlglot |
|---|---|---|---|
| Haiku over the dense top 30 | **+0.26** [+0.18, +0.34] | **+0.35** [+0.22, +0.49] | **+0.16** [+0.06, +0.27] |
| a first stage with the failing execution, same prompt | **+0.12** [+0.04, +0.20] | **+0.17** [+0.06, +0.29] | **+0.20** [+0.08, +0.33] |
| Haiku over dense + SBFL (lines) | **+0.23** [+0.16, +0.31] | **+0.21** [+0.10, +0.33] | **+0.18** [+0.07, +0.30] |
| context notes | +0.01 [−0.02, +0.04] | **−0.05** [−0.11, −0.01] | −0.01 [−0.04, +0.02] |
| telling the tests (dense top 30) | **+0.03** [+0.01, +0.06] | +0.02 [−0.03, +0.08] | +0.04 [−0.02, +0.11] |

- **The picture holds without memorisation.** Haiku's reading gains everywhere, over either first stage. The failing execution in the first stage gains everywhere too, most on sqlglot, where the 30 candidates hold 62% of the gold units against 40% with dense alone.
- **Notes on the candidates never help,** and on apairo they cost 0.05 MRR.
- **The tests in the prompt add little.** The failing execution helps as a filter, much more than the tests do as text.

```bash
code-behaved-bench agent-swebench bench/swebench-verified/traced-100.jsonl -n 40 --reps 1 \
    --model sonnet --budget 3 -j 2 --out-dir runs/swebench-sonnet
```

The command samples traced tasks whose FAIL_TO_PASS tests fail on the base code. For each run:
- **The agent** is Claude Code, editing a host copy of the base commit with the test patch applied. It receives the issue and the failing test names.
- **Tests** run in a sandbox container of the official image. `./cb_run_tests [tests]` syncs the agent's changes into the container and runs the repository's test command there. Django test names are converted to runtests labels.
- **In the `tool` condition**, the MCP server `code-behaved mcp --sandbox` traces the failing tests in that same container for `suspects`, contrasting them with the passing tests traced beforehand.
- **Verdict:** SWE-bench's own. The changed source files go into a fresh container, the official evaluation script runs, and a run counts as resolved on `RESOLVED_FULL`.

**Validation (django-13012).** Both conditions resolve the issue ($0.17–0.20). `suspects` in the container ranks first `BaseExpression.get_group_by_cols`, the very method the gold patch overrides in `ExpressionWrapper`, contrasting the 2 failing tests with 137 traced passing tests.

**A limit seen while tracing (django-14672).** The bug crashes django's system checks before any test runs, so there is no per-test trace and the task cannot be reproduced.

### Results: Sonnet (40 tasks, 80 runs, $25.5)

40 traced tasks drawn with `--seed 0` from the 92 reproduced ones, one run per condition, `--budget 3` (`agent-sonnet-results.jsonl`).

| condition | resolved | cost $ | tokens | turns | wall s |
|---|---|---|---|---|---|
| baseline | 40/40 | 0.31 | 698,843 | 14.9 | 110 |
| tool | 40/40 | 0.32 | 741,920 | 15.7 | 115 |

Tool minus baseline, paired over the 40 tasks (mean [95% CI]):
- tokens: +43k [−75k, +182k], median +1k;
- turns: +0.8 [−0.7, +2.7];
- cost: +$0.010 [−0.036, +0.052].

**No effect on SWE-bench with Sonnet.**
- **Ceiling.** Every run resolves its task, in both conditions. The prompt names the failing tests and every run edits the gold file, so there is nothing left for localization to save. On the mined sqlglot bugs the same tool saved 19% of the tokens (`bench/agent/README.md`).
- **The tool is seldom used.** The agent calls it in 15 of the 40 runs. Those runs are the longer ones (+1.7 turns): the agent reaches for it on tasks it already finds hard, so this is selection, not a cost of the tool. The three longest tasks go both ways: sympy-19783 took 57 turns without the tool and 45 with it, while xarray-6992 took 35 without and 61 with.
- **Caveats.** SWE-bench Verified is public and old enough that the model may have seen these fixes. The tasks are those whose failing tests reproduce, so they are easier than the whole set. From 22:36 a CPU-heavy job ran alongside, slowing both conditions alike; wall time is not a primary measure.

### Results: Haiku (same 40 tasks, 80 runs, $22.3)

(`agent-haiku-results.jsonl`)

| condition | resolved | cost $ | tokens | turns | wall s |
|---|---|---|---|---|---|
| baseline | 39/40 | 0.28 | 1,407,255 | 27.7 | 144 |
| tool | 38/40 | 0.28 | 1,402,702 | 26.6 | 140 |

Tool minus baseline, paired over the 40 tasks (mean [95% CI]):
- resolved: −0.025 [−0.125, +0.050];
- tokens: −5k [−377k, +483k];
- turns: −1.2 [−5.4, +3.9].

**No effect either, because Haiku almost never calls the tool: 2 of 40 runs, 3 calls in all.** The A/B therefore measures only the tool's availability and the guidance in the system prompt, which change nothing.

- **Haiku takes twice as many turns as Sonnet (27.7 against 14.9) and still resolves 39/40.** It gets there by running the named failing tests and reading their tracebacks, a loop that leaves `suspects` little to add.
- **Unresolved runs** end `RESOLVED_PARTIAL` (xarray-6992 and sphinx-8621 with the tool) or `RESOLVED_NO` (sphinx-10614 without it). None of them comes down to the tool.

**What the two campaigns say.** In this setting the agent's own test loop already localizes. The prompt names the failing tests, the tests run in a sandbox, and the tasks are the reproducible ones. The tool can only help when:
- the agent uses it (a prompt that hands it the `suspects` output would measure the information itself); or
- localization is hard, as on the mined sqlglot bugs, where the tool saved 19% of the tokens; or
- the failing tests are not given, as in SWE-bench's own setting, where the agent first has to write a reproduction.

## Resources

- 12 bare clones: ~2 GB.
- One checkout and index per base commit (499 distinct): several GB.
- One image per traced instance: ~2.9 GB, but ~2.75 GB of it is the environment shared by the instances of one repository version, so each further instance of that version adds ~130 MB. `--remove-images` deletes each image after use.
- Memory: indexing and tracing hold a whole project per worker. `-j 3` for indexing and `-j 2` for tracing stay well under 16 GB.
