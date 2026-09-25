**53 tasks** · gold units per task: mean 4.7 · raw message names a gold unit: 62% · traced: 98% · gold units executed by the tests: 66% · unreachable gold units: 0

### Query: title (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| grep | 0.06 | 0.17 | 0.47 | 0.47 [0.36, 0.58] | 0.35 | 0.62 [0.51, 0.73] | 0.31 |
| bm25 | 0.04 | 0.13 | 0.51 | 0.49 [0.38, 0.60] | 0.47 | 0.67 [0.57, 0.77] | 0.42 |
| bm25+static | 0.02 | 0.13 | 0.52 | 0.48 [0.37, 0.58] | 0.46 | 0.68 [0.59, 0.78] | 0.38 |
| bm25+observed | 0.06 | 0.15 | 0.49 | 0.50 [0.39, 0.61] | 0.47 | 0.67 [0.57, 0.76] | 0.40 |
| bm25+npmi | 0.04 | 0.17 | 0.51 | 0.50 [0.39, 0.61] | 0.47 | 0.70 [0.61, 0.80] | 0.40 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.016 [-0.074, +0.043] 12/20/21; recall@8ktok -0.044 [-0.104, +0.022] 3/38/12
- bm25+static: mrr -0.011 [-0.076, +0.050] 13/24/16; recall@8ktok +0.016 [-0.046, +0.076] 7/42/4
- bm25+observed: mrr +0.012 [-0.039, +0.067] 13/24/15; recall@8ktok +0.001 [-0.077, +0.075] 5/42/5
- bm25+npmi: mrr +0.010 [-0.017, +0.036] 14/28/10; recall@8ktok +0.036 [-0.001, +0.075] 7/41/4

Reach: BM25 leaves 150 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.77%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 33.5 | 47 (31%) | 2.7% | ×3.5 |
| observed | 28.8 | 40 (27%) | 2.7% | ×3.5 |
| npmi | 107.8 | 79 (53%) | 1.4% | ×1.8 |
| npmi top5 | 35.0 | 43 (29%) | 2.4% | ×3.1 |

### Query: masked (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| grep | 0.06 | 0.12 | 0.43 | 0.44 [0.34, 0.55] | 0.35 | 0.56 [0.45, 0.68] | 0.27 |
| bm25 | 0.06 | 0.10 | 0.48 | 0.51 [0.41, 0.63] | 0.40 | 0.66 [0.56, 0.76] | 0.27 |
| bm25+static | 0.06 | 0.12 | 0.51 | 0.50 [0.40, 0.61] | 0.43 | 0.71 [0.62, 0.79] | 0.31 |
| bm25+observed | 0.06 | 0.15 | 0.49 | 0.51 [0.41, 0.62] | 0.43 | 0.72 [0.63, 0.80] | 0.31 |
| bm25+npmi | 0.04 | 0.19 | 0.50 | 0.53 [0.43, 0.64] | 0.46 | 0.67 [0.57, 0.77] | 0.33 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.070 [-0.159, +0.018] 14/17/22; recall@8ktok -0.095 [-0.142, -0.054] 0/37/16
- bm25+static: mrr -0.016 [-0.078, +0.035] 16/26/11; recall@8ktok +0.050 [-0.013, +0.118] 9/38/6
- bm25+observed: mrr -0.003 [-0.057, +0.042] 15/28/9; recall@8ktok +0.062 [-0.002, +0.136] 10/36/6
- bm25+npmi: mrr +0.021 [-0.022, +0.065] 17/27/8; recall@8ktok +0.011 [-0.037, +0.051] 8/40/4

Reach: BM25 leaves 150 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.77%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 37.6 | 52 (35%) | 2.7% | ×3.5 |
| observed | 35.5 | 44 (29%) | 2.4% | ×3.1 |
| npmi | 117.7 | 78 (52%) | 1.3% | ×1.7 |
| npmi top5 | 34.5 | 41 (27%) | 2.3% | ×3.0 |

### Query: message (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| grep | 0.08 | 0.15 | 0.47 | 0.50 [0.39, 0.61] | 0.36 | 0.56 [0.45, 0.68] | 0.37 |
| bm25 | 0.08 | 0.17 | 0.57 | 0.57 [0.46, 0.67] | 0.49 | 0.71 [0.61, 0.81] | 0.38 |
| bm25+static | 0.06 | 0.15 | 0.57 | 0.57 [0.47, 0.67] | 0.48 | 0.75 [0.66, 0.82] | 0.40 |
| bm25+observed | 0.08 | 0.19 | 0.58 | 0.58 [0.48, 0.69] | 0.50 | 0.74 [0.65, 0.82] | 0.38 |
| bm25+npmi | 0.08 | 0.23 | 0.57 | 0.60 [0.49, 0.71] | 0.51 | 0.72 [0.63, 0.82] | 0.42 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.062 [-0.156, +0.027] 13/18/22; recall@8ktok -0.148 [-0.210, -0.091] 0/32/21
- bm25+static: mrr +0.005 [-0.045, +0.054] 14/30/9; recall@8ktok +0.030 [-0.032, +0.093] 9/37/7
- bm25+observed: mrr +0.018 [-0.027, +0.066] 13/31/8; recall@8ktok +0.028 [-0.034, +0.091] 7/41/4
- bm25+npmi: mrr +0.030 [-0.020, +0.088] 15/28/9; recall@8ktok +0.008 [-0.072, +0.088] 10/34/8

Reach: BM25 leaves 135 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.69%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 37.0 | 48 (36%) | 2.5% | ×3.6 |
| observed | 35.5 | 40 (30%) | 2.2% | ×3.1 |
| npmi | 114.7 | 72 (53%) | 1.2% | ×1.8 |
| npmi top5 | 35.3 | 45 (33%) | 2.5% | ×3.6 |
