FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/tsconfig*.json frontend/vite.config.ts ./
COPY frontend/src ./src
ENV VITE_API_BASE_URL=/
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/scripts/__init__.py backend/scripts/contest_catalog.py backend/scripts/run_contest_demo.py backend/scripts/run_demo.py backend/scripts/demo_assistant.py backend/scripts/import_dataset.py backend/scripts/validate_dataset.py backend/scripts/dataset_manifest.json ./scripts/
COPY --from=web /web/dist /ui
USER 65534:65534
EXPOSE 10000
ENTRYPOINT ["python", "-m", "scripts.run_contest_demo"]
