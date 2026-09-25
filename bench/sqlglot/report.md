**60 tasks** · gold units per task: mean 1.9 · raw message names a gold unit: 17% · traced: 100% · gold units executed by the tests: 85% · unreachable gold units: 0

### Query: title (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| grep | 0.03 | 0.15 | 0.33 | 0.15 [0.11, 0.20] | 0.02 | 0.03 [0.00, 0.08] | 0.05 |
| bm25 | 0.15 | 0.33 | 0.44 | 0.35 [0.25, 0.46] | 0.41 | 0.58 [0.47, 0.69] | 0.35 |
| bm25+static | 0.13 | 0.27 | 0.44 | 0.31 [0.22, 0.41] | 0.35 | 0.54 [0.43, 0.66] | 0.28 |
| bm25+observed | 0.10 | 0.23 | 0.45 | 0.30 [0.21, 0.40] | 0.31 | 0.51 [0.40, 0.63] | 0.30 |
| bm25+npmi | 0.15 | 0.27 | 0.45 | 0.34 [0.24, 0.45] | 0.36 | 0.57 [0.46, 0.68] | 0.33 |
| bm25+fusion-structure | 0.12 | 0.32 | 0.46 | 0.35 [0.25, 0.46] | 0.37 | 0.62 [0.50, 0.73] | 0.33 |
| bm25+fusion-behavior | 0.08 | 0.32 | 0.46 | 0.33 [0.23, 0.42] | 0.37 | 0.60 [0.49, 0.71] | 0.33 |
| bm25+fusion-all | 0.08 | 0.33 | 0.46 | 0.32 [0.23, 0.42] | 0.38 | 0.60 [0.48, 0.71] | 0.33 |
| bm25+fusion-cv | 0.12 | 0.33 | 0.47 | 0.34 [0.25, 0.45] | 0.40 | 0.60 [0.48, 0.71] | 0.32 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.202 [-0.322, -0.088] 22/1/37; recall@8ktok -0.545 [-0.657, -0.434] 0/20/40
- bm25+static: mrr -0.041 [-0.096, +0.006] 12/15/33; recall@8ktok -0.035 [-0.118, +0.048] 5/48/7
- bm25+observed: mrr -0.051 [-0.117, +0.011] 15/11/34; recall@8ktok -0.065 [-0.144, +0.007] 4/48/8
- bm25+npmi: mrr -0.011 [-0.055, +0.032] 22/15/23; recall@8ktok -0.005 [-0.047, +0.026] 3/55/2
- bm25+fusion-structure: mrr -0.002 [-0.060, +0.057] 19/15/26; recall@8ktok +0.043 [+0.011, +0.078] 8/51/1
- bm25+fusion-behavior: mrr -0.028 [-0.080, +0.021] 19/17/24; recall@8ktok +0.024 [+0.004, +0.049] 4/56/0
- bm25+fusion-all: mrr -0.030 [-0.082, +0.017] 20/16/24; recall@8ktok +0.018 [-0.006, +0.046] 4/55/1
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
| grep | 0.00 | 0.10 | 0.27 | 0.11 [0.08, 0.15] | 0.00 | 0.00 [0.00, 0.00] | 0.00 |
| bm25 | 0.10 | 0.30 | 0.51 | 0.37 [0.27, 0.47] | 0.30 | 0.58 [0.46, 0.69] | 0.22 |
| bm25+static | 0.10 | 0.28 | 0.47 | 0.36 [0.26, 0.46] | 0.36 | 0.51 [0.40, 0.63] | 0.23 |
| bm25+observed | 0.12 | 0.22 | 0.44 | 0.35 [0.25, 0.45] | 0.33 | 0.50 [0.38, 0.61] | 0.27 |
| bm25+npmi | 0.10 | 0.23 | 0.45 | 0.31 [0.22, 0.41] | 0.34 | 0.51 [0.40, 0.62] | 0.20 |
| bm25+fusion-structure | 0.10 | 0.30 | 0.49 | 0.36 [0.26, 0.46] | 0.30 | 0.53 [0.42, 0.65] | 0.25 |
| bm25+fusion-behavior | 0.10 | 0.27 | 0.49 | 0.39 [0.30, 0.50] | 0.37 | 0.53 [0.42, 0.64] | 0.27 |
| bm25+fusion-all | 0.10 | 0.28 | 0.48 | 0.38 [0.28, 0.48] | 0.35 | 0.53 [0.42, 0.65] | 0.28 |
| bm25+fusion-cv | 0.07 | 0.33 | 0.47 | 0.34 [0.25, 0.43] | 0.39 | 0.56 [0.45, 0.68] | 0.27 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.255 [-0.363, -0.153] 17/3/40; recall@8ktok -0.578 [-0.689, -0.461] 0/19/41
- bm25+static: mrr -0.007 [-0.082, +0.063] 13/14/33; recall@8ktok -0.067 [-0.139, +0.006] 1/52/7
- bm25+observed: mrr -0.020 [-0.107, +0.064] 14/11/35; recall@8ktok -0.078 [-0.156, -0.000] 1/52/7
- bm25+npmi: mrr -0.055 [-0.124, +0.004] 17/12/31; recall@8ktok -0.073 [-0.160, +0.004] 4/48/8
- bm25+fusion-structure: mrr -0.007 [-0.085, +0.081] 17/10/33; recall@8ktok -0.047 [-0.111, +0.008] 2/53/5
- bm25+fusion-behavior: mrr +0.027 [-0.048, +0.110] 19/15/26; recall@8ktok -0.051 [-0.113, -0.000] 2/53/5
- bm25+fusion-all: mrr +0.014 [-0.057, +0.094] 19/15/26; recall@8ktok -0.046 [-0.107, +0.004] 2/54/4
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
| grep | 0.02 | 0.10 | 0.35 | 0.13 [0.09, 0.18] | 0.00 | 0.00 [0.00, 0.00] | 0.02 |
| bm25 | 0.18 | 0.33 | 0.54 | 0.46 [0.35, 0.57] | 0.41 | 0.65 [0.54, 0.75] | 0.37 |
| bm25+static | 0.18 | 0.32 | 0.53 | 0.46 [0.35, 0.56] | 0.38 | 0.61 [0.51, 0.72] | 0.40 |
| bm25+observed | 0.13 | 0.22 | 0.51 | 0.42 [0.31, 0.54] | 0.33 | 0.60 [0.49, 0.70] | 0.42 |
| bm25+npmi | 0.13 | 0.32 | 0.48 | 0.40 [0.30, 0.51] | 0.38 | 0.60 [0.49, 0.71] | 0.35 |
| bm25+fusion-structure | 0.15 | 0.37 | 0.53 | 0.46 [0.35, 0.57] | 0.40 | 0.64 [0.53, 0.75] | 0.40 |
| bm25+fusion-behavior | 0.15 | 0.35 | 0.53 | 0.47 [0.36, 0.58] | 0.42 | 0.65 [0.54, 0.75] | 0.42 |
| bm25+fusion-all | 0.15 | 0.38 | 0.52 | 0.46 [0.35, 0.57] | 0.42 | 0.65 [0.53, 0.75] | 0.42 |
| bm25+fusion-cv | 0.17 | 0.37 | 0.55 | 0.47 [0.36, 0.58] | 0.44 | 0.62 [0.52, 0.73] | 0.42 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- grep: mrr -0.321 [-0.437, -0.206] 16/0/44; recall@8ktok -0.645 [-0.748, -0.539] 0/13/47
- bm25+static: mrr -0.000 [-0.055, +0.057] 13/21/26; recall@8ktok -0.031 [-0.111, +0.053] 4/50/6
- bm25+observed: mrr -0.032 [-0.112, +0.042] 13/17/30; recall@8ktok -0.047 [-0.122, +0.025] 3/51/6
- bm25+npmi: mrr -0.052 [-0.121, +0.006] 15/18/27; recall@8ktok -0.043 [-0.107, +0.013] 3/52/5
- bm25+fusion-structure: mrr +0.005 [-0.066, +0.077] 19/19/22; recall@8ktok -0.006 [-0.064, +0.044] 5/52/3
- bm25+fusion-behavior: mrr +0.011 [-0.060, +0.086] 19/21/20; recall@8ktok +0.007 [-0.036, +0.043] 4/55/1
- bm25+fusion-all: mrr +0.006 [-0.066, +0.081] 19/19/22; recall@8ktok +0.001 [-0.043, +0.039] 4/54/2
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
