# Downstream A/B: Claude Code with and without code-behaved

Does the tool make a real agent better at fixing bugs? This is the question every ranking metric in `bench/*/README.md` only approximates.

## Setup

- **30 bugs.** 15 apairo and 15 sqlglot tasks, sampled with seed 0 among those a failing test reproduces and whose fix touches ≤ 3 units.
- **Each run** starts from a fresh copy of the code before the fix, with the fix's test files laid over it. The agent gets a prompt:
  - the bug report: the fix's subject as an issue title;
  - the failing test ids;
  - the instruction to fix the source without touching tests.
- **Agent:** `claude -p`, Claude Code 2.1.283, Sonnet, `--max-budget-usd 3`, 20-minute timeout.
  - Allowed tools: file tools, plus the project's interpreter.
  - Each run is an independent session: no user settings, no inherited `CLAUDE*` variables.
- **Two conditions:**
  - `baseline`: as above.
  - `tool`: the same, plus the code-behaved MCP server (`suspects`, `callers`, `callees`, `tests_for`) and one line of guidance: "when a test fails, call `suspects` first". The effect measured is therefore that of the tool together with its usage hint.
- **Two runs per bug and condition:** 120 runs, $67.50 in total.
- **Resolved** means the fix's test files pass. They are laid over again before the check, so an edited test does not count.

```bash
code-behaved-bench agent bench/apairo/tasks.jsonl --python $V_APAIRO -n 15 --reps 2 --budget 3 -j 2 --out-dir runs/apairo
code-behaved-bench agent bench/sqlglot/tasks.jsonl --python $V_SQLGLOT -n 15 --reps 2 --budget 3 -j 2 --out-dir runs/sqlglot
code-behaved-bench agent-report all-tasks.jsonl runs/apairo runs/sqlglot
```

The raw rows are in `apairo-results.jsonl` and `sqlglot-results.jsonl`.

## Results

Tool minus baseline, paired over bugs, mean [95% bootstrap CI]. Tokens are all tokens processed, cache reads included.

| | runs | resolved | cost $ | tokens | turns | wall s |
|---|---|---|---|---|---|---|
| **all, baseline** | 60 | 98 % | 0.60 | 1.46 M | 23.8 | 190 |
| **all, tool** | 60 | 97 % | 0.52 | 1.19 M | 20.8 | 190 |
| Δ all (30 bugs) | | −0.02 [−0.05, 0] | −0.08 [−0.20, +0.00] | **−272 k [−572 k, −27 k]** | **−3.0 [−6.3, −0.1]** | +1 [−17, +18] |
| Δ apairo (15) | | 0 | −0.03 [−0.08, +0.02] | −72 k [−268 k, +78 k] | −0.5 [−4.0, +2.4] | −6 [−23, +9] |
| Δ sqlglot (15) | | −0.03 [−0.10, 0] | −0.14 [−0.37, +0.03] | −472 k [−1,067 k, +10 k] | **−5.5 [−11.3, −0.2]** | +7 [−27, +42] |

- **Resolution saturates.** With the failing test in hand, Sonnet fixes 97–98 % of these bugs either way. All 3 failures are on one hard sqlglot bug (adding DISTINCT to the SQL executor), which 3 of its 4 runs missed, in both conditions.
- **With the tool, the agent works with less.**
  - Overall: −19 % tokens (significant) and −3 turns (significant). Cost −14 % ($0.60 → $0.52), just short of significance.
  - Wall time does not move: the tool's own trace run takes seconds.
- **The effect comes from the large repository.**
  - On apairo (~400 functions) the tool changes nothing measurable.
  - On sqlglot (~6,200 functions) it saves 5.5 turns (significant), about 23 % of the tokens and 18 % of the cost (borderline).
  - The agent opens a file the real fix changed 3.6 tool calls earlier, borderline: −3.6 [−7.7, +0.1].
- **The agent uses it.** `suspects` was called in 59 of the 60 tool runs.

## Reading

With a failing test and a strong model, code-behaved does not make Claude Code fix more bugs: it already fixes nearly all of them. It makes it **cheaper on a large codebase**, with fewer turns and fewer tokens to reach the same fix. That is consistent with the offline ranking results: the execution of the failing test is the signal that matters, and it pays where the code is too large to skim.

Limits:
- 30 bugs from 2 repositories, one model, 2 runs per bug and condition;
- the failing test is given, so this is not a report-only scenario;
- the one-time cost of indexing and tracing the suite (~4 min per sqlglot commit) is not counted.
