**53 tasks** · gold units per task: mean 4.7 · raw message names a gold unit: 62% · traced: 98% · gold units executed by the tests: 66% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 37 of 53 tasks; those failing tests run 61% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 24 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: title (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.04 | 0.13 | 0.51 | 0.49 [0.38, 0.60] | 0.47 | 0.67 [0.57, 0.77] | 0.42 |
| bm25+fusion-all | 0.04 | 0.15 | 0.53 | 0.52 [0.41, 0.63] | 0.47 | 0.70 [0.61, 0.81] | 0.40 |
| grep | 0.06 | 0.17 | 0.47 | 0.47 [0.36, 0.58] | 0.35 | 0.62 [0.51, 0.73] | 0.31 |
| bm25+static | 0.02 | 0.13 | 0.52 | 0.48 [0.37, 0.58] | 0.46 | 0.68 [0.59, 0.78] | 0.38 |
| bm25+observed | 0.06 | 0.15 | 0.49 | 0.50 [0.39, 0.61] | 0.47 | 0.67 [0.57, 0.76] | 0.40 |
| bm25+npmi | 0.04 | 0.17 | 0.51 | 0.50 [0.39, 0.61] | 0.47 | 0.70 [0.61, 0.80] | 0.40 |
| bm25+fusion-structure | 0.04 | 0.15 | 0.51 | 0.51 [0.41, 0.62] | 0.47 | 0.71 [0.61, 0.81] | 0.38 |
| bm25+fusion-behavior | 0.04 | 0.15 | 0.53 | 0.53 [0.42, 0.64] | 0.47 | 0.69 [0.59, 0.79] | 0.40 |
| bm25+fusion-cv | 0.04 | 0.15 | 0.53 | 0.49 [0.39, 0.60] | 0.46 | 0.69 [0.59, 0.79] | 0.40 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.031 [-0.015, +0.086] 12/27/13; recall@8ktok +0.037 [+0.008, +0.071] 7/43/2
- grep: mrr -0.016 [-0.074, +0.043] 12/20/21; recall@8ktok -0.044 [-0.104, +0.022] 3/38/12
- bm25+static: mrr -0.011 [-0.076, +0.050] 13/24/16; recall@8ktok +0.016 [-0.046, +0.076] 7/42/4
- bm25+observed: mrr +0.012 [-0.039, +0.067] 13/24/15; recall@8ktok +0.001 [-0.077, +0.075] 5/42/5
- bm25+npmi: mrr +0.010 [-0.017, +0.036] 14/28/10; recall@8ktok +0.036 [-0.001, +0.075] 7/41/4
- bm25+fusion-structure: mrr +0.020 [-0.025, +0.069] 14/26/13; recall@8ktok +0.038 [+0.010, +0.072] 7/44/2
- bm25+fusion-behavior: mrr +0.036 [-0.007, +0.088] 13/25/14; recall@8ktok +0.024 [-0.000, +0.056] 4/47/1
- bm25+fusion-cv: mrr -0.001 [-0.055, +0.056] 13/22/17; recall@8ktok +0.020 [-0.037, +0.064] 7/44/1

Reach: BM25 leaves 150 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.77%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 33.5 | 47 (31%) | 2.7% | ×3.5 |
| class | 66.0 | 76 (51%) | 2.2% | ×2.9 |
| file | 117.9 | 100 (67%) | 1.6% | ×2.1 |
| inherit | 9.8 | 10 (7%) | 2.0% | ×2.6 |
| cochange | 114.9 | 91 (61%) | 1.5% | ×2.0 |
| observed | 28.8 | 40 (27%) | 2.7% | ×3.5 |
| npmi | 107.8 | 79 (53%) | 1.4% | ×1.8 |
| npmi top5 | 35.0 | 43 (29%) | 2.4% | ×3.1 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 1 | 1 | 0.25 | 0.5 | 0.25 | 1 | 1 | 1 |
| 1 | 2 | 2 | 1 | 0 | 0 | 1 | 0 | 1 |
| 2 | 1 | 0.5 | 2 | 0.5 | 0.25 | 1 | 0.5 | 0.5 |
| 3 | 2 | 0.5 | 1 | 1 | 1 | 0 | 0.25 | 0.5 |
| 4 | 2 | 0.5 | 2 | 1 | 0.25 | 1 | 2 | 0.5 |
| mean | 1.60 | 0.90 | 1.25 | 0.60 | 0.35 | 0.80 | 0.75 | 0.70 |

### Query: masked (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.06 | 0.10 | 0.48 | 0.51 [0.41, 0.63] | 0.40 | 0.66 [0.56, 0.76] | 0.27 |
| bm25+fusion-all | 0.04 | 0.13 | 0.54 | 0.56 [0.46, 0.67] | 0.44 | 0.71 [0.62, 0.80] | 0.35 |
| grep | 0.06 | 0.12 | 0.43 | 0.44 [0.34, 0.55] | 0.35 | 0.56 [0.45, 0.68] | 0.27 |
| bm25+static | 0.06 | 0.12 | 0.51 | 0.50 [0.40, 0.61] | 0.43 | 0.71 [0.62, 0.79] | 0.31 |
| bm25+observed | 0.06 | 0.15 | 0.49 | 0.51 [0.41, 0.62] | 0.43 | 0.72 [0.63, 0.80] | 0.31 |
| bm25+npmi | 0.04 | 0.19 | 0.50 | 0.53 [0.43, 0.64] | 0.46 | 0.67 [0.57, 0.77] | 0.33 |
| bm25+fusion-structure | 0.04 | 0.13 | 0.53 | 0.53 [0.43, 0.64] | 0.45 | 0.74 [0.64, 0.83] | 0.33 |
| bm25+fusion-behavior | 0.04 | 0.13 | 0.53 | 0.56 [0.46, 0.67] | 0.45 | 0.71 [0.62, 0.80] | 0.35 |
| bm25+fusion-cv | 0.04 | 0.13 | 0.55 | 0.53 [0.44, 0.64] | 0.43 | 0.74 [0.65, 0.82] | 0.35 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.045 [-0.030, +0.118] 18/25/9; recall@8ktok +0.052 [+0.019, +0.088] 10/41/1
- grep: mrr -0.070 [-0.159, +0.018] 14/17/22; recall@8ktok -0.095 [-0.142, -0.054] 0/37/16
- bm25+static: mrr -0.016 [-0.078, +0.035] 16/26/11; recall@8ktok +0.050 [-0.013, +0.118] 9/38/6
- bm25+observed: mrr -0.003 [-0.057, +0.042] 15/28/9; recall@8ktok +0.062 [-0.002, +0.136] 10/36/6
- bm25+npmi: mrr +0.021 [-0.022, +0.065] 17/27/8; recall@8ktok +0.011 [-0.037, +0.051] 8/40/4
- bm25+fusion-structure: mrr +0.019 [-0.055, +0.086] 19/22/12; recall@8ktok +0.075 [+0.029, +0.131] 10/42/1
- bm25+fusion-behavior: mrr +0.050 [-0.029, +0.128] 18/24/10; recall@8ktok +0.053 [+0.020, +0.089] 10/42/0
- bm25+fusion-cv: mrr +0.020 [-0.046, +0.079] 19/22/11; recall@8ktok +0.078 [+0.031, +0.133] 12/40/0

Reach: BM25 leaves 150 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.77%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 37.6 | 52 (35%) | 2.7% | ×3.5 |
| class | 71.0 | 84 (56%) | 2.3% | ×3.0 |
| file | 126.8 | 112 (75%) | 1.7% | ×2.2 |
| inherit | 13.9 | 20 (13%) | 2.8% | ×3.6 |
| cochange | 140.9 | 92 (61%) | 1.3% | ×1.6 |
| observed | 35.5 | 44 (29%) | 2.4% | ×3.1 |
| npmi | 117.7 | 78 (52%) | 1.3% | ×1.7 |
| npmi top5 | 34.5 | 41 (27%) | 2.3% | ×3.0 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.5 | 1 | 1 | 1 | 1 | 1 | 1 | 0.5 |
| 1 | 0.5 | 1 | 1 | 0.25 | 1 | 1 | 1 | 0.5 |
| 2 | 0.25 | 1 | 1 | 0 | 1 | 1 | 0.25 | 0.5 |
| 3 | 0.25 | 1 | 1 | 0 | 1 | 1 | 0.25 | 0.5 |
| 4 | 1 | 2 | 2 | 0.25 | 1 | 0 | 1 | 0.5 |
| mean | 0.50 | 1.20 | 1.20 | 0.30 | 1.00 | 0.80 | 0.70 | 0.50 |

### Query: message (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.08 | 0.17 | 0.57 | 0.57 [0.46, 0.67] | 0.49 | 0.71 [0.61, 0.81] | 0.38 |
| bm25+fusion-all | 0.08 | 0.19 | 0.61 | 0.59 [0.48, 0.69] | 0.50 | 0.78 [0.69, 0.87] | 0.44 |
| grep | 0.08 | 0.15 | 0.47 | 0.50 [0.39, 0.61] | 0.36 | 0.56 [0.45, 0.68] | 0.37 |
| bm25+static | 0.06 | 0.15 | 0.57 | 0.57 [0.47, 0.67] | 0.48 | 0.75 [0.66, 0.82] | 0.40 |
| bm25+observed | 0.08 | 0.19 | 0.58 | 0.58 [0.48, 0.69] | 0.50 | 0.74 [0.65, 0.82] | 0.38 |
| bm25+npmi | 0.08 | 0.23 | 0.57 | 0.60 [0.49, 0.71] | 0.51 | 0.72 [0.63, 0.82] | 0.42 |
| bm25+fusion-structure | 0.08 | 0.17 | 0.60 | 0.58 [0.48, 0.69] | 0.51 | 0.79 [0.69, 0.87] | 0.44 |
| bm25+fusion-behavior | 0.08 | 0.19 | 0.61 | 0.59 [0.49, 0.70] | 0.50 | 0.77 [0.68, 0.86] | 0.44 |
| bm25+fusion-cv | 0.08 | 0.17 | 0.59 | 0.57 [0.47, 0.68] | 0.48 | 0.79 [0.70, 0.87] | 0.40 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.021 [-0.049, +0.090] 14/27/11; recall@8ktok +0.066 [+0.005, +0.136] 11/36/5
- grep: mrr -0.062 [-0.156, +0.027] 13/18/22; recall@8ktok -0.148 [-0.210, -0.091] 0/32/21
- bm25+static: mrr +0.005 [-0.045, +0.054] 14/30/9; recall@8ktok +0.030 [-0.032, +0.093] 9/37/7
- bm25+observed: mrr +0.018 [-0.027, +0.066] 13/31/8; recall@8ktok +0.028 [-0.034, +0.091] 7/41/4
- bm25+npmi: mrr +0.030 [-0.020, +0.088] 15/28/9; recall@8ktok +0.008 [-0.072, +0.088] 10/34/8
- bm25+fusion-structure: mrr +0.012 [-0.049, +0.069] 16/25/12; recall@8ktok +0.070 [+0.014, +0.134] 10/39/4
- bm25+fusion-behavior: mrr +0.025 [-0.046, +0.093] 14/27/11; recall@8ktok +0.057 [-0.002, +0.124] 10/38/4
- bm25+fusion-cv: mrr +0.004 [-0.058, +0.064] 13/29/10; recall@8ktok +0.072 [+0.018, +0.132] 11/39/2

Reach: BM25 leaves 135 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.69%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 37.0 | 48 (36%) | 2.5% | ×3.6 |
| class | 67.0 | 79 (59%) | 2.3% | ×3.3 |
| file | 118.7 | 104 (77%) | 1.7% | ×2.4 |
| inherit | 12.8 | 20 (15%) | 3.0% | ×4.4 |
| cochange | 134.6 | 83 (61%) | 1.2% | ×1.7 |
| observed | 35.5 | 40 (30%) | 2.2% | ×3.1 |
| npmi | 114.7 | 72 (53%) | 1.2% | ×1.8 |
| npmi top5 | 35.3 | 45 (33%) | 2.5% | ×3.6 |

Fusion weights learned by bm25+fusion-cv (5 folds; each fold learns on the others' tasks):

| fold | static | class | file | inherit | observed | npmi | cochange | alpha |
|---|---|---|---|---|---|---|---|---|
| 0 | 1 | 1 | 0.5 | 2 | 1 | 1 | 0.5 | 0.5 |
| 1 | 1 | 1 | 0.25 | 2 | 0.5 | 1 | 1 | 0.5 |
| 2 | 2 | 2 | 0.5 | 2 | 0.25 | 0.5 | 1 | 0.5 |
| 3 | 1 | 1 | 0.25 | 2 | 1 | 2 | 1 | 0.5 |
| 4 | 0.5 | 0.25 | 1 | 1 | 0 | 2 | 2 | 0.5 |
| mean | 1.10 | 1.05 | 0.50 | 1.80 | 0.55 | 1.30 | 1.10 | 0.50 |

### Query: title+test (37 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.11 | 0.43 | 0.41 [0.28, 0.54] | 0.34 | 0.56 [0.44, 0.68] | 0.35 |
| bm25+fusion-all | 0.00 | 0.11 | 0.45 | 0.45 [0.32, 0.58] | 0.34 | 0.61 [0.49, 0.73] | 0.32 |
| sbfl | 0.03 | 0.11 | 0.43 | 0.47 [0.35, 0.59] | 0.39 | 0.66 [0.55, 0.76] | 0.35 |
| bm25+sbfl | 0.03 | 0.19 | 0.52 | 0.60 [0.48, 0.71] | 0.45 | 0.71 [0.60, 0.81] | 0.41 |
| fusion+sbfl | 0.03 | 0.19 | 0.56 | 0.60 [0.48, 0.72] | 0.47 | 0.73 [0.63, 0.83] | 0.41 |
| sbfl+graphs | 0.05 | 0.19 | 0.54 | 0.56 [0.44, 0.69] | 0.42 | 0.77 [0.67, 0.86] | 0.41 |
| bm25+sbfl+graphs | 0.00 | 0.24 | 0.61 | 0.59 [0.47, 0.70] | 0.54 | 0.75 [0.65, 0.85] | 0.38 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr -0.065 [-0.230, +0.105] 14/6/17; recall@8ktok -0.105 [-0.230, +0.025] 7/14/16
- bm25+fusion-all: mrr -0.024 [-0.181, +0.132] 14/7/16; recall@8ktok -0.052 [-0.176, +0.078] 7/17/13
- bm25+sbfl: mrr +0.127 [+0.036, +0.222] 17/16/4; recall@8ktok +0.049 [-0.043, +0.148] 8/22/7
- fusion+sbfl: mrr +0.125 [+0.035, +0.220] 17/14/6; recall@8ktok +0.074 [-0.007, +0.167] 9/23/5
- sbfl+graphs: mrr +0.088 [+0.021, +0.154] 17/15/5; recall@8ktok +0.106 [+0.040, +0.179] 10/26/1
- bm25+sbfl+graphs: mrr +0.114 [+0.018, +0.211] 19/13/5; recall@8ktok +0.092 [+0.008, +0.183] 11/21/5

### Query: masked+test (37 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.05 | 0.08 | 0.43 | 0.47 [0.34, 0.60] | 0.29 | 0.54 [0.41, 0.66] | 0.22 |
| bm25+fusion-all | 0.03 | 0.11 | 0.49 | 0.53 [0.41, 0.65] | 0.33 | 0.62 [0.50, 0.73] | 0.32 |
| sbfl | 0.03 | 0.11 | 0.43 | 0.47 [0.35, 0.59] | 0.39 | 0.66 [0.55, 0.76] | 0.35 |
| bm25+sbfl | 0.08 | 0.24 | 0.55 | 0.61 [0.49, 0.73] | 0.44 | 0.69 [0.59, 0.79] | 0.41 |
| fusion+sbfl | 0.08 | 0.22 | 0.58 | 0.62 [0.50, 0.74] | 0.44 | 0.69 [0.59, 0.79] | 0.43 |
| sbfl+graphs | 0.05 | 0.19 | 0.54 | 0.56 [0.44, 0.69] | 0.42 | 0.77 [0.67, 0.86] | 0.41 |
| bm25+sbfl+graphs | 0.05 | 0.22 | 0.58 | 0.67 [0.54, 0.78] | 0.47 | 0.73 [0.62, 0.82] | 0.43 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.001 [-0.191, +0.176] 15/4/18; recall@8ktok -0.117 [-0.250, +0.003] 6/16/15
- bm25+fusion-all: mrr +0.059 [-0.100, +0.210] 17/6/14; recall@8ktok -0.043 [-0.171, +0.074] 9/16/12
- bm25+sbfl: mrr +0.142 [+0.051, +0.242] 18/13/6; recall@8ktok +0.033 [-0.061, +0.111] 8/25/4
- fusion+sbfl: mrr +0.150 [+0.069, +0.244] 17/18/2; recall@8ktok +0.034 [-0.058, +0.113] 9/24/4
- sbfl+graphs: mrr +0.088 [+0.021, +0.154] 17/15/5; recall@8ktok +0.106 [+0.040, +0.179] 10/26/1
- bm25+sbfl+graphs: mrr +0.198 [+0.092, +0.306] 20/14/3; recall@8ktok +0.066 [+0.001, +0.132] 10/24/3

### Query: title+stack (24 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.08 | 0.32 | 0.39 [0.25, 0.56] | 0.23 | 0.50 [0.35, 0.63] | 0.25 |
| bm25+fusion-all | 0.00 | 0.08 | 0.38 | 0.47 [0.31, 0.64] | 0.28 | 0.54 [0.39, 0.68] | 0.25 |
| sbfl | 0.00 | 0.04 | 0.33 | 0.51 [0.36, 0.66] | 0.31 | 0.59 [0.45, 0.72] | 0.25 |
| bm25+sbfl | 0.00 | 0.12 | 0.38 | 0.64 [0.49, 0.79] | 0.36 | 0.60 [0.47, 0.72] | 0.29 |
| stack | 0.12 | 0.12 | 0.28 | 0.59 [0.41, 0.77] | 0.28 | 0.41 [0.27, 0.56] | 0.25 |
| bm25+stack | 0.12 | 0.12 | 0.45 | 0.69 [0.55, 0.83] | 0.38 | 0.60 [0.47, 0.74] | 0.25 |
| bm25+stack+graphs | 0.08 | 0.17 | 0.54 | 0.65 [0.51, 0.80] | 0.41 | 0.65 [0.51, 0.78] | 0.29 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.077 [-0.020, +0.191] 8/9/7; recall@8ktok +0.047 [+0.004, +0.104] 5/18/1
- sbfl: mrr +0.115 [-0.090, +0.336] 12/2/10; recall@8ktok +0.096 [-0.038, +0.245] 11/8/5
- bm25+sbfl: mrr +0.252 [+0.085, +0.425] 13/6/5; recall@8ktok +0.105 [+0.035, +0.201] 8/16/0
- stack: mrr +0.200 [-0.085, +0.481] 13/0/11; recall@8ktok -0.088 [-0.241, +0.077] 6/9/9
- bm25+stack: mrr +0.303 [+0.081, +0.523] 13/3/8; recall@8ktok +0.107 [+0.034, +0.208] 8/16/0
- bm25+stack+graphs: mrr +0.262 [+0.044, +0.487] 12/5/7; recall@8ktok +0.156 [+0.070, +0.257] 12/12/0

### Query: masked+stack (24 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.08 | 0.08 | 0.42 | 0.44 [0.31, 0.59] | 0.28 | 0.57 [0.41, 0.71] | 0.17 |
| bm25+fusion-all | 0.04 | 0.12 | 0.47 | 0.53 [0.40, 0.66] | 0.33 | 0.63 [0.49, 0.75] | 0.21 |
| sbfl | 0.00 | 0.04 | 0.33 | 0.51 [0.36, 0.66] | 0.31 | 0.59 [0.45, 0.72] | 0.25 |
| bm25+sbfl | 0.04 | 0.21 | 0.51 | 0.67 [0.52, 0.81] | 0.40 | 0.68 [0.59, 0.78] | 0.29 |
| stack | 0.12 | 0.12 | 0.28 | 0.59 [0.41, 0.77] | 0.28 | 0.41 [0.27, 0.56] | 0.25 |
| bm25+stack | 0.12 | 0.17 | 0.45 | 0.69 [0.54, 0.84] | 0.39 | 0.62 [0.48, 0.75] | 0.25 |
| bm25+stack+graphs | 0.08 | 0.17 | 0.56 | 0.63 [0.49, 0.78] | 0.41 | 0.68 [0.56, 0.80] | 0.25 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.085 [-0.061, +0.227] 10/9/5; recall@8ktok +0.062 [+0.018, +0.118] 7/17/0
- sbfl: mrr +0.062 [-0.157, +0.289] 13/2/9; recall@8ktok +0.026 [-0.126, +0.174] 9/9/6
- bm25+sbfl: mrr +0.225 [+0.035, +0.426] 15/4/5; recall@8ktok +0.118 [+0.037, +0.201] 11/12/1
- stack: mrr +0.147 [-0.072, +0.360] 10/5/9; recall@8ktok -0.158 [-0.299, -0.028] 4/11/9
- bm25+stack: mrr +0.245 [+0.070, +0.425] 11/5/8; recall@8ktok +0.055 [+0.017, +0.108] 6/18/0
- bm25+stack+graphs: mrr +0.189 [+0.015, +0.368] 13/7/4; recall@8ktok +0.117 [+0.038, +0.196] 13/10/1

