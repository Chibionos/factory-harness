# One image for the Factory Server and every reference role. Standard library only.
#   docker build -f deploy/Dockerfile -t factory-harness .
FROM python:3.12-slim
WORKDIR /app
COPY reference/ reference/
COPY schema/ schema/
COPY examples/ examples/
COPY deploy/factory.json deploy/factory.json
RUN useradd --create-home factory && mkdir -p /data && chown factory /data
USER factory
ENV PYTHONUNBUFFERED=1 FP_CONFIG=/app/deploy/factory.json FP_LEDGER=/data/ledger.jsonl
VOLUME ["/data"]
EXPOSE 8787
# Default: the server. Run a role with the same image, e.g. `python reference/stubs/validator.py`.
CMD ["python", "reference/factory_server.py"]
