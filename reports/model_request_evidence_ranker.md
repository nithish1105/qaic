# Model Report — Model G: Farmer Request Evidence Ranker

- **Status**: `not_trained_no_outcomes`
- **Model Key**: `request_evidence_ranker`
- **Decision**: Not trained because `/datasets` does not contain usable labels or series.

## Reason (From Dataset Audit)

Zero historical water request decision logs (approved / partially_approved / rejected) exist in /datasets.

## Production Fallback Retained

Keep Prompt 8 neutral, explainable rule-based evidence checker (never uses protected/personal attributes).

## Required Real Data to Unlock Training

- Anonymized historical farmer request logs with administrator review outcomes and binding constraints