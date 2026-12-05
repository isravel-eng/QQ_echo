# Project Echo — Technology Decisions & Verified Versions

Recorded after installing and testing all packages in Python `3.12.10` and Node `v26.13.1`.

| Layer | Choice | Tested Version | Rationale |
|---|---|---|---|
| Python Runtime | Python 3.12 (`.venv`) | `3.12.10` | Matches baseline; avoids Windows 3.14 wheel gaps |
| API Framework | FastAPI + Uvicorn | `fastapi 0.165.2`, `uvicorn 0.55.0` | Typed OpenAPI generation, single worker on Render Free |
| Validation / ORM | Pydantic v2, SQLAlchemy 2, Alembic | `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1` | Strict contracts & reproducible schema migrations |
| DB Driver & Vector | psycopg 3 + pgvector | `psycopg 3.3.9`, `pgvector 0.5.1` (PG `17.12`, ext `0.8.7`) | Provider-neutral (`DATABASE_URL`), TLS ready, small pool |
| Embeddings | FastEmbed + ONNX Runtime | `fastembed 0.9.1`, `onnxruntime 1.32.0` | Runs `sentence-transformers/all-MiniLM-L6-v2` (384-d) on CPU without PyTorch (`163.9 MB` API boot -> `303.3 MB` after first lazy embed; `333.4 MB` eval) |
| ML / Stats | NumPy + Scikit-learn | `numpy 2.5.5`, `scikit-learn 1.9.1` | Windowed numerical features (`rules-baseline-v1.1`) + experimental IsolationForest (`>= 8` windows); no external anomaly model artifact loaded |
| Document Extraction | PyMuPDF + python-docx | `pymupdf 2.2`, `python-docx 1.2.0` | Local CPU PDF/DOCX extraction with page offsets; honest no-OCR warning |
| Optional LLM SDK | `google-genai` (optional extra) | `google-genai 3.7.0` | Separated into `requirements-gemini.txt` / `ai_engine[gemini]`; default `LLM_PROVIDER=mock` needs zero Gemini SDK |
| Reproducible Installs | `constraints.txt` + `requirements*.txt` | Cross-platform Python 3.12 | Shared across local dev, GitHub Actions CI, and `backend/Dockerfile` |
| Frontend | React 19 + TS + Vite + Tailwind v4 | `react 19.3.1`, `vite 8`, `tailwindcss 4`, `react-router 8.5.3` | Static bundle hosted on Render Static Site CDN |
| Testing & Lint | pytest, ruff, Vitest, RTL, MSW | `pytest 9.2.0`, `ruff 0.17.6`, `vitest 5`, `msw 3.0.9` | Automated unit, integration, ACL, and bundle-secret verification |
| Local Port Note | Host Postgres port `5433` | `docker-compose.yml` | Windows reserved/blocked host port `5432`; bound `127.0.0.1:5433->5432` |
