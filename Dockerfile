FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ELLIOT_DB=/data/elliot.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home elliot && mkdir /data && chown elliot:elliot /data
COPY elliot ./elliot
COPY static ./static
USER 10001
EXPOSE 8000
CMD ["uvicorn","elliot.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
