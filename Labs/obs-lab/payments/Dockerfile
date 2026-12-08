FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --system --uid 10001 --create-home app
WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY --chown=app:app pyproject.toml entrypoint.sh ./
COPY --chown=app:app app ./app
COPY --chown=app:app tests ./tests
RUN chmod +x entrypoint.sh
USER app

EXPOSE 8000
# entrypoint чистит PROMETHEUS_MULTIPROC_DIR, иначе счётчики прошлого запуска «воскреснут».
ENTRYPOINT ["./entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
