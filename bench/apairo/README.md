# Benchmark: apairo

There are 53 localization tasks, mined from the `fix(...)` commits of [apairo](https://github.com/apairo-robotics/apairo) (history up to `5541d31`, 59 fix commits). The files:
- `tasks.jsonl`: the tasks, one per line.
- `report.md`: the results of the run below.

## Reproduce

```bash
code-behaved-bench mine ~/dev/apairo/apairo -o bench/apairo/tasks.jsonl

# Older commits import matplotlib, torch and torchvision from their conftest:
# a separate venv, so apairo's own .venv is left alone.
V=~/.cache/code-behaved/bench/venvs/apairo
uv venv --python 3.12 $V
uv pip freeze --python ~/dev/apairo/apairo/.venv/bin/python | grep -v apairo > reqs.txt
uv pip install --python $V/bin/python -r reqs.txt matplotlib
uv pip install --python $V/bin/python torch torchvision --index-url https://download.pytorch.org/whl/cpu

code-behaved-bench prepare bench/apairo/tasks.jsonl --python $V/bin/python   # ~5 min
code-behaved-bench run bench/apairo/tasks.jsonl -o results.jsonl
code-behaved-bench report results.jsonl -o bench/apairo/report.md
```

52 of the 53 base commits trace. At the remaining one, the tests import a module that is missing from that commit's tree.

- **Test results:** 13 base commits pass their whole suite and 38 have some failing tests. The traces are kept anyway: a failing test still ran its code.
- **Mapping:** no frame fell outside the checkout, and no frame lacked a static node.

## What the first run says

1. **The harness discriminates.** BM25 beats grep. With the masked query, grep loses 0.095 of recall@8ktok, CI [−0.142, −0.054], and wins on 0 of 52 tasks.
2. **Graph expansion over BM25 is at most a small gain, and not significant at n = 52.** All three graphs point the same way on recall@8ktok, but every interval includes 0. Best cases:
   - masked, observed calls: +0.062, CI [−0.002, +0.136];
   - title, NPMI: +0.036, CI [−0.001, +0.075].

   MRR barely moves.
3. **The graphs carry signal; the expansion rule wastes it.** Among the gold units BM25 misses, one hop from its top 20 hits reaches about 30 % of them, with every graph. As candidates, those neighbours are ≈ 3.5× better than a random draw. But the hit rate stays around 2.5 %, so pulling them up also pushes wrong units into the ranking.
4. **Behavior does not beat structure here, at equal candidate budget.**
   - The full co-occurrence neighbourhood reaches 52 % of the missed gold, but with 3× more candidates, so its hit rate is lower (×1.7 lift).
   - Cut to its 5 best partners per seed, it is on par with the static call graph (×3.0–3.6 vs ×3.5–3.6).
5. **A third of the gold is invisible to traces.** Only 66 % of gold units run in the base commit's tests.

## Second run: multi-graph fusion

Seven graphs:
- structure: static calls, same class, same file, inheritance;
- behavior: observed calls, NPMI co-occurrence;
- history: git co-change before the base commit.

Each votes for the neighbours of the top BM25 hits, with votes normalised by √degree. The votes **add up** across seeds and graphs.

- **Fusing graphs is the first significant gain.** Each graph alone was not. With the masked query, recall@8ktok against BM25:

  | method | Δ | wins/ties/losses |
  |---|---|---|
  | fusion-structure | +0.075 [+0.029, +0.131] | 10/42/1 |
  | fusion-behavior | +0.053 [+0.020, +0.089] | 10/42/0 |
  | fusion-all | +0.052 [+0.019, +0.088] | 10/41/1 |
  | fusion-cv (weights learned on other folds) | **+0.078 [+0.031, +0.133]** | **12/40/0** |

  The same holds with the raw message, and with the title for fusion-structure and fusion-all.
- **Agreement is the mechanism.**
  - By graph count: candidates reached by the 3 first graphs are gold at 3.4 % (×4.5 random), those reached by one graph at 1.4 %.
  - By seed count: 6.6 % (×8.5) when pulled by 4+ seeds, 1.3 % by one seed.
- **Learned weights vary from fold to fold**, and no graph is consistently silenced. 52 tasks do not identify a best mix, and equal weights do about as well.
- **Behavior within fusion shifts the trade-off; it doesn't add on top.** Paired against fusion-structure, fusion-behavior raises MRR (+0.013 to +0.030) and lowers recall@8ktok (−0.015 to −0.024). None of it is significant. Co-change adds nothing measurable.

## With a failing test

The fix's tests are laid over the code before the fix and run under the tracer. For the tasks where they fail, a reproduction of the bug, text and execution can be combined:

```bash
code-behaved-bench reproduce bench/apairo/tasks.jsonl --python $V/bin/python -j 6   # seconds
```

The fix's tests fail on the base code in 37 of the 53 tasks, and those failing tests run 61 % of the gold. Best results (masked query):

| method | MRR | recall@8ktok |
|---|---|---|
| BM25 | 0.47 | 0.54 |
| text fusion | 0.53 | 0.62 |
| SBFL (Ochiai) | 0.47 | 0.66 |
| BM25 + SBFL | 0.61 | 0.69 |
| SBFL + graphs | 0.56 | **0.77** |
| BM25 + SBFL + graphs | **0.67** | 0.73 |

- **Execution added to the text is a large, significant gain.** Compare bm25 + the failing test's spectrum (Ochiai) with bm25 alone: recall@8ktok +0.13 to +0.15 in all four settings (two repositories, title or masked query), and MRR +0.11 to +0.19.
- **It beats the best text-only method too.** Text + execution + graphs against text fusion: MRR +0.14 to +0.19 and recall@8ktok +0.11 to +0.23. All significant, in all four settings.
- **SBFL alone depends on the codebase.** On apairo it beats BM25. On sqlglot, where any SQL statement runs through hundreds of parser and generator functions, it is weak (MRR 0.21), and the text is what makes it precise.
- **Graphs add a little on top of text + execution:** recall +0.02 to +0.04, not significant. Graphs seeded by the failing execution alone help on apairo (+0.106 recall over SBFL, 10/26/1) and not on sqlglot.

This is where behavior pays: not as a neighbourhood around words, but as the record of what ran when the bug happened.

### Only the traceback

Often a bug report brings no test, only the error and its traceback. In 24 of the 37 reproduced tasks, a failing test crashes inside project code, so it has a stack. In that case the traceback alone is ranked: the raising frame first, then its callers.

| method (title query) | MRR | recall@8ktok |
|---|---|---|
| BM25 | 0.39 | 0.50 |
| traceback alone | 0.59 | 0.41 |
| BM25 + traceback | **0.69** (+0.30 ✓) | 0.60 (+0.11 ✓) |
| BM25 + traceback + graphs | 0.65 (+0.26 ✓) | **0.65** (+0.16 ✓, 12/12/0) |
| BM25 + SBFL (full failing execution) | 0.64 | 0.60 |

✓ = significant against BM25. The masked query gives the same picture.

**The traceback is worth as much as the whole failing execution.** It puts the right function on top (MRR), and graphs then widen coverage.

## Next

- **The regime where behavior should matter: a failing test.** 41 of the 53 tasks record the tests the fix added. Running those at the base commit and ranking by what they execute is the dynamic anchor, and it must be compared with spectrum-based fault localization (SBFL, e.g. Ochiai), the classic baseline for it.
- **A better expansion rule than max-pull from 20 seeds at α = 0.5.** For example personalized PageRank from the BM25 scores, or requiring consensus across seeds. Tune it on another repository, not on this one.
- **More tasks, for statistical power:** MetaEngineLearning, BugsInPy.
