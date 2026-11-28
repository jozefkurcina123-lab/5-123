FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app.py ./
COPY database ./database
COPY jedalen ./jedalen
COPY static ./static
RUN mkdir -p /app/data

EXPOSE 8000
CMD ["uv", "run", "--no-dev", "app.py"]
