FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=25 update && apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=25 install -q -y --no-install-recommends xvfb xauth libgtk-3-0 libnss3 libxss1 libasound2 libxkbfile1 libgbm1 libsecret-1-0 libxrandr2 libxshmfence1 libx11-xcb1 libdrm2 libxkbcommon0 libatspi2.0-0 libcurl4 libglib2.0-0 libglu1-mesa fonts-dejavu-core python3-minimal ca-certificates dbus-x11 scrot fonts-liberation xdotool && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 11012 --shell /bin/bash bench
USER bench
WORKDIR /home/bench
