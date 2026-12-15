# Upgrader image: runs upgrade.py against the guest's podman socket.
# Build from this directory:  docker build -t upgrader:latest .

# Keep COMPOSE_VERSION in step with the guest's `docker-compose version`, so
# both sides agree on what counts as a changed service.
ARG DOCKER_CLI_VERSION=29
ARG COMPOSE_VERSION=v5.4.0

FROM docker.io/library/docker:${DOCKER_CLI_VERSION}-cli AS docker-cli
FROM docker.io/docker/compose-bin:${COMPOSE_VERSION} AS compose

# Debian (glibc) base so the SDK can load /usr/lib/libvoidstar.so in Antithesis.
FROM docker.io/library/python:3.12-slim

RUN pip install --no-cache-dir antithesis

COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=compose /docker-compose /usr/local/bin/docker-compose

# Podman serves the Docker API on its socket, mounted in by docker-compose.yaml.
ENV DOCKER_HOST=unix:///run/podman/podman.sock
# The guest starts the system under this project name. Without it, compose
# would create a second project instead of replacing the running containers.
ENV COMPOSE_PROJECT_NAME=antithesis
ENV PYTHONUNBUFFERED=1

COPY upgrade.py /app/upgrade.py

ENTRYPOINT ["python3", "/app/upgrade.py"]
