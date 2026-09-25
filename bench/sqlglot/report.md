**60 tasks** · gold units per task: mean 1.9 · raw message names a gold unit: 17% · traced: 100% · gold units executed by the tests: 85% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 40 of 60 tasks; those failing tests run 85% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 3 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: title (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.15 | 0.33 | 0.44 | 0.35 [0.25, 0.46] | 0.41 | 0.58 [0.47, 0.69] | 0.35 |
| bm25+fusion-all | 0.08 | 0.33 | 0.46 | 0.32 [0.23, 0.42] | 0.38 | 0.60 [0.48, 0.71] | 0.33 |
| grep | 0.03 | 0.15 | 0.33 | 0.15 [0.11, 0.20] | 0.02 | 0.03 [0.00, 0.08] | 0.05 |
| bm25+static | 0.13 | 0.27 | 0.44 | 0.31 [0.22, 0.41] | 0.35 | 0.54 [0.43, 0.66] | 0.28 |
| bm25+observed | 0.10 | 0.23 | 0.45 | 0.30 [0.21, 0.40] | 0.31 | 0.51 [0.40, 0.63] | 0.30 |
| bm25+npmi | 0.15 | 0.27 | 0.45 | 0.34 [0.24, 0.45] | 0.36 | 0.57 [0.46, 0.68] | 0.33 |
| bm25+fusion-structure | 0.12 | 0.32 | 0.46 | 0.35 [0.25, 0.46] | 0.37 | 0.62 [0.50, 0.73] | 0.33 |
| bm25+fusion-behavior | 0.08 | 0.32 | 0.46 | 0.33 [0.23, 0.42] | 0.37 | 0.60 [0.49, 0.71] | 0.33 |
| bm25+fusion-cv | 0.12 | 0.33 | 0.47 | 0.34 [0.25, 0.45] | 0.40 | 0.60 [0.48, 0.71] | 0.32 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr -0.030 [-0.082, +0.017] 20/16/24; recall@8ktok +0.018 [-0.006, +0.046] 4/55/1
- grep: mrr -0.202 [-0.322, -0.088] 22/1/37; recall@8ktok -0.545 [-0.657, -0.434] 0/20/40
- bm25+static: mrr -0.041 [-0.096, +0.006] 12/15/33; recall@8ktok -0.035 [-0.118, +0.048] 5/48/7
- bm25+observed: mrr -0.051 [-0.117, +0.011] 15/11/34; recall@8ktok -0.065 [-0.144, +0.007] 4/48/8
- bm25+npmi: mrr -0.011 [-0.055, +0.032] 22/15/23; recall@8ktok -0.005 [-0.047, +0.026] 3/55/2
- bm25+fusion-structure: mrr -0.002 [-0.060, +0.057] 19/15/26; recall@8ktok +0.043 [+0.011, +0.078] 8/51/1
- bm25+fusion-behavior: mrr -0.028 [-0.080, +0.021] 19/17/24; recall@8ktok +0.024 [+0.004, +0.049] 4/56/0
- bm25+fusion-cv: mrr -0.009 [-0.056, +0.031] 18/17/25; recall@8ktok +0.020 [-0.009, +0.056] 4/54/2

Reach: BM25 leaves 76 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.03%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 88.7 | 15 (20%) | 0.3% | ×9.9 |
| class | 656.1 | 25 (33%) | 0.1% | ×2.2 |
| file | 1023.2 | 36 (47%) | 0.1% | ×2.0 |
| inherit | 10.1 | 3 (4%) | 0.5% | ×17.3 |
| cochange | 128.0 | 31 (41%) | 0.4% | ×14.1 |
| observed | 84.8 | 16 (21%) | 0.3% | ×11.0 |
| npmi | 459.2 | 32 (42%) | 0.1% | ×4.1 |
| npmi top5 | 61.8 | 11 (14%) | 0.3% | ×10.4 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.25 | 2 | 2 | 0 | 1 | 1 | 0 | 0.5 |
| 1 | 0 | 2 | 2 | 0 | 1 | 1 | 1 | 0.5 |
| 2 | 0.25 | 0 | 2 | 1 | 1 | 0 | 0.5 | 0.5 |
| 3 | 0 | 2 | 2 | 0 | 1 | 1 | 0.5 | 0.5 |
| 4 | 0 | 2 | 2 | 0 | 1 | 1 | 0.5 | 0.5 |
| mean | 0.10 | 1.60 | 2.00 | 0.20 | 1.00 | 0.80 | 0.50 | 0.50 |

### Query: masked (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.10 | 0.30 | 0.51 | 0.37 [0.27, 0.47] | 0.30 | 0.58 [0.46, 0.69] | 0.22 |
| bm25+fusion-all | 0.10 | 0.28 | 0.48 | 0.38 [0.28, 0.48] | 0.35 | 0.53 [0.42, 0.65] | 0.28 |
| grep | 0.00 | 0.10 | 0.27 | 0.11 [0.08, 0.15] | 0.00 | 0.00 [0.00, 0.00] | 0.00 |
| bm25+static | 0.10 | 0.28 | 0.47 | 0.36 [0.26, 0.46] | 0.36 | 0.51 [0.40, 0.63] | 0.23 |
| bm25+observed | 0.12 | 0.22 | 0.44 | 0.35 [0.25, 0.45] | 0.33 | 0.50 [0.38, 0.61] | 0.27 |
| bm25+npmi | 0.10 | 0.23 | 0.45 | 0.31 [0.22, 0.41] | 0.34 | 0.51 [0.40, 0.62] | 0.20 |
| bm25+fusion-structure | 0.10 | 0.30 | 0.49 | 0.36 [0.26, 0.46] | 0.30 | 0.53 [0.42, 0.65] | 0.25 |
| bm25+fusion-behavior | 0.10 | 0.27 | 0.49 | 0.39 [0.30, 0.50] | 0.37 | 0.53 [0.42, 0.64] | 0.27 |
| bm25+fusion-cv | 0.07 | 0.33 | 0.47 | 0.34 [0.25, 0.43] | 0.39 | 0.56 [0.45, 0.68] | 0.27 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.014 [-0.057, +0.094] 19/15/26; recall@8ktok -0.046 [-0.107, +0.004] 2/54/4
- grep: mrr -0.255 [-0.363, -0.153] 17/3/40; recall@8ktok -0.578 [-0.689, -0.461] 0/19/41
- bm25+static: mrr -0.007 [-0.082, +0.063] 13/14/33; recall@8ktok -0.067 [-0.139, +0.006] 1/52/7
- bm25+observed: mrr -0.020 [-0.107, +0.064] 14/11/35; recall@8ktok -0.078 [-0.156, -0.000] 1/52/7
- bm25+npmi: mrr -0.055 [-0.124, +0.004] 17/12/31; recall@8ktok -0.073 [-0.160, +0.004] 4/48/8
- bm25+fusion-structure: mrr -0.007 [-0.085, +0.081] 17/10/33; recall@8ktok -0.047 [-0.111, +0.008] 2/53/5
- bm25+fusion-behavior: mrr +0.027 [-0.048, +0.110] 19/15/26; recall@8ktok -0.051 [-0.113, -0.000] 2/53/5
- bm25+fusion-cv: mrr -0.031 [-0.092, +0.033] 18/12/30; recall@8ktok -0.015 [-0.069, +0.029] 3/55/2

Reach: BM25 leaves 69 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.03%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 101.7 | 13 (19%) | 0.2% | ×8.2 |
| class | 731.5 | 24 (35%) | 0.1% | ×2.1 |
| file | 1120.3 | 35 (51%) | 0.1% | ×2.0 |
| inherit | 14.1 | 5 (7%) | 0.6% | ×22.7 |
| cochange | 174.8 | 30 (43%) | 0.3% | ×11.0 |
| observed | 105.3 | 10 (14%) | 0.2% | ×6.1 |
| npmi | 477.5 | 29 (42%) | 0.1% | ×3.9 |
| npmi top5 | 65.1 | 8 (12%) | 0.2% | ×7.9 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 2 | 2 | 0.25 | 0.5 | 2 | 0 | 0.5 | 0.5 |
| 1 | 1 | 2 | 2 | 1 | 0.5 | 0 | 1 | 0.25 |
| 2 | 1 | 1 | 2 | 0 | 0.25 | 0 | 1 | 0.5 |
| 3 | 2 | 1 | 1 | 0 | 1 | 2 | 0 | 0.5 |
| 4 | 2 | 2 | 1 | 0 | 1 | 0 | 2 | 0.5 |
| mean | 1.60 | 1.60 | 1.25 | 0.30 | 0.95 | 0.40 | 0.90 | 0.45 |

### Query: message (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.18 | 0.33 | 0.54 | 0.46 [0.35, 0.57] | 0.41 | 0.65 [0.54, 0.75] | 0.37 |
| bm25+fusion-all | 0.15 | 0.38 | 0.52 | 0.46 [0.35, 0.57] | 0.42 | 0.65 [0.53, 0.75] | 0.42 |
| grep | 0.02 | 0.10 | 0.35 | 0.13 [0.09, 0.18] | 0.00 | 0.00 [0.00, 0.00] | 0.02 |
| bm25+static | 0.18 | 0.32 | 0.53 | 0.46 [0.35, 0.56] | 0.38 | 0.61 [0.51, 0.72] | 0.40 |
| bm25+observed | 0.13 | 0.22 | 0.51 | 0.42 [0.31, 0.54] | 0.33 | 0.60 [0.49, 0.70] | 0.42 |
| bm25+npmi | 0.13 | 0.32 | 0.48 | 0.40 [0.30, 0.51] | 0.38 | 0.60 [0.49, 0.71] | 0.35 |
| bm25+fusion-structure | 0.15 | 0.37 | 0.53 | 0.46 [0.35, 0.57] | 0.40 | 0.64 [0.53, 0.75] | 0.40 |
| bm25+fusion-behavior | 0.15 | 0.35 | 0.53 | 0.47 [0.36, 0.58] | 0.42 | 0.65 [0.54, 0.75] | 0.42 |
| bm25+fusion-cv | 0.17 | 0.37 | 0.55 | 0.47 [0.36, 0.58] | 0.44 | 0.62 [0.52, 0.73] | 0.42 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.006 [-0.066, +0.081] 19/19/22; recall@8ktok +0.001 [-0.043, +0.039] 4/54/2
- grep: mrr -0.321 [-0.437, -0.206] 16/0/44; recall@8ktok -0.645 [-0.748, -0.539] 0/13/47
- bm25+static: mrr -0.000 [-0.055, +0.057] 13/21/26; recall@8ktok -0.031 [-0.111, +0.053] 4/50/6
- bm25+observed: mrr -0.032 [-0.112, +0.042] 13/17/30; recall@8ktok -0.047 [-0.122, +0.025] 3/51/6
- bm25+npmi: mrr -0.052 [-0.121, +0.006] 15/18/27; recall@8ktok -0.043 [-0.107, +0.013] 3/52/5
- bm25+fusion-structure: mrr +0.005 [-0.066, +0.077] 19/19/22; recall@8ktok -0.006 [-0.064, +0.044] 5/52/3
- bm25+fusion-behavior: mrr +0.011 [-0.060, +0.086] 19/21/20; recall@8ktok +0.007 [-0.036, +0.043] 4/55/1
- bm25+fusion-cv: mrr +0.017 [-0.052, +0.088] 19/22/19; recall@8ktok -0.021 [-0.075, +0.025] 3/54/3

Reach: BM25 leaves 64 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.02%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 96.6 | 16 (25%) | 0.3% | ×11.5 |
| class | 639.8 | 28 (44%) | 0.1% | ×3.0 |
| file | 964.2 | 36 (56%) | 0.1% | ×2.6 |
| inherit | 13.7 | 4 (6%) | 0.5% | ×20.2 |
| cochange | 172.2 | 30 (47%) | 0.3% | ×12.1 |
| observed | 96.7 | 12 (19%) | 0.2% | ×8.6 |
| npmi | 464.2 | 24 (38%) | 0.1% | ×3.6 |
| npmi top5 | 63.8 | 5 (8%) | 0.1% | ×5.4 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 1 | 0.25 | 2 | 0.25 | 0 | 0 | 1 | 0.5 |
| 1 | 0.5 | 1 | 2 | 0.5 | 1 | 0 | 1 | 0.25 |
| 2 | 1 | 0 | 2 | 0 | 0.25 | 0 | 0.25 | 0.5 |
| 3 | 0.5 | 1 | 2 | 0.5 | 1 | 0 | 1 | 0.25 |
| 4 | 0 | 1 | 1 | 1 | 1 | 0 | 0.25 | 0.5 |
| mean | 0.60 | 0.65 | 1.80 | 0.45 | 0.65 | 0.00 | 0.70 | 0.40 |

### Query: title+test (40 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.17 | 0.33 | 0.43 | 0.35 [0.22, 0.48] | 0.43 | 0.55 [0.41, 0.69] | 0.30 |
| bm25+fusion-all | 0.12 | 0.35 | 0.46 | 0.33 [0.21, 0.46] | 0.38 | 0.57 [0.43, 0.72] | 0.30 |
| sbfl | 0.05 | 0.28 | 0.39 | 0.21 [0.12, 0.32] | 0.21 | 0.46 [0.32, 0.61] | 0.12 |
| bm25+sbfl | 0.17 | 0.42 | 0.67 | 0.45 [0.34, 0.57] | 0.50 | 0.68 [0.53, 0.81] | 0.38 |
| fusion+sbfl | 0.20 | 0.40 | 0.63 | 0.46 [0.33, 0.59] | 0.47 | 0.67 [0.52, 0.80] | 0.40 |
| sbfl+graphs | 0.07 | 0.25 | 0.44 | 0.22 [0.13, 0.33] | 0.23 | 0.46 [0.31, 0.60] | 0.25 |
| bm25+sbfl+graphs | 0.25 | 0.47 | 0.65 | 0.50 [0.37, 0.62] | 0.50 | 0.70 [0.56, 0.82] | 0.47 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.136 [-0.007, +0.295] 19/3/18; recall@8ktok +0.089 [-0.071, +0.260] 11/22/7
- bm25+fusion-all: mrr +0.116 [-0.025, +0.259] 20/2/18; recall@8ktok +0.110 [-0.049, +0.276] 13/21/6
- bm25+sbfl: mrr +0.243 [+0.133, +0.358] 29/8/3; recall@8ktok +0.214 [+0.085, +0.354] 13/26/1
- fusion+sbfl: mrr +0.246 [+0.127, +0.368] 28/7/5; recall@8ktok +0.207 [+0.078, +0.348] 13/25/2
- sbfl+graphs: mrr +0.012 [-0.053, +0.076] 18/6/16; recall@8ktok -0.006 [-0.086, +0.075] 3/35/2
- bm25+sbfl+graphs: mrr +0.284 [+0.165, +0.403] 31/5/4; recall@8ktok +0.232 [+0.097, +0.378] 14/24/2

### Query: masked+test (40 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.10 | 0.23 | 0.45 | 0.31 [0.19, 0.43] | 0.30 | 0.51 [0.36, 0.65] | 0.20 |
| bm25+fusion-all | 0.07 | 0.25 | 0.40 | 0.29 [0.18, 0.41] | 0.32 | 0.44 [0.30, 0.59] | 0.17 |
| sbfl | 0.05 | 0.28 | 0.39 | 0.21 [0.12, 0.32] | 0.21 | 0.46 [0.32, 0.61] | 0.12 |
| bm25+sbfl | 0.23 | 0.38 | 0.67 | 0.48 [0.35, 0.61] | 0.42 | 0.63 [0.48, 0.77] | 0.35 |
| fusion+sbfl | 0.20 | 0.38 | 0.65 | 0.46 [0.34, 0.59] | 0.41 | 0.65 [0.51, 0.79] | 0.38 |
| sbfl+graphs | 0.07 | 0.25 | 0.44 | 0.22 [0.13, 0.33] | 0.23 | 0.46 [0.31, 0.60] | 0.25 |
| bm25+sbfl+graphs | 0.23 | 0.35 | 0.62 | 0.48 [0.35, 0.62] | 0.42 | 0.67 [0.52, 0.80] | 0.40 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.096 [-0.051, +0.244] 20/2/18; recall@8ktok +0.042 [-0.162, +0.238] 12/18/10
- bm25+fusion-all: mrr +0.078 [-0.056, +0.211] 20/2/18; recall@8ktok -0.025 [-0.229, +0.184] 12/16/12
- bm25+sbfl: mrr +0.268 [+0.140, +0.397] 28/5/7; recall@8ktok +0.168 [+0.038, +0.300] 12/25/3
- fusion+sbfl: mrr +0.251 [+0.135, +0.370] 29/5/6; recall@8ktok +0.191 [+0.055, +0.341] 13/23/4
- sbfl+graphs: mrr +0.012 [-0.053, +0.076] 18/6/16; recall@8ktok -0.006 [-0.086, +0.075] 3/35/2
- bm25+sbfl+graphs: mrr +0.269 [+0.130, +0.404] 28/5/7; recall@8ktok +0.203 [+0.061, +0.357] 13/23/4

### Query: title+stack (3 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.00 | 0.00 | 0.04 [0.01, 0.07] | 0.00 | 0.17 [0.00, 0.50] | 0.00 |
| bm25+fusion-all | 0.00 | 0.00 | 0.00 | 0.03 [0.02, 0.03] | 0.00 | 0.17 [0.00, 0.50] | 0.00 |
| sbfl | 0.00 | 0.33 | 0.33 | 0.13 [0.05, 0.25] | 0.03 | 0.22 [0.00, 0.50] | 0.00 |
| bm25+sbfl | 0.00 | 0.00 | 0.36 | 0.27 [0.07, 0.50] | 0.03 | 0.22 [0.00, 0.50] | 0.33 |
| stack | 0.00 | 0.00 | 0.05 | 0.17 [0.00, 0.50] | 0.03 | 0.05 [0.00, 0.15] | 0.00 |
| bm25+stack | 0.00 | 0.00 | 0.03 | 0.06 [0.01, 0.14] | 0.00 | 0.19 [0.00, 0.50] | 0.00 |
| bm25+stack+graphs | 0.00 | 0.00 | 0.00 | 0.04 [0.02, 0.07] | 0.00 | 0.03 [0.00, 0.08] | 0.00 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr -0.011 [-0.037, +0.011] 1/0/2; recall@8ktok +0.000 [+0.000, +0.000] 0/3/0
- sbfl: mrr +0.089 [+0.019, +0.212] 3/0/0; recall@8ktok +0.051 [+0.000, +0.154] 1/2/0
- bm25+sbfl: mrr +0.234 [+0.063, +0.429] 3/0/0; recall@8ktok +0.051 [+0.000, +0.154] 1/2/0
- stack: mrr +0.128 [-0.035, +0.429] 1/0/2; recall@8ktok -0.115 [-0.500, +0.154] 1/1/1
- bm25+stack: mrr +0.022 [-0.005, +0.071] 1/0/2; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0
- bm25+stack+graphs: mrr -0.001 [-0.011, +0.009] 1/1/1; recall@8ktok -0.141 [-0.500, +0.077] 1/1/1

### Query: masked+stack (3 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.00 | 0.33 | 0.08 [0.01, 0.17] | 0.00 | 0.33 [0.00, 1.00] | 0.00 |
| bm25+fusion-all | 0.00 | 0.33 | 0.33 | 0.18 [0.01, 0.50] | 0.17 | 0.33 [0.00, 1.00] | 0.33 |
| sbfl | 0.00 | 0.33 | 0.33 | 0.13 [0.05, 0.25] | 0.03 | 0.22 [0.00, 0.50] | 0.00 |
| bm25+sbfl | 0.00 | 0.00 | 0.53 | 0.58 [0.25, 1.00] | 0.19 | 0.22 [0.00, 0.50] | 0.33 |
| stack | 0.00 | 0.00 | 0.05 | 0.17 [0.00, 0.50] | 0.03 | 0.05 [0.00, 0.15] | 0.00 |
| bm25+stack | 0.00 | 0.00 | 0.36 | 0.09 [0.01, 0.14] | 0.00 | 0.36 [0.00, 1.00] | 0.00 |
| bm25+stack+graphs | 0.00 | 0.00 | 0.33 | 0.10 [0.01, 0.20] | 0.00 | 0.36 [0.00, 1.00] | 0.00 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.101 [-0.029, +0.333] 1/0/2; recall@8ktok +0.000 [+0.000, +0.000] 0/3/0
- sbfl: mrr +0.049 [-0.121, +0.236] 2/0/1; recall@8ktok -0.115 [-1.000, +0.500] 2/0/1
- bm25+sbfl: mrr +0.503 [+0.236, +0.833] 3/0/0; recall@8ktok -0.115 [-0.500, +0.154] 1/1/1
- stack: mrr +0.088 [-0.166, +0.441] 1/0/2; recall@8ktok -0.282 [-1.000, +0.154] 1/1/1
- bm25+stack: mrr +0.009 [-0.024, +0.052] 1/0/2; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0
- bm25+stack+graphs: mrr +0.017 [-0.007, +0.033] 2/0/1; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0

