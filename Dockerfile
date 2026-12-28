# 单服务部署镜像：构建前端，后端（Django）托管静态文件 + API
# workers=1：定时调度线程与后台执行线程在进程内，多 worker 会重复触发
FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/config ./config
COPY backend/core ./core
COPY backend/manage.py backend/seed.py ./
COPY --from=frontend /build/dist ./static
ENV STATIC_DIR=/app/static
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 8 --timeout 120"]
