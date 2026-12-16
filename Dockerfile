FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
RUN pip install --no-cache-dir . && useradd --uid 10001 --create-home lares \
    && mkdir -p /app/output /app/runtime && chown -R lares:lares /app/output /app/runtime
COPY config/ ./config/
USER lares
EXPOSE 8090
ENTRYPOINT ["lares-display"]
CMD ["--host", "0.0.0.0", "--port", "8090"]
