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

# 4. Execution (optional): trace each instance's tests in its official image.
#    Needs Docker and the `swebench` extra: pip install 'code-behaved[swebench]'.
code-behaved-bench swebench-trace bench/swebench-verified/tasks.jsonl -j 2 --remove-images
code-behaved-bench run bench/swebench-verified/tasks.jsonl -o results.jsonl   # + issue+test regimes
```

**How execution works.** SWE-bench environments run Python 3.5 to 3.11, which rules out `sys.monitoring`. `swebench-trace`:
1. takes the instance's official evaluation script (swebench 3.0.17): apply the test patch, run the repository's test command on the test files, restore them;
2. runs it in the official image `swebench/sweb.eval.x86_64.<instance>` (about 1 GB each);
3. mounts `tracing/legacy`, a self-contained `sys.setprofile` tracer written in Python 3.5 syntax. It is switched on for the test command only, not for the `pip install` or git steps. It recognizes tests by watching `test*` functions of test files start and return, so pytest, django's `runtests.py` and sympy's `bin/test` need no hook;
4. matches the official statuses parsed from the log to the traced tests. The names can be pytest ids, django's `test (module.Class)`, or sympy's bare names;
5. ingests everything with its outcome. The `FAIL_TO_PASS` tests that fail on the base code become the task's reproduction, which the failing-test regimes and `suspects` use.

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
- **Known limits:**
  - The legacy tracer records no tracebacks, so the `+stack` regimes are not available on SWE-bench yet.
  - Tests that need the network (some of requests) error out, and are excluded from the passing side.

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
- **Behavior on the 109 traced tasks.** Fusion with behavior and learned weights reaches +0.06 recall@8ktok (13 wins / 1 loss). At this scale the behavioral neighbourhoods are the most precise: observed calls are gold ×78 more often than random, NPMI top-5 ×91, against ×17–27 for structure.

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

## Agent A/B on SWE-bench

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
