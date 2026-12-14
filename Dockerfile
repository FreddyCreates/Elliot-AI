FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ELLIOT_DB=/data/elliot.sqlite3 ELLIOT_STUDIO_DB=/data/studio.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends git && pip install --no-cache-dir -r requirements.txt && apt-get purge -y git && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* && useradd --uid 10001 --create-home elliot && mkdir /data && chown elliot:elliot /data
COPY elliot ./elliot
COPY static ./static
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2)"
CMD ["uvicorn","elliot.studio.mount:app","--host","0.0.0.0","--port","8000","--workers","1"]

