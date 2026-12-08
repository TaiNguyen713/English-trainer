FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DATA_DIR=/data ENV_FILE=/data/.env REQUIRE_AUTH=true
WORKDIR /app
COPY requirements.txt .
RUN grep -v "^fpdf2\|^pytest\|^httpx" requirements.txt > /tmp/req.txt && pip install -r /tmp/req.txt
COPY backend ./backend
COPY frontend ./frontend
RUN useradd -m app && mkdir -p /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8000'))"
# Web hosts inject PORT; default 8000. TLS is terminated by the host/proxy.
CMD ["sh", "-c", "exec python -m uvicorn backend.app.main:app_factory --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
