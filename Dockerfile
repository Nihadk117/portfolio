FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY assistant_app ./assistant_app
COPY content ./content
RUN .venv/bin/python -m assistant_app.retrieval && useradd -m -u 1000 app && chown -R app:app /app/.cache
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["uvicorn","assistant_app.api:app","--host","0.0.0.0","--port","7860","--no-proxy-headers"]

