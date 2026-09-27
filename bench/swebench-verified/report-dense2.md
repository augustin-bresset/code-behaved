**481 tasks** · gold units per task: mean 1.9 · raw message names a gold unit: 37% · traced: 23% · gold units executed by the tests: 19% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 99 of 481 tasks; those failing tests run 83% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 0 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: issue (109 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.18 | 0.40 | 0.56 | 0.38 [0.30, 0.45] | 0.46 | 0.61 [0.52, 0.69] | 0.43 | 0.79 |
| bm25+fusion-structure | 0.16 | 0.42 | 0.60 | 0.36 [0.29, 0.43] | 0.44 | 0.64 [0.56, 0.73] | 0.45 | 0.83 |
| bm25+fusion-history | 0.16 | 0.43 | 0.60 | 0.36 [0.29, 0.43] | 0.44 | 0.64 [0.55, 0.72] | 0.45 | 0.83 |
| dense | 0.26 | 0.49 | 0.63 | 0.46 [0.38, 0.54] | 0.58 | 0.72 [0.64, 0.79] | 0.59 | 0.81 |
| dense+fusion-structure | 0.24 | 0.47 | 0.65 | 0.46 [0.38, 0.53] | 0.60 | 0.78 [0.71, 0.85] | 0.61 | 0.84 |
| dense+fusion-history | 0.23 | 0.47 | 0.65 | 0.45 [0.38, 0.53] | 0.60 | 0.78 [0.71, 0.85] | 0.61 | 0.83 |
| bm25+fusion-all | 0.17 | 0.44 | 0.61 | 0.37 [0.30, 0.44] | 0.46 | 0.67 [0.58, 0.75] | 0.45 | 0.83 |
| dense+fusion-all | 0.26 | 0.49 | 0.64 | 0.47 [0.39, 0.54] | 0.58 | 0.78 [0.71, 0.85] | 0.63 | 0.86 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-structure: mrr -0.013 [-0.031, +0.005] 141/143/197; recall@8ktok +0.032 [+0.009, +0.056] 47/416/18
- bm25+fusion-history: mrr -0.011 [-0.029, +0.007] 142/144/195; recall@8ktok +0.029 [+0.006, +0.053] 47/416/18
- dense: mrr +0.044 [+0.004, +0.083] 226/94/161; recall@8ktok +0.157 [+0.114, +0.201] 143/295/43
- dense+fusion-structure: mrr +0.034 [-0.006, +0.074] 223/89/169; recall@8ktok +0.178 [+0.136, +0.221] 149/296/36
- dense+fusion-history: mrr +0.034 [-0.007, +0.073] 223/88/170; recall@8ktok +0.183 [+0.141, +0.227] 152/295/34
- bm25+fusion-all: mrr -0.009 [-0.044, +0.025] 40/33/36; recall@8ktok +0.058 [+0.007, +0.110] 13/94/2
- dense+fusion-all: mrr +0.089 [-0.005, +0.185] 54/17/38; recall@8ktok +0.175 [+0.084, +0.266] 29/73/7

Reach: BM25 leaves 98 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.01%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 104.2 | 28 (29%) | 0.2% | ×27.2 |
| class | 163.4 | 33 (34%) | 0.2% | ×20.5 |
| file | 483.5 | 79 (81%) | 0.1% | ×16.6 |
| inherit | 26.8 | 5 (5%) | 0.2% | ×18.9 |
| cochange | 31.4 | 4 (4%) | 0.1% | ×12.9 |
| observed | 37.8 | 29 (30%) | 0.7% | ×77.7 |
| npmi | 140.7 | 47 (48%) | 0.3% | ×33.9 |
| npmi top5 | 21.2 | 19 (19%) | 0.8% | ×90.8 |

### Query: issue+test (99 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.19 | 0.40 | 0.53 | 0.36 [0.28, 0.44] | 0.46 | 0.58 [0.49, 0.67] | 0.43 | 0.77 |
| dense | 0.26 | 0.46 | 0.60 | 0.44 [0.36, 0.52] | 0.56 | 0.70 [0.61, 0.78] | 0.58 | 0.81 |
| bm25+fusion-all | 0.17 | 0.42 | 0.58 | 0.35 [0.28, 0.43] | 0.43 | 0.64 [0.55, 0.73] | 0.45 | 0.82 |
| sbfl | 0.18 | 0.32 | 0.43 | 0.30 [0.23, 0.37] | 0.44 | 0.59 [0.50, 0.68] | 0.33 | 0.69 |
| bm25+sbfl | 0.30 | 0.53 | 0.62 | 0.53 [0.45, 0.61] | 0.59 | 0.73 [0.64, 0.81] | 0.59 | 0.83 |
| fusion+sbfl | 0.30 | 0.53 | 0.64 | 0.52 [0.44, 0.60] | 0.61 | 0.78 [0.70, 0.85] | 0.59 | 0.85 |
| sbfl+graphs | 0.18 | 0.33 | 0.42 | 0.30 [0.23, 0.38] | 0.42 | 0.62 [0.52, 0.71] | 0.38 | 0.61 |
| bm25+sbfl+graphs | 0.30 | 0.51 | 0.61 | 0.51 [0.43, 0.59] | 0.58 | 0.78 [0.70, 0.85] | 0.59 | 0.83 |
| dense+fusion-all | 0.25 | 0.46 | 0.61 | 0.44 [0.36, 0.52] | 0.56 | 0.77 [0.68, 0.85] | 0.63 | 0.86 |
| dense+sbfl | 0.38 | 0.48 | 0.68 | 0.55 [0.47, 0.63] | 0.65 | 0.84 [0.77, 0.90] | 0.62 | 0.86 |
| dense+sbfl+graphs | 0.34 | 0.51 | 0.67 | 0.52 [0.44, 0.60] | 0.66 | 0.85 [0.78, 0.91] | 0.60 | 0.84 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.063 [-0.041, +0.171] 49/8/42; recall@8ktok -0.009 [-0.123, +0.105] 20/56/23
- dense: mrr +0.143 [+0.033, +0.247] 59/6/34; recall@8ktok +0.109 [-0.015, +0.232] 32/49/18
- bm25+fusion-all: mrr +0.053 [-0.054, +0.167] 52/6/41; recall@8ktok +0.050 [-0.066, +0.169] 24/54/21
- bm25+sbfl: mrr +0.229 [+0.150, +0.316] 66/16/17; recall@8ktok +0.140 [+0.061, +0.227] 21/73/5
- fusion+sbfl: mrr +0.221 [+0.141, +0.304] 66/19/14; recall@8ktok +0.190 [+0.110, +0.282] 27/68/4
- sbfl+graphs: mrr +0.006 [-0.034, +0.047] 33/24/42; recall@8ktok +0.028 [-0.025, +0.085] 8/87/4
- bm25+sbfl+graphs: mrr +0.211 [+0.132, +0.295] 68/13/18; recall@8ktok +0.188 [+0.106, +0.275] 27/69/3
- dense+fusion-all: mrr +0.139 [+0.030, +0.240] 57/8/34; recall@8ktok +0.179 [+0.062, +0.303] 37/48/14
- dense+sbfl: mrr +0.249 [+0.172, +0.330] 66/20/13; recall@8ktok +0.248 [+0.159, +0.346] 34/61/4
- dense+sbfl+graphs: mrr +0.220 [+0.139, +0.301] 69/17/13; recall@8ktok +0.263 [+0.175, +0.353] 34/62/3

