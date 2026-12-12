# cloud/Dockerfile - one image for every "cloud" program: the ingest service,
# the twin service, and the AI training job. Each compose service just runs a
# different command inside it (like one JAR with several main classes).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY cloudtwin cloudtwin
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg
CMD ["python", "-m", "cloudtwin.twin_server"]
