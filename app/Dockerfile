# DuyAI Customer Support – dịch vụ AI chạy cạnh Chatwoot
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TZ=Asia/Ho_Chi_Minh

# Tesseract (đọc chữ trong ảnh, tiếng Việt) dùng làm dự phòng khi mô hình AI không đọc được ảnh
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng curl tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY duyai ./duyai
RUN useradd -r -u 10001 -m duyai && mkdir -p /data/uploads && chown -R duyai /data /app
USER duyai

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1
CMD ["sh", "-c", "python -m duyai.cli migrate && python -m duyai.cli serve"]
