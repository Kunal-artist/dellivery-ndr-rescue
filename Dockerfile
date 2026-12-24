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
COPY scripts/serve.py ./serve.py
COPY --from=ui /ui/dist ./web/dist
USER 10001:10001
CMD ["python", "-I", "/srv/serve.py"]
