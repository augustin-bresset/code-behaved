**53 tasks** · gold units per task: mean 4.7 · raw message names a gold unit: 62% · traced: 98% · gold units executed by the tests: 66% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 37 of 53 tasks; those failing tests run 61% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 24 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: title (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.04 | 0.13 | 0.51 | 0.49 [0.38, 0.60] | 0.47 | 0.67 [0.57, 0.77] | 0.42 | 0.62 |
| bm25+fusion-all | 0.04 | 0.15 | 0.53 | 0.52 [0.41, 0.63] | 0.47 | 0.70 [0.61, 0.81] | 0.40 | 0.63 |
| dense | 0.04 | 0.10 | 0.42 | 0.47 [0.37, 0.58] | 0.44 | 0.67 [0.57, 0.77] | 0.31 | 0.56 |
| dense+fusion-all | 0.04 | 0.13 | 0.52 | 0.47 [0.37, 0.58] | 0.51 | 0.73 [0.62, 0.82] | 0.37 | 0.62 |
| dense+fusion-structure | 0.04 | 0.13 | 0.51 | 0.48 [0.37, 0.59] | 0.50 | 0.71 [0.61, 0.80] | 0.37 | 0.60 |
| dense+fusion-history | 0.04 | 0.12 | 0.50 | 0.49 [0.38, 0.59] | 0.50 | 0.72 [0.61, 0.81] | 0.37 | 0.62 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.031 [-0.015, +0.086] 12/27/13; recall@8ktok +0.037 [+0.008, +0.071] 7/43/2
- dense: mrr -0.016 [-0.135, +0.097] 19/11/23; recall@8ktok +0.001 [-0.081, +0.081] 10/34/9
- dense+fusion-all: mrr -0.017 [-0.116, +0.081] 19/16/17; recall@8ktok +0.059 [-0.014, +0.132] 13/33/6
- dense+fusion-structure: mrr -0.028 [-0.143, +0.084] 19/13/21; recall@8ktok +0.042 [-0.037, +0.122] 13/35/5
- dense+fusion-history: mrr -0.020 [-0.135, +0.093] 19/14/20; recall@8ktok +0.047 [-0.032, +0.128] 14/35/4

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

### Query: masked (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.06 | 0.10 | 0.48 | 0.51 [0.41, 0.63] | 0.40 | 0.66 [0.56, 0.76] | 0.27 | 0.63 |
| bm25+fusion-all | 0.04 | 0.13 | 0.54 | 0.56 [0.46, 0.67] | 0.44 | 0.71 [0.62, 0.80] | 0.35 | 0.65 |
| dense | 0.02 | 0.08 | 0.40 | 0.42 [0.32, 0.53] | 0.36 | 0.65 [0.55, 0.74] | 0.27 | 0.52 |
| dense+fusion-all | 0.00 | 0.12 | 0.50 | 0.48 [0.37, 0.57] | 0.45 | 0.71 [0.62, 0.80] | 0.29 | 0.54 |
| dense+fusion-structure | 0.00 | 0.15 | 0.48 | 0.44 [0.35, 0.53] | 0.45 | 0.71 [0.62, 0.80] | 0.25 | 0.52 |
| dense+fusion-history | 0.00 | 0.13 | 0.49 | 0.45 [0.36, 0.55] | 0.46 | 0.72 [0.62, 0.81] | 0.23 | 0.52 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.045 [-0.030, +0.118] 18/25/9; recall@8ktok +0.052 [+0.019, +0.088] 10/41/1
- dense: mrr -0.087 [-0.207, +0.030] 21/11/21; recall@8ktok -0.012 [-0.095, +0.067] 12/29/12
- dense+fusion-all: mrr -0.037 [-0.163, +0.084] 24/11/17; recall@8ktok +0.055 [-0.026, +0.130] 12/32/8
- dense+fusion-structure: mrr -0.089 [-0.215, +0.032] 21/13/19; recall@8ktok +0.050 [-0.026, +0.124] 13/33/7
- dense+fusion-history: mrr -0.074 [-0.198, +0.040] 21/14/18; recall@8ktok +0.056 [-0.020, +0.128] 13/34/6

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

### Query: message (52 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.08 | 0.17 | 0.57 | 0.57 [0.46, 0.67] | 0.49 | 0.71 [0.61, 0.81] | 0.38 | 0.69 |
| bm25+fusion-all | 0.08 | 0.19 | 0.61 | 0.59 [0.48, 0.69] | 0.50 | 0.78 [0.69, 0.87] | 0.44 | 0.71 |
| dense | 0.06 | 0.15 | 0.50 | 0.52 [0.41, 0.62] | 0.48 | 0.71 [0.61, 0.80] | 0.37 | 0.63 |
| dense+fusion-all | 0.04 | 0.23 | 0.60 | 0.54 [0.44, 0.63] | 0.49 | 0.78 [0.70, 0.85] | 0.40 | 0.63 |
| dense+fusion-structure | 0.04 | 0.21 | 0.60 | 0.54 [0.44, 0.63] | 0.54 | 0.80 [0.72, 0.87] | 0.42 | 0.65 |
| dense+fusion-history | 0.04 | 0.21 | 0.60 | 0.56 [0.46, 0.66] | 0.53 | 0.82 [0.74, 0.89] | 0.42 | 0.63 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.021 [-0.049, +0.090] 14/27/11; recall@8ktok +0.066 [+0.005, +0.136] 11/36/5
- dense: mrr -0.050 [-0.134, +0.034] 15/18/20; recall@8ktok -0.004 [-0.101, +0.096] 12/28/13
- dense+fusion-all: mrr -0.027 [-0.114, +0.055] 16/19/17; recall@8ktok +0.067 [-0.033, +0.169] 15/26/11
- dense+fusion-structure: mrr -0.048 [-0.142, +0.046] 15/20/18; recall@8ktok +0.082 [-0.015, +0.182] 16/30/7
- dense+fusion-history: mrr -0.026 [-0.122, +0.071] 17/21/15; recall@8ktok +0.099 [+0.004, +0.196] 19/27/7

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

### Query: title+test (37 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.11 | 0.43 | 0.41 [0.28, 0.54] | 0.34 | 0.56 [0.44, 0.68] | 0.35 | 0.54 |
| bm25+fusion-all | 0.00 | 0.11 | 0.45 | 0.45 [0.32, 0.58] | 0.34 | 0.61 [0.49, 0.73] | 0.32 | 0.57 |
| sbfl | 0.03 | 0.11 | 0.43 | 0.47 [0.35, 0.59] | 0.39 | 0.66 [0.55, 0.76] | 0.35 | 0.70 |
| bm25+sbfl | 0.03 | 0.19 | 0.52 | 0.60 [0.48, 0.71] | 0.45 | 0.71 [0.60, 0.81] | 0.41 | 0.70 |
| fusion+sbfl | 0.03 | 0.19 | 0.56 | 0.60 [0.48, 0.72] | 0.47 | 0.73 [0.63, 0.83] | 0.41 | 0.68 |
| sbfl+graphs | 0.05 | 0.19 | 0.54 | 0.56 [0.44, 0.69] | 0.42 | 0.77 [0.67, 0.86] | 0.41 | 0.73 |
| bm25+sbfl+graphs | 0.00 | 0.24 | 0.61 | 0.59 [0.47, 0.70] | 0.54 | 0.75 [0.65, 0.85] | 0.38 | 0.73 |
| dense | 0.03 | 0.08 | 0.34 | 0.41 [0.28, 0.53] | 0.31 | 0.59 [0.48, 0.71] | 0.24 | 0.51 |
| dense+fusion-all | 0.03 | 0.11 | 0.46 | 0.40 [0.28, 0.52] | 0.40 | 0.66 [0.55, 0.78] | 0.32 | 0.59 |
| dense+sbfl | 0.03 | 0.22 | 0.50 | 0.58 [0.46, 0.71] | 0.43 | 0.71 [0.61, 0.82] | 0.38 | 0.68 |
| dense+sbfl+graphs | 0.11 | 0.27 | 0.59 | 0.66 [0.53, 0.78] | 0.52 | 0.77 [0.69, 0.86] | 0.46 | 0.73 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr -0.065 [-0.230, +0.105] 14/6/17; recall@8ktok -0.105 [-0.230, +0.025] 7/14/16
- bm25+fusion-all: mrr -0.024 [-0.181, +0.132] 14/7/16; recall@8ktok -0.052 [-0.176, +0.078] 7/17/13
- bm25+sbfl: mrr +0.127 [+0.036, +0.222] 17/16/4; recall@8ktok +0.049 [-0.043, +0.148] 8/22/7
- fusion+sbfl: mrr +0.125 [+0.035, +0.220] 17/14/6; recall@8ktok +0.074 [-0.007, +0.167] 9/23/5
- sbfl+graphs: mrr +0.088 [+0.021, +0.154] 17/15/5; recall@8ktok +0.106 [+0.040, +0.179] 10/26/1
- bm25+sbfl+graphs: mrr +0.114 [+0.018, +0.211] 19/13/5; recall@8ktok +0.092 [+0.008, +0.183] 11/21/5
- dense: mrr -0.065 [-0.226, +0.091] 14/5/18; recall@8ktok -0.068 [-0.205, +0.064] 7/16/14
- dense+fusion-all: mrr -0.075 [-0.232, +0.086] 14/3/20; recall@8ktok +0.002 [-0.121, +0.129] 8/18/11
- dense+sbfl: mrr +0.111 [+0.016, +0.212] 17/13/7; recall@8ktok +0.054 [-0.025, +0.145] 7/26/4
- dense+sbfl+graphs: mrr +0.187 [+0.062, +0.313] 22/9/6; recall@8ktok +0.112 [+0.031, +0.213] 12/21/4

### Query: masked+test (37 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.05 | 0.08 | 0.43 | 0.47 [0.34, 0.60] | 0.29 | 0.54 [0.41, 0.66] | 0.22 | 0.59 |
| bm25+fusion-all | 0.03 | 0.11 | 0.49 | 0.53 [0.41, 0.65] | 0.33 | 0.62 [0.50, 0.73] | 0.32 | 0.62 |
| sbfl | 0.03 | 0.11 | 0.43 | 0.47 [0.35, 0.59] | 0.39 | 0.66 [0.55, 0.76] | 0.35 | 0.70 |
| bm25+sbfl | 0.08 | 0.24 | 0.55 | 0.61 [0.49, 0.73] | 0.44 | 0.69 [0.59, 0.79] | 0.41 | 0.76 |
| fusion+sbfl | 0.08 | 0.22 | 0.58 | 0.62 [0.50, 0.74] | 0.44 | 0.69 [0.59, 0.79] | 0.43 | 0.78 |
| sbfl+graphs | 0.05 | 0.19 | 0.54 | 0.56 [0.44, 0.69] | 0.42 | 0.77 [0.67, 0.86] | 0.41 | 0.73 |
| bm25+sbfl+graphs | 0.05 | 0.22 | 0.58 | 0.67 [0.54, 0.78] | 0.47 | 0.73 [0.62, 0.82] | 0.43 | 0.76 |
| dense | 0.03 | 0.08 | 0.35 | 0.38 [0.27, 0.50] | 0.25 | 0.56 [0.44, 0.68] | 0.22 | 0.49 |
| dense+fusion-all | 0.00 | 0.14 | 0.47 | 0.43 [0.32, 0.54] | 0.33 | 0.65 [0.53, 0.75] | 0.24 | 0.54 |
| dense+sbfl | 0.03 | 0.22 | 0.51 | 0.57 [0.46, 0.70] | 0.43 | 0.72 [0.63, 0.81] | 0.38 | 0.73 |
| dense+sbfl+graphs | 0.11 | 0.24 | 0.58 | 0.63 [0.50, 0.75] | 0.45 | 0.79 [0.70, 0.87] | 0.43 | 0.73 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.001 [-0.191, +0.176] 15/4/18; recall@8ktok -0.117 [-0.250, +0.003] 6/16/15
- bm25+fusion-all: mrr +0.059 [-0.100, +0.210] 17/6/14; recall@8ktok -0.043 [-0.171, +0.074] 9/16/12
- bm25+sbfl: mrr +0.142 [+0.051, +0.242] 18/13/6; recall@8ktok +0.033 [-0.061, +0.111] 8/25/4
- fusion+sbfl: mrr +0.150 [+0.069, +0.244] 17/18/2; recall@8ktok +0.034 [-0.058, +0.113] 9/24/4
- sbfl+graphs: mrr +0.088 [+0.021, +0.154] 17/15/5; recall@8ktok +0.106 [+0.040, +0.179] 10/26/1
- bm25+sbfl+graphs: mrr +0.198 [+0.092, +0.306] 20/14/3; recall@8ktok +0.066 [+0.001, +0.132] 10/24/3
- dense: mrr -0.090 [-0.239, +0.054] 11/7/19; recall@8ktok -0.099 [-0.235, +0.037] 8/14/15
- dense+fusion-all: mrr -0.046 [-0.184, +0.100] 15/4/18; recall@8ktok -0.015 [-0.142, +0.104] 8/18/11
- dense+sbfl: mrr +0.103 [+0.018, +0.192] 16/16/5; recall@8ktok +0.060 [+0.001, +0.126] 9/24/4
- dense+sbfl+graphs: mrr +0.154 [+0.039, +0.272] 20/13/4; recall@8ktok +0.129 [+0.061, +0.208] 13/24/0

### Query: title+stack (24 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.08 | 0.32 | 0.39 [0.25, 0.56] | 0.23 | 0.50 [0.35, 0.63] | 0.25 | 0.33 |
| bm25+fusion-all | 0.00 | 0.08 | 0.38 | 0.47 [0.31, 0.64] | 0.28 | 0.54 [0.39, 0.68] | 0.25 | 0.42 |
| sbfl | 0.00 | 0.04 | 0.33 | 0.51 [0.36, 0.66] | 0.31 | 0.59 [0.45, 0.72] | 0.25 | 0.58 |
| bm25+sbfl | 0.00 | 0.12 | 0.38 | 0.64 [0.49, 0.79] | 0.36 | 0.60 [0.47, 0.72] | 0.29 | 0.54 |
| stack | 0.12 | 0.12 | 0.28 | 0.59 [0.41, 0.77] | 0.28 | 0.41 [0.27, 0.56] | 0.25 | 0.33 |
| bm25+stack | 0.12 | 0.12 | 0.45 | 0.69 [0.55, 0.83] | 0.38 | 0.60 [0.47, 0.74] | 0.25 | 0.46 |
| bm25+stack+graphs | 0.08 | 0.17 | 0.54 | 0.65 [0.51, 0.80] | 0.41 | 0.65 [0.51, 0.78] | 0.29 | 0.46 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.077 [-0.020, +0.191] 8/9/7; recall@8ktok +0.047 [+0.004, +0.104] 5/18/1
- sbfl: mrr +0.115 [-0.090, +0.336] 12/2/10; recall@8ktok +0.096 [-0.038, +0.245] 11/8/5
- bm25+sbfl: mrr +0.252 [+0.085, +0.425] 13/6/5; recall@8ktok +0.105 [+0.035, +0.201] 8/16/0
- stack: mrr +0.200 [-0.085, +0.481] 13/0/11; recall@8ktok -0.088 [-0.241, +0.077] 6/9/9
- bm25+stack: mrr +0.303 [+0.081, +0.523] 13/3/8; recall@8ktok +0.107 [+0.034, +0.208] 8/16/0
- bm25+stack+graphs: mrr +0.262 [+0.044, +0.487] 12/5/7; recall@8ktok +0.156 [+0.070, +0.257] 12/12/0

### Query: masked+stack (24 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.08 | 0.08 | 0.42 | 0.44 [0.31, 0.59] | 0.28 | 0.57 [0.41, 0.71] | 0.17 | 0.42 |
| bm25+fusion-all | 0.04 | 0.12 | 0.47 | 0.53 [0.40, 0.66] | 0.33 | 0.63 [0.49, 0.75] | 0.21 | 0.46 |
| sbfl | 0.00 | 0.04 | 0.33 | 0.51 [0.36, 0.66] | 0.31 | 0.59 [0.45, 0.72] | 0.25 | 0.58 |
| bm25+sbfl | 0.04 | 0.21 | 0.51 | 0.67 [0.52, 0.81] | 0.40 | 0.68 [0.59, 0.78] | 0.29 | 0.62 |
| stack | 0.12 | 0.12 | 0.28 | 0.59 [0.41, 0.77] | 0.28 | 0.41 [0.27, 0.56] | 0.25 | 0.33 |
| bm25+stack | 0.12 | 0.17 | 0.45 | 0.69 [0.54, 0.84] | 0.39 | 0.62 [0.48, 0.75] | 0.25 | 0.46 |
| bm25+stack+graphs | 0.08 | 0.17 | 0.56 | 0.63 [0.49, 0.78] | 0.41 | 0.68 [0.56, 0.80] | 0.25 | 0.54 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.085 [-0.061, +0.227] 10/9/5; recall@8ktok +0.062 [+0.018, +0.118] 7/17/0
- sbfl: mrr +0.062 [-0.157, +0.289] 13/2/9; recall@8ktok +0.026 [-0.126, +0.174] 9/9/6
- bm25+sbfl: mrr +0.225 [+0.035, +0.426] 15/4/5; recall@8ktok +0.118 [+0.037, +0.201] 11/12/1
- stack: mrr +0.147 [-0.072, +0.360] 10/5/9; recall@8ktok -0.158 [-0.299, -0.028] 4/11/9
- bm25+stack: mrr +0.245 [+0.070, +0.425] 11/5/8; recall@8ktok +0.055 [+0.017, +0.108] 6/18/0
- bm25+stack+graphs: mrr +0.189 [+0.015, +0.368] 13/7/4; recall@8ktok +0.117 [+0.038, +0.196] 13/10/1

