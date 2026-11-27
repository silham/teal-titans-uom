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

# Any number of workers: runs are claimed with database locks and progress goes over LISTEN/NOTIFY.
# One is the default for development; set WEB_CONCURRENCY for more. The access log is our own (no query strings).
# The settings are checked first, so an unsafe production configuration is a failed container with a message.
CMD ["sh", "-c", "python -m pharmalens.ops check-config && exec uvicorn main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-1} --no-access-log"]
