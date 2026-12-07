FROM node:24-bookworm-slim AS interface
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/index.html ./
COPY web/src/ src/
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY cloud/run-requirements.txt cloud/run-requirements.txt
RUN pip install --no-cache-dir -r cloud/run-requirements.txt
COPY osler/ osler/
COPY cloud_app.py ./
COPY .streamlit/config.toml .streamlit/config.toml
COPY cloud/supabase-ca.crt cloud/supabase-ca.crt
COPY static/ritmo-r1.svg static/ritmo-r1-icon.png static/
COPY static/fonts/ManropeVariable.woff2 static/fonts/Manrope-OFL.txt static/fonts/
COPY --from=interface /app/web/dist web/dist
USER 65532:65532
CMD ["sh", "-c", "exec uvicorn osler.run_cloud:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
