FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AIR_MODE=shared_cpcb

COPY backend/requirements.txt backend/requirements.txt
COPY route_planner/requirements.txt route_planner/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY database database
COPY route_planner route_planner

USER 10001
EXPOSE 3001
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "3001"]
