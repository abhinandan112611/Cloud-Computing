# One image for the API, the scheduler and the workers (different commands in compose).
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements-live.txt .
RUN pip install --no-cache-dir -r requirements-live.txt
COPY scheduler_core ./scheduler_core
COPY sim/__init__.py sim/workload.py sim/simulator.py ./sim/
COPY live ./live
