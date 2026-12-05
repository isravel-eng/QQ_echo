# Project Echo — Supplied Pretrained Isolation Forest Artifact

This directory holds the supplied pretrained Isolation Forest anomaly detection artifact used as Project Echo's **primary ML anomaly predictor**.

## Expected Layout

```text
ai_engine/models/anomaly/
├── isolation_forest_pipeline.joblib   # Binary model artifact (gitignored — never commit)
├── metadata.json                      # Tracked contract, thresholds, calibration scores, SHA-256
└── README.md                          # Artifact provenance & provisioning guide
```

## Artifact Summary (from `metadata.json`)

- **Model type**: `sklearn.ensemble.IsolationForest` (`n_estimators=300`, `contamination="auto"`, `random_state=42`)
- **Model version**: `echo-isolation-forest-synthetic-v1.0.0`
- **Training data type**: `synthetic_demo_only`
- **Production warning**: Synthetic-data demo artifact only. Retrain and recalibrate on approved, representative organizational history before production use.
- **Exact five-feature input contract (strict order)**:
  1. `incident_count`
  2. `previous_incident_average`
  3. `repeated_issue_ratio`
  4. `unresolved_incidents`
  5. `decision_reversal_count`
- **Calibration & threshold**:
  - Raw anomaly score: `-model.decision_function(X)[0]` (higher = more anomalous)
  - Stored `raw_anomaly_threshold`: `0.09791760210263246`
  - Stored `normalized_threshold` / `calibration_quantile`: `0.97`
  - Calibrated score: empirical percentile of raw anomaly score against the 794 held-out normal reference scores in `metadata.json` (**not a probability of failure**).
- **Verified SHA-256**: `bdf0e8b8b41f4056e81dad2b9659cbf96aef4defff14fa57527e06f712b1221a`
- **Pinned runtime compatibility**: `scikit-learn==1.9.1`, `numpy==2.5.5`, `joblib==1.6.0` (locked in repository `constraints.txt`).

## Why the `.joblib` Binary Is Excluded from Git

Serialized scikit-learn binaries are excluded via `.gitignore` (`*.joblib`, `ai_engine/models/anomaly/*.joblib`) so large binary blobs do not bloat Git history and artifact integrity is always verified against the tracked `metadata.json` SHA-256 checksum.

## Provisioning

### Local Development

Place the supplied `isolation_forest_pipeline.joblib` into `ai_engine/models/anomaly/` (or point `ECHO_ANOMALY_MODEL_PATH` to its location) and verify integrity:

```bash
python scripts/provision_anomaly_model.py --source /path/to/isolation_forest_pipeline.joblib
# Or verify an already-staged file:
python scripts/provision_anomaly_model.py --verify-only
```

### Render Free / Container Deployment

1. Host the verified `.joblib` artifact in a private release asset, object store, or signed HTTPS URL (never commit it to Git).
2. Configure `ECHO_ANOMALY_MODEL_PATH` (optional; defaults to `/app/ai_engine/models/anomaly/isolation_forest_pipeline.joblib`) and `ECHO_ANOMALY_MODEL_URL` (secret/private download URL if provisioning at startup or container build time).
3. Run the SHA-256 verified provisioning script before launching Uvicorn (or bake it into an approved private image build):

```bash
python scripts/provision_anomaly_model.py --url "$ECHO_ANOMALY_MODEL_URL"
```

If the binary is absent, corrupted, has an invalid checksum, or runs under incompatible `scikit-learn`/`numpy`/`joblib` versions, Project Echo refuses to silently substitute another model, logs the explicit reason, and falls back transparently to `rules_baseline_fallback`.
