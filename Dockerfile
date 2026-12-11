FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/data/hf_cache

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY main.py README.md DEPLOYMENT.md seed.py populate_quiz_bank.py manual_quiz_bank.py ./
COPY static ./static
COPY ops ./ops
COPY sample_data ./sample_data
COPY start.sh ./start.sh
RUN mkdir -p /app/data/uploads && chown -R 10001:10001 /app
USER 10001:10001

EXPOSE 8000
CMD ["sh", "./start.sh"]
