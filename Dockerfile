# Demo API image: the model, search index and six personas are baked in, so it runs offline with no API key.
FROM python:3.11-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 HF_HOME=/srv/.hf LLM_PROVIDER=none PORT=8000
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"
ENV HF_HUB_OFFLINE=1
COPY . .
RUN python scripts/ingest_docs.py && python scripts/seed_db.py --reset
WORKDIR /srv/backend
# Only /tmp is writable at runtime on Vercel, so each instance works on its own copy of the seeded data.
CMD ["sh", "-c", "cp -n ../data/app.db /tmp/app.db; cp -rn ../data/index /tmp/; DATABASE_URL=sqlite:////tmp/app.db CHROMA_DIR=/tmp/index/chroma exec uvicorn app.main:app --host 0.0.0.0 --port $PORT"]
