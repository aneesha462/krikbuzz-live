FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8000 DB_PATH=/data/live.sqlite
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY web web
COPY krikbuzz krikbuzz
COPY scripts/entrypoint.py /app/entrypoint.py
EXPOSE 8000
CMD ["python", "entrypoint.py"]
