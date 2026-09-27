| method | tasks | acc@1 | acc@5 | mrr | file_acc@1 | gold in candidates | $ / task |
|---|---|---|---|---|---|---|---|
| dense | 99 | 0.26 | 0.46 | 0.44 | 0.58 |  |  |
| dense+sbfl-lines | 99 | 0.45 | 0.58 | 0.62 | 0.68 |  |  |
| dense>llm@30 | 99 | 0.48 | 0.60 | 0.70 | 0.75 | 0.70 | 0.0243 |
| dense+sbfl-lines>llm@30 | 99 | 0.64 | 0.74 | 0.85 | 0.87 | 0.85 | 0.0270 |
| dense+sbfl-lines>llm@30+context | 99 | 0.65 | 0.75 | 0.86 | 0.88 | 0.85 | 0.0285 |
| dense>llm@30+test | 99 | 0.53 | 0.62 | 0.73 | 0.79 | 0.70 | 0.0255 |
| dense+sbfl-lines>llm@10+context | 99 | 0.60 | 0.69 | 0.80 | 0.85 | 0.75 | 0.0146 |

Each LLM stage against its first stage (Δ mean [95% CI], wins/losses):

- dense>llm@30 (n=99): acc@1 +0.222 [+0.131, +0.313] 24/2; mrr +0.258 [+0.184, +0.335] 40/4
- dense+sbfl-lines>llm@30 (n=99): acc@1 +0.182 [+0.101, +0.263] 19/1; mrr +0.233 [+0.160, +0.306] 36/3
- dense+sbfl-lines>llm@30+context (n=99): acc@1 +0.192 [+0.111, +0.273] 21/2; mrr +0.240 [+0.165, +0.314] 38/2
- dense>llm@30+test (n=99): acc@1 +0.263 [+0.172, +0.354] 27/1; mrr +0.291 [+0.217, +0.369] 42/2
- dense+sbfl-lines>llm@10+context (n=99): acc@1 +0.141 [+0.061, +0.222] 16/2; mrr +0.180 [+0.114, +0.246] 28/2
