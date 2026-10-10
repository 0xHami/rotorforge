# Rotorforge make targets. The SITL targets belong to docs/12 (rotorforge_sitl/).
#
#   make sitl        build the ArduPilot SITL harness image (downloads the prebuilt Copter binary; the only network step)
#   make sitl-test   run the simulator-backed tests (tests_sitl -m sitl); they skip with a reason without Docker or the image
#
# Override the image name or the firmware URL:  make sitl SITL_URL=https://firmware.ardupilot.org/Copter/stable-4.7.1/SITL_x86_64_linux_gnu

PYTHON ?= .venv/bin/python
SITL_IMAGE ?= rotorforge-sitl:latest
SITL_URL ?= https://firmware.ardupilot.org/Copter/stable/SITL_x86_64_linux_gnu

.PHONY: sitl sitl-test sitl-unit

sitl:
	docker build --build-arg ARDUPILOT_SITL_URL=$(SITL_URL) -t $(SITL_IMAGE) rotorforge_sitl/harness

sitl-test:
	ROTORFORGE_SITL_IMAGE=$(SITL_IMAGE) $(PYTHON) -m pytest tests_sitl -m sitl -v -s

sitl-unit:
	$(PYTHON) -m pytest tests_sitl -m "not sitl" -q
