FROM python:3.12-slim

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && apt-get install -y --no-install-recommends xvfb xauth \
    && useradd --create-home video \
    && install -d -o video -g video /app/downloads \
    && rm -rf /var/lib/apt/lists/*

COPY app.py extract.py ./
COPY docs ./docs

USER video
EXPOSE 8765
CMD ["xvfb-run", "-a", "gunicorn", "--bind", "0.0.0.0:8765", "--workers", "1", "--threads", "4", "--timeout", "120", "app:application"]
