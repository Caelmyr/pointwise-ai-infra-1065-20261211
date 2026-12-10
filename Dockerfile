FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src /app/src
RUN mkdir -p /data
EXPOSE 8080
CMD ["python3","-m","pulsetape","--db","/data/replay.sqlite","serve","--host","0.0.0.0","--port","8080"]
