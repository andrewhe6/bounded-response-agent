# Bounded Response as a container (O13d, decision D22): one instance for one system, joined to
# that system's internal Compose network by deploy/compose.agent.yaml. Build it from a clone:
#
#     docker build -f deploy/Dockerfile -t bounded-response-agent:local .
#
# or let `bounded-agent attach --container` (Q2e) write a build context with these same files from the
# installed program, and the override that builds it on the system's network.
#
# It is built locally and never pushed. It runs as a non-root user, never gets the Docker socket
# (BRA_IN_CONTAINER makes Bounded Response refuse every Docker command), and reads its private
# configuration from a read-only mount at /config and keeps its store in a volume at /runtime.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    BRA_IN_CONTAINER=1 BRA_CONFIG_DIR=/config BRA_RUNTIME_DIR=/runtime
RUN useradd --system --no-create-home --uid 10002 agent \
    && mkdir /runtime && chown 10002 /runtime   # a new named volume takes this owner, so the store is writable
WORKDIR /agent
COPY requirements.txt /agent/
# The release's lock (config/requirements.lock): every runtime dependency, each checked against its hash.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY server.py /agent/
COPY product/ /agent/product/
COPY integrations/ /agent/integrations/
COPY webapp/ /agent/webapp/
COPY contract_kit/ /agent/contract_kit/
COPY manifests/ /agent/manifests/
COPY reference/ /agent/reference/
COPY skills/ /agent/skills/
USER 10002
EXPOSE 8000
# Listens on the container's interfaces; Compose publishes the port on 127.0.0.1 only.
CMD ["python", "server.py", "--port", "8000", "--listen-all"]
