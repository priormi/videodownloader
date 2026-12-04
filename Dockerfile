FROM python:3.12-slim

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 xvfb xauth \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && useradd --create-home --user-group videodownloader \
    && install -d -o videodownloader -g videodownloader /app/downloads \
    && rm -rf /var/lib/apt/lists/*

COPY app.py extract.py ./
COPY docs ./docs

USER videodownloader
EXPOSE 8765
CMD ["xvfb-run", "-a", "gunicorn", "--bind", "0.0.0.0:8765", "--workers", "1", "--threads", "4", "--timeout", "120", "app:application"]
