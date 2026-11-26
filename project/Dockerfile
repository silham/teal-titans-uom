FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/project

COPY project/requirements.txt project/requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

# Reference data and fixtures are read-only inputs to the knowledge base.
COPY data /app/data
COPY project /app/project

ENV PHARMALENS_DATA_DIR=/app/data \
    PHARMALENS_UPLOAD_DIR=/app/uploads

EXPOSE 8000

# Single worker on purpose: run progress is published through an in-process queue.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
