# Retrieval-only replay for issue #69

- Rounds measured: 40 (first 5 discarded), arm order alternated every round.
- Index: `experiments/issue69-grh-pilot/index.json` revision `bbd5c2092a96ddd0b36931429672063c80b30bd1`; 204 declarations.
- Latency is the in-process call on the loaded index; it excludes MCP/HTTP transport and model time.

| Measure | Page | Search |
| --- | ---: | ---: |
| Calls replayed | 240 | 360 |
| Calls raising an error | 40 | 0 |
| Rows returned | 3560 | 320 |
| Payload bytes | 1589000 | 658880 |
| Median call, ms | 0.0476 | 1.5903 |
| p95 call, ms | 0.0988 | 2.2403 |
| Total call time, ms | 13.11 | 597.6 |
| Recorded dispatcher call, median ms | 0.0009 | 0.0041 |
| Recorded payload per trajectory, bytes | 39725 | 16472 |

Sequential page calls needed to reach the first declaration returned by each search:

| Query | Page calls |
| --- | ---: |
| `GmSmoothedExplicitFormula` | 1 |
| `GmPrimitiveEulerLoss` | 1 |
| `vonMangoldt` | 1 |
| `totient` | 10 |
