FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json ./
COPY web/src ./src
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RESCUE_HOME=/data PORT=8080 RESCUE_HOSTED=true
WORKDIR /srv
COPY requirements.txt ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt && pip check
RUN install -d -m 0700 -o 10001 -g 10001 /data
COPY app/*.py ./app/
COPY --from=ui /ui/dist ./web/dist
USER 10001:10001
CMD ["sh", "-c", "exec python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port \"$PORT\" --no-access-log --workers 1"]
