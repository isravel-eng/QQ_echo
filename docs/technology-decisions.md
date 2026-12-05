# Project Echo — Technology Decisions & Verified Versions

Recorded after installing and testing all packages in Python `3.12.10` and Node `v26.13.1`.

| Layer | Choice | Tested Version | Rationale |
|---|---|---|---|
| Python Runtime | Python 3.12 (`.venv`) | `3.12.10` | Matches baseline; avoids Windows 3.14 wheel gaps |
| API Framework | FastAPI + Uvicorn | `fastapi 0.165.2`, `uvicorn 0.55.0` | Typed OpenAPI generation, single worker on Render Free |
| Validation / ORM | Pydantic v2, SQLAlchemy 2, Alembic | `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1` | Strict contracts & reproducible schema migrations |
| DB Driver & Vector | psycopg 3 + pgvector | `psycopg 3.3.9`, `pgvector 0.5.1` (PG `17.12`, ext `0.8.7`) | Provider-neutral (`DATABASE_URL`), TLS ready, small pool |
| Embeddings | FastEmbed + ONNX Runtime | `fastembed 0.9.1`, `onnxruntime 1.32.0` | Runs `sentence-transformers/all-MiniLM-L6-v2` (384-d) on CPU without PyTorch (`163.9 MB` API boot -> `303.3 MB` after first lazy embed; `333.4 MB` eval) |
| ML / Anomaly | NumPy + Scikit-learn + Joblib | `numpy 2.5.5`, `scikit-learn 1.9.1`, `joblib 1.6.0` | Matches supplied pretrained Isolation Forest (`echo-isolation-forest-synthetic-v1.0.0`) exact training versions; lazy-loaded & SHA-256 verified via `model_loader.py` (`ECHO_ANOMALY_MODEL_PATH`) + independent `rules-baseline-v1.1` diagnostic; CPU-only, no PyTorch/Transformers |
| Document Extraction | PyMuPDF + python-docx | `pymupdf 2.2`, `python-docx 1.2.0` | Local CPU PDF/DOCX extraction with page offsets; honest no-OCR warning |
| Primary LLM SDK | `adaption` (official SDK) | `adaption 0.20.0` | Mandatory live LLM provider (`AdaptionProvider`) via Responses API (`store=False`, `output_text`) supporting hosted models and active Inference Stacks (`stack/project-echo-memory` -> `gemma-4-26b-a4b-it`) + Adaption-managed read-only GitHub OAuth connector; 224 KB pure-Python wheel (`+2.1 MB` RSS measured) |
| Token Encryption | `cryptography` (Fernet) | `cryptography 51.0.1` | Authenticated AES-128-CBC + HMAC-SHA256 encryption for optional opt-in Adaption MCP OAuth 2.1 credentials (`ADAPTION_MCP_OAUTH_ENABLED=false` default) |
| Optional Legacy LLM SDK | `google-genai` (optional extra) | `google-genai 3.7.0` | Retained in `requirements-gemini.txt` / `ai_engine[gemini]` for backward compatibility alongside `MockLLMProvider` for offline CI tests |
| Reproducible Installs | `constraints.txt` + `requirements*.txt` | Cross-platform Python 3.12 | Shared across local dev, GitHub Actions CI, and `backend/Dockerfile` |
| Frontend | React 19 + TS + Vite + Tailwind v4 | `react 19.3.1`, `vite 8`, `tailwindcss 4`, `react-router 8.5.3` | Static bundle hosted on Render Static Site CDN |
| Testing & Lint | pytest, ruff, Vitest, RTL, MSW | `pytest 9.2.0`, `ruff 0.17.6`, `vitest 5`, `msw 3.0.9` | Automated unit, integration, ACL, and bundle-secret verification |
| Local Port Note | Host Postgres port `5433` | `docker-compose.yml` | Windows reserved/blocked host port `5432`; bound `127.0.0.1:5433->5432` |
