**60 tasks** · gold units per task: mean 1.9 · raw message names a gold unit: 17% · traced: 100% · gold units executed by the tests: 85% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 40 of 60 tasks; those failing tests run 85% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 3 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: title (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.15 | 0.33 | 0.44 | 0.35 [0.25, 0.46] | 0.41 | 0.58 [0.47, 0.69] | 0.35 | 0.60 |
| bm25+fusion-all | 0.08 | 0.33 | 0.46 | 0.32 [0.23, 0.42] | 0.38 | 0.60 [0.48, 0.71] | 0.33 | 0.62 |
| dense | 0.22 | 0.28 | 0.48 | 0.40 [0.30, 0.51] | 0.46 | 0.57 [0.46, 0.68] | 0.38 | 0.60 |
| dense+fusion-all | 0.15 | 0.30 | 0.49 | 0.40 [0.29, 0.50] | 0.42 | 0.60 [0.49, 0.71] | 0.33 | 0.63 |
| dense+fusion-structure | 0.15 | 0.30 | 0.48 | 0.39 [0.29, 0.50] | 0.38 | 0.59 [0.48, 0.71] | 0.33 | 0.63 |
| dense+fusion-history | 0.15 | 0.32 | 0.49 | 0.40 [0.29, 0.50] | 0.41 | 0.60 [0.49, 0.72] | 0.35 | 0.63 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr -0.030 [-0.082, +0.017] 20/16/24; recall@8ktok +0.018 [-0.006, +0.046] 4/55/1
- dense: mrr +0.048 [-0.034, +0.130] 27/11/22; recall@8ktok -0.008 [-0.108, +0.091] 11/41/8
- dense+fusion-all: mrr +0.043 [-0.033, +0.122] 26/13/21; recall@8ktok +0.023 [-0.068, +0.119] 11/44/5
- dense+fusion-structure: mrr +0.039 [-0.037, +0.120] 27/12/21; recall@8ktok +0.015 [-0.087, +0.122] 14/38/8
- dense+fusion-history: mrr +0.044 [-0.031, +0.124] 26/13/21; recall@8ktok +0.023 [-0.075, +0.129] 14/39/7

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

### Query: masked (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.10 | 0.30 | 0.51 | 0.37 [0.27, 0.47] | 0.30 | 0.58 [0.46, 0.69] | 0.22 | 0.57 |
| bm25+fusion-all | 0.10 | 0.28 | 0.48 | 0.38 [0.28, 0.48] | 0.35 | 0.53 [0.42, 0.65] | 0.28 | 0.60 |
| dense | 0.18 | 0.23 | 0.41 | 0.39 [0.28, 0.51] | 0.35 | 0.50 [0.39, 0.61] | 0.33 | 0.62 |
| dense+fusion-all | 0.13 | 0.23 | 0.41 | 0.35 [0.26, 0.46] | 0.30 | 0.51 [0.39, 0.62] | 0.27 | 0.58 |
| dense+fusion-structure | 0.15 | 0.22 | 0.42 | 0.34 [0.24, 0.45] | 0.31 | 0.48 [0.37, 0.59] | 0.27 | 0.60 |
| dense+fusion-history | 0.13 | 0.23 | 0.41 | 0.33 [0.24, 0.44] | 0.30 | 0.49 [0.38, 0.60] | 0.25 | 0.58 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.014 [-0.057, +0.094] 19/15/26; recall@8ktok -0.046 [-0.107, +0.004] 2/54/4
- dense: mrr +0.029 [-0.074, +0.132] 21/9/30; recall@8ktok -0.082 [-0.183, +0.020] 7/42/11
- dense+fusion-all: mrr -0.015 [-0.114, +0.088] 18/9/33; recall@8ktok -0.073 [-0.156, +0.008] 5/46/9
- dense+fusion-structure: mrr -0.025 [-0.124, +0.082] 19/7/34; recall@8ktok -0.101 [-0.196, -0.012] 6/43/11
- dense+fusion-history: mrr -0.035 [-0.130, +0.068] 17/11/32; recall@8ktok -0.087 [-0.187, +0.004] 8/41/11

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

### Query: message (60 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.18 | 0.33 | 0.54 | 0.46 [0.35, 0.57] | 0.41 | 0.65 [0.54, 0.75] | 0.37 | 0.68 |
| bm25+fusion-all | 0.15 | 0.38 | 0.52 | 0.46 [0.35, 0.57] | 0.42 | 0.65 [0.53, 0.75] | 0.42 | 0.70 |
| dense | 0.18 | 0.33 | 0.54 | 0.42 [0.33, 0.52] | 0.41 | 0.61 [0.50, 0.71] | 0.38 | 0.67 |
| dense+fusion-all | 0.17 | 0.32 | 0.56 | 0.39 [0.30, 0.50] | 0.38 | 0.61 [0.50, 0.72] | 0.37 | 0.67 |
| dense+fusion-structure | 0.17 | 0.32 | 0.56 | 0.38 [0.29, 0.48] | 0.37 | 0.61 [0.50, 0.72] | 0.35 | 0.67 |
| dense+fusion-history | 0.17 | 0.33 | 0.57 | 0.39 [0.29, 0.49] | 0.39 | 0.61 [0.50, 0.72] | 0.35 | 0.67 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.006 [-0.066, +0.081] 19/19/22; recall@8ktok +0.001 [-0.043, +0.039] 4/54/2
- dense: mrr -0.032 [-0.122, +0.058] 23/12/25; recall@8ktok -0.039 [-0.136, +0.055] 9/41/10
- dense+fusion-all: mrr -0.062 [-0.146, +0.021] 21/13/26; recall@8ktok -0.036 [-0.136, +0.058] 8/44/8
- dense+fusion-structure: mrr -0.072 [-0.161, +0.014] 22/13/25; recall@8ktok -0.036 [-0.142, +0.061] 10/41/9
- dense+fusion-history: mrr -0.069 [-0.161, +0.018] 22/13/25; recall@8ktok -0.034 [-0.135, +0.061] 10/40/10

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

### Query: title+test (40 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.17 | 0.33 | 0.43 | 0.35 [0.22, 0.48] | 0.43 | 0.55 [0.41, 0.69] | 0.30 | 0.60 |
| bm25+fusion-all | 0.12 | 0.35 | 0.46 | 0.33 [0.21, 0.46] | 0.38 | 0.57 [0.43, 0.72] | 0.30 | 0.62 |
| sbfl | 0.05 | 0.28 | 0.39 | 0.21 [0.12, 0.32] | 0.21 | 0.46 [0.32, 0.61] | 0.12 | 0.50 |
| bm25+sbfl | 0.17 | 0.42 | 0.67 | 0.45 [0.34, 0.57] | 0.50 | 0.68 [0.53, 0.81] | 0.38 | 0.68 |
| fusion+sbfl | 0.20 | 0.40 | 0.63 | 0.46 [0.33, 0.59] | 0.47 | 0.67 [0.52, 0.80] | 0.40 | 0.70 |
| sbfl+graphs | 0.07 | 0.25 | 0.44 | 0.22 [0.13, 0.33] | 0.23 | 0.46 [0.31, 0.60] | 0.25 | 0.57 |
| bm25+sbfl+graphs | 0.25 | 0.47 | 0.65 | 0.50 [0.37, 0.62] | 0.50 | 0.70 [0.56, 0.82] | 0.47 | 0.70 |
| dense | 0.17 | 0.25 | 0.42 | 0.32 [0.21, 0.45] | 0.43 | 0.55 [0.41, 0.68] | 0.33 | 0.57 |
| dense+fusion-all | 0.10 | 0.28 | 0.41 | 0.29 [0.18, 0.41] | 0.40 | 0.56 [0.43, 0.70] | 0.28 | 0.60 |
| dense+sbfl | 0.23 | 0.42 | 0.59 | 0.49 [0.36, 0.62] | 0.45 | 0.61 [0.46, 0.74] | 0.45 | 0.68 |
| dense+sbfl+graphs | 0.25 | 0.45 | 0.61 | 0.48 [0.36, 0.61] | 0.44 | 0.68 [0.55, 0.81] | 0.47 | 0.72 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.136 [-0.007, +0.295] 19/3/18; recall@8ktok +0.089 [-0.071, +0.260] 11/22/7
- bm25+fusion-all: mrr +0.116 [-0.025, +0.259] 20/2/18; recall@8ktok +0.110 [-0.049, +0.276] 13/21/6
- bm25+sbfl: mrr +0.243 [+0.133, +0.358] 29/8/3; recall@8ktok +0.214 [+0.085, +0.354] 13/26/1
- fusion+sbfl: mrr +0.246 [+0.127, +0.368] 28/7/5; recall@8ktok +0.207 [+0.078, +0.348] 13/25/2
- sbfl+graphs: mrr +0.012 [-0.053, +0.076] 18/6/16; recall@8ktok -0.006 [-0.086, +0.075] 3/35/2
- bm25+sbfl+graphs: mrr +0.284 [+0.165, +0.403] 31/5/4; recall@8ktok +0.232 [+0.097, +0.378] 14/24/2
- dense: mrr +0.112 [-0.021, +0.251] 18/2/20; recall@8ktok +0.084 [-0.096, +0.262] 13/20/7
- dense+fusion-all: mrr +0.083 [-0.047, +0.216] 19/2/19; recall@8ktok +0.098 [-0.083, +0.279] 14/19/7
- dense+sbfl: mrr +0.279 [+0.169, +0.389] 26/6/8; recall@8ktok +0.145 [+0.012, +0.281] 12/26/2
- dense+sbfl+graphs: mrr +0.272 [+0.150, +0.398] 29/7/4; recall@8ktok +0.219 [+0.090, +0.359] 16/23/1

### Query: masked+test (40 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.10 | 0.23 | 0.45 | 0.31 [0.19, 0.43] | 0.30 | 0.51 [0.36, 0.65] | 0.20 | 0.53 |
| bm25+fusion-all | 0.07 | 0.25 | 0.40 | 0.29 [0.18, 0.41] | 0.32 | 0.44 [0.30, 0.59] | 0.17 | 0.55 |
| sbfl | 0.05 | 0.28 | 0.39 | 0.21 [0.12, 0.32] | 0.21 | 0.46 [0.32, 0.61] | 0.12 | 0.50 |
| bm25+sbfl | 0.23 | 0.38 | 0.67 | 0.48 [0.35, 0.61] | 0.42 | 0.63 [0.48, 0.77] | 0.35 | 0.65 |
| fusion+sbfl | 0.20 | 0.38 | 0.65 | 0.46 [0.34, 0.59] | 0.41 | 0.65 [0.51, 0.79] | 0.38 | 0.62 |
| sbfl+graphs | 0.07 | 0.25 | 0.44 | 0.22 [0.13, 0.33] | 0.23 | 0.46 [0.31, 0.60] | 0.25 | 0.57 |
| bm25+sbfl+graphs | 0.23 | 0.35 | 0.62 | 0.48 [0.35, 0.62] | 0.42 | 0.67 [0.52, 0.80] | 0.40 | 0.65 |
| dense | 0.12 | 0.20 | 0.33 | 0.27 [0.15, 0.40] | 0.30 | 0.42 [0.28, 0.56] | 0.28 | 0.60 |
| dense+fusion-all | 0.07 | 0.15 | 0.31 | 0.21 [0.12, 0.32] | 0.28 | 0.44 [0.30, 0.59] | 0.20 | 0.53 |
| dense+sbfl | 0.25 | 0.40 | 0.56 | 0.48 [0.35, 0.61] | 0.43 | 0.59 [0.45, 0.73] | 0.50 | 0.62 |
| dense+sbfl+graphs | 0.17 | 0.40 | 0.57 | 0.42 [0.30, 0.54] | 0.43 | 0.63 [0.50, 0.77] | 0.45 | 0.62 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.096 [-0.051, +0.244] 20/2/18; recall@8ktok +0.042 [-0.162, +0.238] 12/18/10
- bm25+fusion-all: mrr +0.078 [-0.056, +0.211] 20/2/18; recall@8ktok -0.025 [-0.229, +0.184] 12/16/12
- bm25+sbfl: mrr +0.268 [+0.140, +0.397] 28/5/7; recall@8ktok +0.168 [+0.038, +0.300] 12/25/3
- fusion+sbfl: mrr +0.251 [+0.135, +0.370] 29/5/6; recall@8ktok +0.191 [+0.055, +0.341] 13/23/4
- sbfl+graphs: mrr +0.012 [-0.053, +0.076] 18/6/16; recall@8ktok -0.006 [-0.086, +0.075] 3/35/2
- bm25+sbfl+graphs: mrr +0.269 [+0.130, +0.404] 28/5/7; recall@8ktok +0.203 [+0.061, +0.357] 13/23/4
- dense: mrr +0.057 [-0.093, +0.211] 17/1/22; recall@8ktok -0.045 [-0.249, +0.163] 11/18/11
- dense+fusion-all: mrr -0.001 [-0.141, +0.137] 18/0/22; recall@8ktok -0.020 [-0.223, +0.179] 11/19/10
- dense+sbfl: mrr +0.267 [+0.142, +0.388] 28/4/8; recall@8ktok +0.127 [-0.004, +0.275] 11/26/3
- dense+sbfl+graphs: mrr +0.206 [+0.090, +0.319] 28/4/8; recall@8ktok +0.169 [+0.024, +0.325] 13/24/3

### Query: title+stack (3 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.00 | 0.00 | 0.04 [0.01, 0.07] | 0.00 | 0.17 [0.00, 0.50] | 0.00 | 0.00 |
| bm25+fusion-all | 0.00 | 0.00 | 0.00 | 0.03 [0.02, 0.03] | 0.00 | 0.17 [0.00, 0.50] | 0.00 | 0.00 |
| sbfl | 0.00 | 0.33 | 0.33 | 0.13 [0.05, 0.25] | 0.03 | 0.22 [0.00, 0.50] | 0.00 | 0.33 |
| bm25+sbfl | 0.00 | 0.00 | 0.36 | 0.27 [0.07, 0.50] | 0.03 | 0.22 [0.00, 0.50] | 0.33 | 0.33 |
| stack | 0.00 | 0.00 | 0.05 | 0.17 [0.00, 0.50] | 0.03 | 0.05 [0.00, 0.15] | 0.00 | 0.00 |
| bm25+stack | 0.00 | 0.00 | 0.03 | 0.06 [0.01, 0.14] | 0.00 | 0.19 [0.00, 0.50] | 0.00 | 0.00 |
| bm25+stack+graphs | 0.00 | 0.00 | 0.00 | 0.04 [0.02, 0.07] | 0.00 | 0.03 [0.00, 0.08] | 0.00 | 0.00 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr -0.011 [-0.037, +0.011] 1/0/2; recall@8ktok +0.000 [+0.000, +0.000] 0/3/0
- sbfl: mrr +0.089 [+0.019, +0.212] 3/0/0; recall@8ktok +0.051 [+0.000, +0.154] 1/2/0
- bm25+sbfl: mrr +0.234 [+0.063, +0.429] 3/0/0; recall@8ktok +0.051 [+0.000, +0.154] 1/2/0
- stack: mrr +0.128 [-0.035, +0.429] 1/0/2; recall@8ktok -0.115 [-0.500, +0.154] 1/1/1
- bm25+stack: mrr +0.022 [-0.005, +0.071] 1/0/2; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0
- bm25+stack+graphs: mrr -0.001 [-0.011, +0.009] 1/1/1; recall@8ktok -0.141 [-0.500, +0.077] 1/1/1

### Query: masked+stack (3 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.00 | 0.00 | 0.33 | 0.08 [0.01, 0.17] | 0.00 | 0.33 [0.00, 1.00] | 0.00 | 0.33 |
| bm25+fusion-all | 0.00 | 0.33 | 0.33 | 0.18 [0.01, 0.50] | 0.17 | 0.33 [0.00, 1.00] | 0.33 | 0.33 |
| sbfl | 0.00 | 0.33 | 0.33 | 0.13 [0.05, 0.25] | 0.03 | 0.22 [0.00, 0.50] | 0.00 | 0.33 |
| bm25+sbfl | 0.00 | 0.00 | 0.53 | 0.58 [0.25, 1.00] | 0.19 | 0.22 [0.00, 0.50] | 0.33 | 0.33 |
| stack | 0.00 | 0.00 | 0.05 | 0.17 [0.00, 0.50] | 0.03 | 0.05 [0.00, 0.15] | 0.00 | 0.00 |
| bm25+stack | 0.00 | 0.00 | 0.36 | 0.09 [0.01, 0.14] | 0.00 | 0.36 [0.00, 1.00] | 0.00 | 0.00 |
| bm25+stack+graphs | 0.00 | 0.00 | 0.33 | 0.10 [0.01, 0.20] | 0.00 | 0.36 [0.00, 1.00] | 0.00 | 0.33 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr +0.101 [-0.029, +0.333] 1/0/2; recall@8ktok +0.000 [+0.000, +0.000] 0/3/0
- sbfl: mrr +0.049 [-0.121, +0.236] 2/0/1; recall@8ktok -0.115 [-1.000, +0.500] 2/0/1
- bm25+sbfl: mrr +0.503 [+0.236, +0.833] 3/0/0; recall@8ktok -0.115 [-0.500, +0.154] 1/1/1
- stack: mrr +0.088 [-0.166, +0.441] 1/0/2; recall@8ktok -0.282 [-1.000, +0.154] 1/1/1
- bm25+stack: mrr +0.009 [-0.024, +0.052] 1/0/2; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0
- bm25+stack+graphs: mrr +0.017 [-0.007, +0.033] 2/0/1; recall@8ktok +0.026 [+0.000, +0.077] 1/2/0

