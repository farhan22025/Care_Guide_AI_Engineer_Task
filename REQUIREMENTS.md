# REQUIREMENTS


Phase 0 copies this part verbatim into `REQUIREMENTS.md`, under the heading `# REQUIREMENTS`.

## 1. Host (Fedora Workstation)

| Item | Minimum | Notes |
|---|---|---|
| OS | Fedora, current release | SELinux stays enforcing |
| git | any | |
| Docker Engine | 24+ | docker-ce from Docker's Fedora repo, or moby-engine as fallback |
| Docker Compose | v2 | must work as `docker compose` |
| Node.js and npm | 20+ and 10+ | host dev convenience only; builds run in containers |
| make, curl, jq, iproute (ss) | any | |
| tesseract, tesseract-langpack-eng, poppler-utils | any | host copies are for debugging only |
| Free disk | 15 GB | images, CPU torch, model cache |
| RAM | 8 GB | 16 GB recommended for the 3-worker benchmark |
| User in `docker` group | yes | log out and back in after setup |

Python runs only in containers (`python:3.11-slim`). Do not create a host virtualenv.

## 2. Container images (pull in Phase 0)

- `python:3.11-slim`
- `pgvector/pgvector:pg16`
- `node:20-alpine`
- `nginx:1.27-alpine`

## 3. Backend image: apt packages

`tesseract-ocr`, `tesseract-ocr-eng`, `libglib2.0-0`, `libgomp1`, `curl`

Install torch from the CPU index before the other requirements, to avoid multi-GB CUDA wheels:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
```

## 4. Backend Python packages

`backend/requirements.txt`:

```text
fastapi>=0.110
uvicorn[standard]>=0.29
sqlalchemy>=2.0.30
alembic>=1.13
pydantic>=2.6
pydantic-settings>=2.2
psycopg[binary]>=3.1
pgvector>=0.2.5
python-multipart>=0.0.9
slowapi>=0.1.9
pymupdf>=1.24
pytesseract>=0.3.10
pillow>=10.3
opencv-python-headless>=4.9
numpy>=1.26
pandas>=2.2
openpyxl>=3.1
xlrd>=2.0.1
charset-normalizer>=3.3
sentence-transformers>=2.7
anthropic>=0.30
openai>=1.30
httpx>=0.27
```

`backend/requirements-dev.txt`:

```text
pytest>=8
pytest-cov>=5
faker>=24
reportlab>=4.1
```

After the first successful image build, write exact versions to `backend/requirements.lock` (`pip freeze` inside the container) and install from the lock file afterward.

## 5. Frontend packages

- Runtime: `react`, `react-dom` (18.x)
- Dev: `typescript` (5.x), `vite` (5.x), `@vitejs/plugin-react`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`, `@types/react`, `@types/react-dom`
- Commit `package-lock.json`.

## 6. Services and ports (loopback only)

| Service | Container port | Host binding |
|---|---|---|
| db | 5432 | 127.0.0.1:5433 |
| api | 8000 | 127.0.0.1:8000 |
| web (nginx) | 80 | 127.0.0.1:8080 |
| worker | none | none |

## 7. Environment variables (`.env.example`, every variable documented)

| Variable | Default in .env.example |
|---|---|
| ENV | development |
| API_KEY | change-me-dev-key (the app refuses to start if ENV=production and this value is unchanged) |
| DATABASE_URL | postgresql+psycopg://docint:docint@db:5432/docint |
| POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB | docint, docint, docint |
| LLM_PROVIDER | none (none, anthropic, or openai) |
| LLM_MODEL | empty (required when the provider is not none) |
| ANTHROPIC_API_KEY, OPENAI_API_KEY | empty |
| CORS_ORIGINS | http://localhost:8080,http://127.0.0.1:8080 |
| MAX_UPLOAD_MB | 50 |
| MAX_PAGES | 2000 |
| OCR_WORKERS | 0 (0 means CPU count) |
| JOB_LEASE_SECONDS | 600 |
| JOB_HEARTBEAT_SECONDS | 60 (must be less than JOB_LEASE_SECONDS) |
| RATE_LIMIT | 60/minute |
| UPLOAD_DIR | /data/uploads |

---

