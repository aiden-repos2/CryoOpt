# Test tooling only; neither CryoOpt nor project data is baked into this image.
FROM ghcr.io/astral-sh/uv@sha256:2bb3ebca0a796a155094a27773d290c4b074572e6107f171d88d086682fd2500 AS uv
FROM ubuntu:24.04@sha256:33ceb71981b602c1a7443a53469e4dba065f7503eab3078a2d7a57a2ab987517
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git fonts-dejavu-core
ENV UV_PYTHON_INSTALL_DIR=/opt/python
ENV MPLBACKEND=Agg
RUN uv python install 3.12 3.13
RUN uv venv --seed --python 3.12 /opt/py3.12 && uv venv --seed --python 3.13 /opt/py3.13
COPY run_archive.py /opt/check-tools/run_archive.py
WORKDIR /opt/cryoopt-check
ENTRYPOINT ["/opt/py3.12/bin/python", "/opt/check-tools/run_archive.py"]
