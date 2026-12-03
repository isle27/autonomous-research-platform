FROM python:3.13.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 axiom
COPY alembic.ini ./
COPY migrations ./migrations
COPY axiom ./axiom
USER axiom
EXPOSE 8000
CMD ["uvicorn", "axiom.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

