FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml alembic.ini ./
COPY backend ./backend
COPY frontend ./frontend
COPY data/twiggy_genie_v1/restaurants.json data/twiggy_genie_v1/dishes.json ./data/twiggy_genie_v1/
RUN pip install --no-cache-dir . && useradd --system --uid 10001 twiggy

USER twiggy
CMD ["python", "-m", "backend.deploy"]
