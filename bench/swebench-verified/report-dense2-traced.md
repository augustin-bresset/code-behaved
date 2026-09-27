**100 tasks** · gold units per task: mean 1.7 · raw message names a gold unit: 39% · traced: 100% · gold units executed by the tests: 84% · unreachable gold units: 0
**Failing-test regime**: the fix's tests fail on the base code for 91 of 100 tasks; those failing tests run 84% of the gold units. Its sections pair methods against sbfl, the classic spectrum-based fault localization. 0 of them crash inside project code: their traceback-only sections (+stack) pair methods against bm25.


### Query: issue (100 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.20 | 0.41 | 0.55 | 0.38 [0.31, 0.46] | 0.47 | 0.60 [0.51, 0.69] | 0.44 | 0.78 |
| bm25+fusion-all | 0.18 | 0.43 | 0.61 | 0.37 [0.30, 0.44] | 0.46 | 0.66 [0.56, 0.74] | 0.45 | 0.83 |
| dense | 0.27 | 0.51 | 0.65 | 0.47 [0.39, 0.56] | 0.59 | 0.72 [0.63, 0.80] | 0.60 | 0.83 |
| dense+fusion-all | 0.27 | 0.51 | 0.66 | 0.47 [0.39, 0.56] | 0.60 | 0.78 [0.70, 0.86] | 0.64 | 0.86 |
| dense+fusion-structure | 0.25 | 0.49 | 0.66 | 0.46 [0.38, 0.55] | 0.61 | 0.78 [0.70, 0.85] | 0.62 | 0.85 |
| dense+fusion-history | 0.24 | 0.49 | 0.66 | 0.46 [0.38, 0.54] | 0.61 | 0.78 [0.70, 0.85] | 0.61 | 0.84 |

Paired against bm25 (Δ mean [95% CI], wins/ties/losses):

- bm25+fusion-all: mrr -0.011 [-0.046, +0.024] 35/31/34; recall@8ktok +0.053 [-0.001, +0.106] 12/86/2
- dense: mrr +0.090 [-0.007, +0.186] 52/18/30; recall@8ktok +0.114 [+0.026, +0.209] 24/66/10
- dense+fusion-all: mrr +0.091 [-0.007, +0.193] 50/16/34; recall@8ktok +0.180 [+0.087, +0.274] 28/65/7
- dense+fusion-structure: mrr +0.084 [-0.017, +0.182] 48/17/35; recall@8ktok +0.178 [+0.083, +0.271] 28/65/7
- dense+fusion-history: mrr +0.079 [-0.018, +0.175] 48/17/35; recall@8ktok +0.178 [+0.083, +0.271] 28/65/7

Reach: BM25 leaves 94 gold units out of its top 10. One hop from its top 20 hits, each graph offers new candidates, some of them missed gold (a random draw hits 0.01%):

| graph | new candidates / task | missed gold reached | hit rate | lift over random |
|---|---|---|---|---|
| static | 107.9 | 26 (28%) | 0.2% | ×27.2 |
| class | 170.5 | 32 (34%) | 0.2% | ×21.2 |
| file | 506.9 | 75 (80%) | 0.1% | ×16.7 |
| inherit | 28.6 | 5 (5%) | 0.2% | ×19.7 |
| cochange | 22.3 | 1 (1%) | 0.0% | ×5.1 |
| observed | 39.2 | 28 (30%) | 0.7% | ×80.7 |
| npmi | 146.4 | 46 (49%) | 0.3% | ×35.5 |
| npmi top5 | 21.5 | 19 (20%) | 0.9% | ×99.6 |

### Query: issue+test (91 tasks with every method)

| method | acc@1 | acc@5 | recall@10 | mrr | recall@2ktok | recall@8ktok | file_acc@1 | file_acc@5 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0.21 | 0.41 | 0.53 | 0.36 [0.28, 0.44] | 0.46 | 0.57 [0.48, 0.68] | 0.44 | 0.76 |
| bm25+fusion-all | 0.19 | 0.42 | 0.58 | 0.35 [0.27, 0.43] | 0.43 | 0.63 [0.53, 0.72] | 0.45 | 0.81 |
| sbfl | 0.19 | 0.33 | 0.42 | 0.30 [0.22, 0.39] | 0.44 | 0.59 [0.49, 0.68] | 0.33 | 0.68 |
| bm25+sbfl | 0.32 | 0.54 | 0.63 | 0.54 [0.45, 0.62] | 0.59 | 0.73 [0.64, 0.81] | 0.60 | 0.82 |
| fusion+sbfl | 0.32 | 0.54 | 0.65 | 0.53 [0.45, 0.62] | 0.62 | 0.78 [0.70, 0.86] | 0.60 | 0.84 |
| sbfl+graphs | 0.19 | 0.33 | 0.41 | 0.30 [0.23, 0.39] | 0.42 | 0.62 [0.51, 0.71] | 0.37 | 0.59 |
| bm25+sbfl+graphs | 0.32 | 0.52 | 0.62 | 0.52 [0.43, 0.61] | 0.58 | 0.78 [0.69, 0.85] | 0.59 | 0.81 |
| dense | 0.27 | 0.48 | 0.62 | 0.44 [0.36, 0.53] | 0.57 | 0.70 [0.61, 0.78] | 0.58 | 0.82 |
| dense+fusion-all | 0.26 | 0.48 | 0.63 | 0.44 [0.35, 0.52] | 0.57 | 0.77 [0.68, 0.85] | 0.63 | 0.86 |
| dense+sbfl | 0.40 | 0.51 | 0.68 | 0.55 [0.46, 0.64] | 0.65 | 0.84 [0.77, 0.90] | 0.64 | 0.85 |
| dense+sbfl+graphs | 0.36 | 0.52 | 0.68 | 0.53 [0.44, 0.62] | 0.66 | 0.86 [0.79, 0.92] | 0.63 | 0.82 |

Paired against sbfl (Δ mean [95% CI], wins/ties/losses):

- bm25: mrr +0.059 [-0.055, +0.166] 44/8/39; recall@8ktok -0.015 [-0.133, +0.101] 17/53/21
- bm25+fusion-all: mrr +0.047 [-0.069, +0.161] 47/6/38; recall@8ktok +0.038 [-0.092, +0.160] 21/50/20
- bm25+sbfl: mrr +0.236 [+0.146, +0.325] 61/14/16; recall@8ktok +0.136 [+0.051, +0.225] 19/67/5
- fusion+sbfl: mrr +0.227 [+0.139, +0.317] 61/17/13; recall@8ktok +0.191 [+0.101, +0.284] 25/62/4
- sbfl+graphs: mrr +0.003 [-0.040, +0.050] 31/22/38; recall@8ktok +0.025 [-0.035, +0.086] 7/80/4
- bm25+sbfl+graphs: mrr +0.217 [+0.132, +0.310] 62/13/16; recall@8ktok +0.188 [+0.102, +0.279] 25/63/3
- dense: mrr +0.142 [+0.020, +0.261] 54/6/31; recall@8ktok +0.107 [-0.025, +0.240] 29/46/16
- dense+fusion-all: mrr +0.135 [+0.011, +0.252] 51/8/32; recall@8ktok +0.178 [+0.050, +0.310] 34/44/13
- dense+sbfl: mrr +0.252 [+0.168, +0.339] 60/18/13; recall@8ktok +0.248 [+0.147, +0.352] 32/55/4
- dense+sbfl+graphs: mrr +0.228 [+0.143, +0.316] 63/17/11; recall@8ktok +0.269 [+0.175, +0.371] 32/56/3

