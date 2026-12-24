FROM mcr.microsoft.com/playwright/python:v1.55.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
    libjpeg-dev libopenjp2-7-dev libffi-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt
# CI sets SKIP_CAMOUFOX_FETCH=1 to validate the image without downloading browsers.
ARG SKIP_CAMOUFOX_FETCH=0
ARG APP_VERSION=0.1.0
ENV APP_VERSION=$APP_VERSION
# camoufox fetch calls api.github.com; unauthenticated builds hit 60 req/hr and 403.
# Pass a token via BuildKit: --secret id=github_token,env=GITHUB_TOKEN (see publish-ghcr workflow).
RUN --mount=type=secret,id=github_token,required=false \
  if [ "$SKIP_CAMOUFOX_FETCH" = "0" ]; then \
    if [ -f /run/secrets/github_token ]; then export GITHUB_TOKEN="$(cat /run/secrets/github_token)"; fi; \
    camoufox fetch; \
  fi

COPY backend/ ./backend/
WORKDIR /app/backend

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
