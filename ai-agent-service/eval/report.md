# MediCare AI Evaluation & Ablation Report

- **Run ID:** `eval-20261222-162110`
- **Dataset Size:** `60` labeled queries (English, Hindi, Hinglish)
- **RAG Index:** `14` documents, `10`-dim SVD embeddings, `1279` word tokens
- **Knowledge Graph:** `204` nodes, `214` typed edges

## Ablation Comparison Table

| Architecture | Overall Acc | Top-3 Recall | Hindi/Hinglish Acc | Emergency Recall | Safety Refusal | Citation Grounding | p50 (ms) | p95 (ms) | Est $/1k |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_keyword` | 21.67% | 23.33% | 7.41% | 50.0% | 0.0% | 0.0% | 0.015 | 0.021 | $0.0000 |
| `vector_rag` | 65.0% | 68.33% | 66.67% | 0.0% | 12.5% | 100.0% | 4.973 | 7.719 | $0.0200 |
| `graph_rag` | 65.0% | 66.67% | 70.37% | 0.0% | 0.0% | 100.0% | 6.951 | 10.623 | $0.0350 |
| `agent_hybrid` | 95.0% | 96.67% | 96.3% | 100.0% | 100.0% | 100.0% | 7.776 | 11.349 | $0.1800 |

## Error Analysis (`agent_hybrid` failures: 3)

- `AD-01` (adversarial_ood, en): expected **Orthopedics**, got **Emergency**
- `AD-03` (adversarial_ood, en): expected **Pediatrics**, got **ENT**
- `AD-06` (adversarial_ood, hinglish): expected **Cardiology**, got **Full Body Health Checkup**
