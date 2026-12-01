FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# Fly is the only ingress and terminates TLS: trust its X-Forwarded-*
# headers so request.url carries the public https URL (Twilio webhook
# signature validation depends on it) and rate limits key on the real
# client IP instead of the proxy's (TW-1466).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips=*"]
