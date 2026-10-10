# Rotorforge SITL harness image (docs/12, SIT-001).
#
# ArduPilot Copter SITL from the project's prebuilt Linux x86_64 binary, plus MAVProxy and
# pymavlink for a human at the console. The Rotorforge runner (rotorforge_sitl.harness.runner)
# talks to SITL from the host over MAVLink/TCP; MAVProxy is here for interactive use only.
#
# Build:   make sitl                      (= docker build -t rotorforge-sitl:latest rotorforge_sitl/harness)
# Flags:   docker run --rm rotorforge-sitl:latest --help
# Fly:     python -m rotorforge_sitl.harness --params build.parm --frame quad --frame-json frame.json
# Console: docker run --rm -it --network host --entrypoint mavproxy.py rotorforge-sitl:latest --master tcp:127.0.0.1:5760
#
# The only network access in the whole SITL test chain happens here, at image build time
# (apt, the binary download and pip). The binary's version files are kept next to it so a
# report can state which ArduPilot the numbers came from.
FROM ubuntu:24.04

ARG ARDUPILOT_SITL_URL=https://firmware.ardupilot.org/Copter/stable/SITL_x86_64_linux_gnu
ARG PYMAVLINK_VERSION=2.4.50
ARG MAVPROXY_VERSION=1.8.75

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl python3 python3-venv libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

# The simulator binary and its provenance (firmware-version.txt / git-version.txt sit next to it upstream).
RUN mkdir -p /opt/ardupilot \
    && curl -fsSL -o /opt/ardupilot/arducopter "${ARDUPILOT_SITL_URL}/arducopter" \
    && curl -fsSL -o /opt/ardupilot/firmware-version.txt "${ARDUPILOT_SITL_URL}/firmware-version.txt" \
    && curl -fsSL -o /opt/ardupilot/git-version.txt "${ARDUPILOT_SITL_URL}/git-version.txt" \
    && echo "${ARDUPILOT_SITL_URL}" > /opt/ardupilot/source-url.txt \
    && chmod 0755 /opt/ardupilot/arducopter \
    && /opt/ardupilot/arducopter --help > /dev/null

# MAVProxy + pymavlink in their own venv (Ubuntu 24.04 python is externally managed).
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir "pymavlink==${PYMAVLINK_VERSION}" "MAVProxy==${MAVPROXY_VERSION}"
ENV PATH="/opt/venv/bin:/opt/ardupilot:${PATH}"

# ArduPilot's own SITL default parameter files; every Rotorforge parameter file is loaded on top of them.
COPY params/copter.parm params/copter-hexa.parm /opt/ardupilot/params/

# /work is bind-mounted by the runner: the build's .parm, the frame JSON, and SITL's eeprom.bin and logs.
WORKDIR /work
EXPOSE 5760
ENTRYPOINT ["/opt/ardupilot/arducopter"]
CMD ["--help"]
