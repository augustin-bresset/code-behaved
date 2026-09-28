| method | tasks | acc@1 | acc@5 | mrr | file_acc@1 | gold in candidates | $ / task |
|---|---|---|---|---|---|---|---|
| dense | 40 | 0.12 | 0.20 | 0.27 | 0.28 |  |  |
| dense+sbfl-lines | 40 | 0.25 | 0.40 | 0.48 | 0.47 |  |  |
| dense>llm@30+test | 40 | 0.25 | 0.35 | 0.47 | 0.47 | 0.40 | 0.0243 |
| dense+sbfl-lines>llm@30 | 40 | 0.40 | 0.53 | 0.67 | 0.62 | 0.62 | 0.0283 |
| dense>llm@30 | 40 | 0.25 | 0.33 | 0.43 | 0.47 | 0.40 | 0.0225 |
| dense+sbfl-lines>llm@30+context | 40 | 0.40 | 0.53 | 0.66 | 0.65 | 0.62 | 0.0294 |
| dense+sbfl-lines>llm@10+context | 40 | 0.35 | 0.42 | 0.61 | 0.57 | 0.51 | 0.0148 |

Each LLM stage against its first stage (Δ mean [95% CI], wins/losses):

- dense>llm@30+test (n=40): acc@1 +0.125 [+0.000, +0.250] 6/1; mrr +0.197 [+0.090, +0.308] 11/1
- dense+sbfl-lines>llm@30 (n=40): acc@1 +0.150 [+0.025, +0.275] 7/1; mrr +0.184 [+0.072, +0.298] 12/1
- dense>llm@30 (n=40): acc@1 +0.125 [+0.000, +0.250] 6/1; mrr +0.158 [+0.055, +0.269] 10/2
- dense+sbfl-lines>llm@30+context (n=40): acc@1 +0.150 [+0.025, +0.275] 7/1; mrr +0.178 [+0.078, +0.289] 12/1
- dense+sbfl-lines>llm@10+context (n=40): acc@1 +0.100 [+0.000, +0.225] 5/1; mrr +0.130 [+0.033, +0.228] 9/1
