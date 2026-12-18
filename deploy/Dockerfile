# syntax=docker/dockerfile:1.7
# Image của Trát: máy chủ FastAPI kèm trang web đã dựng. Build từ thư mục gốc của repo:
#   docker build -f deploy/Dockerfile .
# Model và dữ liệu không nằm trong image: trên Kubernetes chúng nằm ở PVC (deploy/k8s/trat.yaml), trên một máy Docker
# thì deploy/compose.yaml gắn chúng vào bằng bind mount.
# Cache mount (trat-npm, trat-pip) giữ thư viện đã tải giữa các lần build trên cùng một máy Docker.

FROM node:24-alpine AS web
WORKDIR /src/web
# Chép tệp khai báo thư viện trước: sửa code giao diện thì lớp npm ci vẫn dùng lại được
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,id=trat-npm,target=/root/.npm npm ci --prefer-offline --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
# PIP_DEFAULT_TIMEOUT, PIP_RETRIES: máy build có lúc tải PyPI dưới 100 kB/s, nên pip chờ mỗi lần đọc tới 120 giây
# và thử lại tới 10 lần
ENV PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    TRAT_HOST=0.0.0.0 \
    TRAT_PORT=8000
# libgomp1 cho paddlepaddle; libglib2.0-0 và libgl1 cho opencv, vì paddlex kéo theo bản opencv-python cần libGL
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
# torch bản CPU cài trước từ index CPU của PyTorch, để vietocr không kéo bản CUDA từ PyPI
RUN --mount=type=cache,id=trat-pip,target=/root/.cache/pip \
    pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt
COPY trat/ trat/
COPY scripts/ scripts/
COPY server/ server/
COPY tools/ tools/
COPY --from=web /src/web/dist web/dist
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn server.main:app --host \"$TRAT_HOST\" --port \"$TRAT_PORT\""]
