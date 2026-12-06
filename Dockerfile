# Kotha AI — WhatsApp AI call bot
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# libgomp1: needed by onnxruntime (Silero VAD + Smart Turn)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py knowledge.json ./
COPY examples ./examples

# WebRTC audio uses random UDP ports, so run with host networking (see docker-compose.yml).
CMD ["python", "bot.py", "-t", "webrtc", "--whatsapp", "--host", "127.0.0.1", "--port", "7860", \
     "--ice-servers", "stun:stun.l.google.com:19302"]
