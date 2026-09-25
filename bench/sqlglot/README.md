# Benchmark: sqlglot

There are 60 localization tasks: the 60 most recent `fix(...)` commits of [sqlglot](https://github.com/tobymao/sqlglot) (history up to `a3884168f`, 2026-09-24).

sqlglot is about 7× apairo: 81k lines of source, and 6.2k units per commit versus ~400. The tasks are also harder: typically one gold unit (mean 1.9), and only 17 % of the messages name one.

## Reproduce

```bash
git clone https://github.com/tobymao/sqlglot ~/.cache/code-behaved/repos/sqlglot
code-behaved-bench mine ~/.cache/code-behaved/repos/sqlglot -o bench/sqlglot/tasks.jsonl \
    --pattern '(?i)^fix\b' --limit 60

V=~/.cache/code-behaved/bench/venvs/sqlglot
uv venv --python 3.12 $V
uv pip install --python $V/bin/python pytest duckdb pandas python-dateutil pytz typing_extensions

code-behaved-bench prepare bench/sqlglot/tasks.jsonl --python $V/bin/python -j 5   # ~55 min
code-behaved-bench run bench/sqlglot/tasks.jsonl -o results.jsonl                   # ~4 min
```

All 60 base commits trace, every suite passes, and no frame is lost:
- about 1,250 traced tests each;
- ~200 s per commit traced, against 100 s without the tracer;
- 67 MB of index per commit.

## What it says

1. **At this size, grep is useless and BM25 carries everything.** Grep's recall@8ktok is ≤ 0.03.
2. **Expanding by any single graph hurts:** recall@8ktok −0.03 to −0.08.
3. **Fusion helps only with the title query.** Recall@8ktok:
   - title, fusion-structure: +0.043 [+0.011, +0.078], 8/51/1;
   - title, fusion-behavior: +0.024 [+0.004, +0.049], 0 losses;
   - masked: the fusions lose about 0.05;
   - raw message: neutral.
4. **The graphs are far more discriminative here than on apairo.** Against a random draw (0.03 %), each graph's one-hop neighbourhood of the BM25 hits is gold:

   | graph | lift |
   |---|---|
   | inherit | ×17–23 |
   | cochange | ×11–14 |
   | static | ×8–12 |
   | observed | ×6–11 |
   | npmi top5 | ×5–10 |
   | class, file | ×2–3 |

   On apairo, every graph lifted about ×3.
5. **Agreement still predicts gold.** Among the precise graphs (static, inherit, cochange, observed, npmi top5), with the masked query, a candidate reached by 1 graph is gold ×6 random, by 2 graphs ×10, by 3+ ×16.
6. **So the aggregation rule is at fault, not the graphs.** sqlglot's `Parser` and `Generator` classes have over a thousand methods, so the `class` and `file` graphs offer 700–1,100 candidates per task. With the same weight as the precise graphs, they drown them. The learned weights move from fold to fold and don't fix it.

## With a failing test

The fix's tests are laid over the code before the fix and run under the tracer. For the tasks where they fail, a reproduction of the bug, text and execution can be combined:

```bash
code-behaved-bench reproduce bench/sqlglot/tasks.jsonl --python $V/bin/python -j 6   # seconds
```

The fix's tests fail on the base code in 40 of the 60 tasks, and those failing tests run 85 % of the gold. Best results (title query):

| method | MRR | recall@8ktok |
|---|---|---|
| BM25 | 0.35 | 0.55 |
| text fusion | 0.33 | 0.57 |
| SBFL (Ochiai) | 0.21 | 0.46 |
| BM25 + SBFL | 0.45 | 0.68 |
| BM25 + SBFL + graphs | **0.50** | **0.70** |

- **Execution added to the text is a large, significant gain.** Compare bm25 + the failing test's spectrum (Ochiai) with bm25 alone: recall@8ktok +0.13 to +0.15 in all four settings (two repositories, title or masked query), and MRR +0.11 to +0.19.
- **It beats the best text-only method too.** Text + execution + graphs against text fusion: MRR +0.14 to +0.19 and recall@8ktok +0.11 to +0.23. All significant, in all four settings.
- **SBFL alone depends on the codebase.** On apairo it beats BM25. On sqlglot, where any SQL statement runs through hundreds of parser and generator functions, it is weak (MRR 0.21), and the text is what makes it precise.
- **Graphs add a little on top of text + execution:** recall +0.02 to +0.04, not significant. Graphs seeded by the failing execution alone help on apairo (+0.106 recall over SBFL, 10/26/1) and not on sqlglot.

This is where behavior pays: not as a neighbourhood around words, but as the record of what ran when the bug happened.

### Only the traceback

Only 3 of the 40 reproduced tasks crash inside project code. sqlglot's bugs produce wrong SQL, and the test fails on its own assert, so no conclusion can be drawn. For bugs of this kind, only the whole failing execution (SBFL) helps.

## Next

**Learning to rank over graph features.** Each graph becomes a feature of a candidate:
- its vote, and its degree;
- how many graphs and how many seeds agree on it;
- its BM25 score and rank.

A small model (logistic regression) learns how far to trust each one. It is trained across repositories (apairo ↔ sqlglot) so it cannot fit one codebase. This is the general form of "use every graph": adding a graph adds features, and the model decides what they are worth, instead of a hand-set rule in which a dense graph drowns a precise one.
