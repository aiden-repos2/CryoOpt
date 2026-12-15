# Use tools/ as the build context; no source checkout or project data is included.
FROM ghcr.io/astral-sh/uv@sha256:2bb3ebca0a796a155094a27773d290c4b074572e6107f171d88d086682fd2500 AS uv
FROM ubuntu:24.04@sha256:33ceb71981b602c1a7443a53469e4dba065f7503eab3078a2d7a57a2ab987517
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git binutils patchelf xvfb xauth openbox tini dbus-x11 fonts-dejavu-core \
    libnss3 libxcomposite1 libxdamage1 libxrandr2 libxkbcommon0 libxkbcommon-x11-0 \
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
    libx11-xcb1 libxss1 libasound2t64 libegl1 libopengl0 libgl1 libdbus-1-3 \
    libfontconfig1 libfreetype6 libglib2.0-0t64 libxcb-shape0 libsnappy1v5 \
    libopus0 libxfixes3 libxtst6 libwebp7 libwebpdemux2 libwebpmux3 \
    libminizip1t64 liblcms2-2 libgtk-3-0t64 libcups2t64
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv python install 3.12 3.13 && \
    uv venv --seed --python 3.12 /opt/py3.12 && \
    uv venv --seed --python 3.13 /opt/py3.13
RUN useradd --create-home --uid 10001 cryoopt-check && \
    mkdir /opt/cryoopt-check && chown -R cryoopt-check /opt/cryoopt-check /opt/py3.12 /opt/py3.13
COPY . /opt/check-tools/tools
ENV PYTHONPATH=/opt/check-tools
ENV MPLBACKEND=Agg
USER cryoopt-check
WORKDIR /opt/cryoopt-check
# Reap orphaned WebEngine helpers after each diagnostic exits.
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/py3.12/bin/python", "-m", "tools.desktop.linux_check"]
