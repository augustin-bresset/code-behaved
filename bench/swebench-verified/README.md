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
  - The agent A/B still runs tests on the host. On SWE-bench it will have to run them in the instance's image.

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

## Resources

- 12 bare clones: ~2 GB.
- One checkout and index per base commit (499 distinct): several GB.
- One image per traced instance: ~2.9 GB, but ~2.75 GB of it is the environment shared by the instances of one repository version, so each further instance of that version adds ~130 MB. `--remove-images` deletes each image after use.
- Memory: indexing and tracing hold a whole project per worker. `-j 3` for indexing and `-j 2` for tracing stay well under 16 GB.
