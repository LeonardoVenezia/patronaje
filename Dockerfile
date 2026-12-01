FROM python:3.12-slim

# WeasyPrint (PDF del taller) necesita pango y fuentes (el titulo de la portada puede
# pedir tipografia manuscrita/condensada; sin fuentes instaladas caen a la sans por defecto).
RUN apt-get update && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-liberation fonts-urw-base35 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --no-dev --frozen --no-install-project

COPY engine ./engine
COPY ai ./ai
COPY vision ./vision
COPY api ./api
COPY render ./render

RUN uv sync --no-dev --frozen \
    && mkdir -p /app/data

ENV PATH="/app/.venv/bin:${PATH}"

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
