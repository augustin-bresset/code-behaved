| method | tasks | acc@1 | acc@5 | mrr | file_acc@1 | gold in candidates | $ / task |
|---|---|---|---|---|---|---|---|
| dense | 38 | 0.03 | 0.11 | 0.38 | 0.21 |  |  |
| dense+sbfl-lines | 38 | 0.16 | 0.26 | 0.70 | 0.45 |  |  |
| dense+sbfl-lines>llm@30 | 38 | 0.18 | 0.32 | 0.92 | 0.50 | 0.69 | 0.0299 |
| dense>llm@30+test | 38 | 0.13 | 0.29 | 0.75 | 0.39 | 0.60 | 0.0300 |
| dense>llm@30 | 38 | 0.11 | 0.26 | 0.73 | 0.34 | 0.60 | 0.0280 |
| dense+sbfl-lines>llm@30+context | 38 | 0.16 | 0.32 | 0.87 | 0.50 | 0.69 | 0.0312 |
| dense+sbfl-lines>llm@10+context | 38 | 0.16 | 0.26 | 0.84 | 0.50 | 0.55 | 0.0166 |

Each LLM stage against its first stage (Δ mean [95% CI], wins/losses):

- dense+sbfl-lines>llm@30 (n=38): acc@1 +0.026 [+0.000, +0.079] 1/0; mrr +0.212 [+0.096, +0.330] 14/2
- dense>llm@30+test (n=38): acc@1 +0.105 [+0.026, +0.211] 4/0; mrr +0.368 [+0.235, +0.514] 22/3
- dense>llm@30 (n=38): acc@1 +0.079 [+0.000, +0.184] 3/0; mrr +0.349 [+0.217, +0.492] 23/2
- dense+sbfl-lines>llm@30+context (n=38): acc@1 +0.000 [+0.000, +0.000] 0/0; mrr +0.161 [+0.054, +0.269] 13/3
- dense+sbfl-lines>llm@10+context (n=38): acc@1 +0.000 [+0.000, +0.000] 0/0; mrr +0.136 [+0.031, +0.242] 11/3
