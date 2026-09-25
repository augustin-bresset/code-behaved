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

## Next

- **The regime where behavior should matter: a failing test.** 41 of the 53 tasks record the tests the fix added. Running those at the base commit and ranking by what they execute is the dynamic anchor, and it must be compared with spectrum-based fault localization (SBFL, e.g. Ochiai), the classic baseline for it.
- **A better expansion rule than max-pull from 20 seeds at α = 0.5.** For example personalized PageRank from the BM25 scores, or requiring consensus across seeds. Tune it on another repository, not on this one.
- **More tasks, for statistical power:** MetaEngineLearning, BugsInPy.
