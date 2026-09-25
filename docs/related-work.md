# Related work (survey of 2026-09-25)

The references below were collected by a web search in September 2026. IssueExec, SpIDER and AML were checked by hand. Many 2026 entries are arXiv preprints: re-verify each one before citing it.

## Text (IR) + spectra, and combining fault-localization signals

The closest prior art to our failing-test results.

- **AML**: Le, Oentaryo, Lo, *Information Retrieval and Spectrum Based Bug Localization: Better Together*, ESEC/FSE 2015. [pdf](http://www.mysmu.edu/faculty/davidlo/papers/esec-fse15-debugging.pdf) · [doi](https://dx.doi.org/10.1145/2786805.2786880). It adaptively combines bug-report IR with spectra. Our BM25 + Ochiai is the same idea.
- **NetML**: Hoang et al., TSE 2018. [arXiv](https://arxiv.org/abs/1802.09729). IR + spectra, with network-Lasso over similar reports and methods.
- **PROMESIR**: Poshyvanyk et al., TSE 2007.
- Dit, Revelle, Poshyvanyk, EMSE 2013. [link](https://link.springer.com/article/10.1007/s10664-011-9194-4). Feature location fusing text, execution traces and link analysis on the call graph.
- **SBIR / RAFL**: Motwani & Brun, ICSE 2023. [arXiv](https://arxiv.org/abs/2011.08340). Unsupervised rank aggregation of IR and SBFL.
- Learning to rank over many fault-localization signals:
  - **MULTRIC**: Xuan & Monperrus, ICSME 2014.
  - **FLUCCS**: Sohn & Yoo, ISSTA 2017, adding code and change metrics.
  - **TraPT**: OOPSLA 2017.
  - **Savant**: ISSTA 2016.
  - **DeepFL**: ISSTA 2019.
  - **CombineFL**: Zou et al., TSE 2021. [arXiv](https://arxiv.org/abs/1803.09939).

  Our fusion is an untrained special case of these.
- **PRFL**: Zhang et al., ISSTA 2017 / TSE 2019. [pdf](https://lingming.cs.illinois.edu/publications/tse2019.pdf). PageRank over the dynamic call graph reweights SBFL: the precedent for spectra + behavioral graph.
- **GRACE**: Lou et al., ESEC/FSE 2021. A GNN over the test–code coverage graph.
- **FlexFL**: Xu et al., TSE 2025. [arXiv](https://arxiv.org/abs/2411.10714). Merges IR, Ochiai and LLM candidates; bug report + trigger tests beat tests alone.
- Python SBFL: Rezaalipour & Furia, EMSE 2024 ([arXiv](https://arxiv.org/abs/2305.19834)), on BugsInPy.

## Graph-based localization for LLM agents (static graphs)

- **LocAgent**: ACL 2025. [arXiv](https://arxiv.org/abs/2503.09089). Contain, import, invoke and inherit edges, with BM25 entity search; introduced Loc-Bench.
- **RepoGraph**: ICLR 2025. [openreview](https://openreview.net/forum?id=dw9VUsSHGB).
- **CodexGraph**: NAACL 2025. [acl](https://aclanthology.org/2025.naacl-long.7/).
- **OrcaLoca**: ICML 2025. [arXiv](https://arxiv.org/abs/2502.00350).
- **CoSIL**: ASE 2025. [arXiv](https://arxiv.org/abs/2503.22424).
- **KGCompass**: arXiv 2503.21710.
- **SpIDER**: EMNLP 2026. [arXiv](https://arxiv.org/abs/2512.16956). Dense retrieval expanded along containment and call edges: +13% relative with containment edges, +27% with call edges. This contradicts our single-graph finding. Their setting differs: dense retrieval, their own benchmark.
- **LARGER**: arXiv 2605.16352. Grep anchors plus confidence-weighted k-hop expansion, capped at 10 neighbours per anchor. It targets the "dense graphs drown precise ones" problem we observed on sqlglot.
- **SweRank**: ICLR 2026. [arXiv](https://arxiv.org/abs/2505.07849). Retrieve-and-rerank without graphs.
- **Agentless**: FSE 2025. [arXiv](https://arxiv.org/abs/2407.01489).
- **SWE-agent**: NeurIPS 2024. [arXiv](https://arxiv.org/abs/2405.15793).
- **AutoCodeRover**: ISSTA 2024. [arXiv](https://arxiv.org/abs/2404.05427). AST search plus method-level SBFL from the developer tests.

## Runtime traces or coverage for LLM localization

- **IssueExec**: Liu et al., arXiv 2607.17286, July 2026. [arXiv](https://arxiv.org/abs/2607.17286). Retrieves the existing tests relevant to an issue, runs them, and analyzes their traces hierarchically. On SWE-bench Lite: +41.6 % function-level Recall@1 over the strongest baseline. It argues that failing tests are not available at issue time.
- **XAgent**: arXiv 2609.09769. Differential call trees from generated failing and passing reproduction scripts.
- **DAIRA**: arXiv 2603.22048. Runtime stacks and variable states inside the agent loop.
- **LLM4FL**: arXiv 2409.13642. Static call graph plus coverage, ordered by Ochiai.
- **SieveFL**: arXiv 2605.13491. Filters candidates by coverage.
- **AutoFL** (FSE 2024), **AgentFL**, **SoapFL** (TSE 2025).
- **DEVLoRe**: TOSEM 2025. [arXiv](https://arxiv.org/abs/2412.03905). Issue text, stack trace and debug information complement each other.

## Co-change / logical coupling

- **ROSE**: Zimmermann et al., ICSE 2004.
- Sisman & Kak, MSR 2012: version history for IR bug localization.
- Tantithamthavorn et al., 2013: co-change for bug localization.
- **AmaLgam**: ICPC 2014.
- Kagdi et al., EMSE 2013.
- **Locus**: ASE 2016.
- **FixLocator**: FSE 2022.
- **RepoMem**: ICLR 2026. [arXiv](https://arxiv.org/abs/2510.01003). Commit-history memory for agents.

No LLM-era work found that uses co-change as a localization graph.

## Tools

- **code-graph-rag**: merges `sys.monitoring` test traces into a Memgraph code graph, with an MCP server. No paper or evaluation found.
- **codegraph-mcp**: exposes covering tests.
- **Codebase-Memory**: arXiv 2603.27277.
- **CodeNib**: arXiv 2607.25431.

## Benchmarks and budgeted metrics

- **Recall within a token budget is not new.**
  - SWE-bench (ICLR 2024, [arXiv](https://arxiv.org/abs/2310.06770)) reports BM25 recall of the gold files under 13k, 27k and 50k tokens.
  - Agent Retrieval Bench (arXiv 2607.24882) defines BCY@8k at file level.
  - The Recall Trap (arXiv 2608.14838) shows that more recall can lower resolution under a fixed budget.
  - Effort-aware localization metrics are older still: the EXAM score, and LOC-based effort in Kamei et al. (TSE 2013).
  - Ours is a function-level variant.
- **Benchmarks mined from fixes:** Loc-Bench, MULocBench, SweLoc, GREPO, SWE-rebench (NeurIPS 2025), Bench4BL (ISSTA 2018), FinerBench4BL (method level), BugsInPy (FSE 2020), Defects4J (ISSTA 2014).
- **Query bias:** Kochhar, Tian, Lo (ASE 2014) show that reports naming the buggy code inflate IR results. Commit messages describe the fix, which is worse, so masking identifiers is necessary but reviewers will ask for issue text.

## Where this leaves code-behaved

- **Known:**
  - text + spectra beats either alone (AML 2015 → FlexFL 2025);
  - graph + spectra (PRFL 2017);
  - fusing signals helps (CombineFL; reciprocal rank fusion);
  - budgeted recall;
  - runtime traces for LLM localization (IssueExec, XAgent 2026).
- **Plausibly new:**
  - A head-to-head of seven heterogeneous graphs under one protocol: static calls, observed calls, test co-occurrence, co-change, class, file, inheritance.
  - The negative results for single-graph and behavioral-neighbourhood expansion.
  - The agreement-lift analysis, and the density explanation for large repositories.
  - "A traceback alone is worth the whole failing execution" on crashing bugs.
  - An open Python tool built on `sys.monitoring`, with no infrastructure.
- **Needed for a main venue:**
  - issue-text benchmarks (SWE-bench Lite/Verified, Loc-Bench) against published localizers;
  - standard fusion baselines (RRF, CombSUM, learned LTR) and PRFL;
  - a dense retriever next to BM25;
  - realistic test settings (no failing test, LLM-written reproduction tests);
  - a downstream agent evaluation.
