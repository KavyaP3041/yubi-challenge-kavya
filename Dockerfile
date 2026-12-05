# Zero third-party dependencies: the whole system runs on the Python standard library,
# so the only thing to pin is the interpreter itself.
FROM python:3.12.7-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY config ./config
COPY src ./src
COPY tests ./tests
COPY Makefile pyproject.toml README.md ./
CMD ["python", "-m", "voiceaudit", "run", "--calls", "100000", "--seed", "42", "--out", "out"]
