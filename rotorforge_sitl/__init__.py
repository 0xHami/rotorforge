"""Rotorforge drone-side software and simulation (docs/SERVICE.md).

Three scaffolds on top of the engine's generated firmware parameters (10_OUTPUTS):

* ``rotorforge_sitl.harness``   — ArduPilot SITL in Docker; a runner that flies a build's generated
  parameter file through a scripted mission and reports hover throttle, failsafe behaviour and timings.
* ``rotorforge_sitl.companion`` — the onboard computer: MAVLink link with heartbeat and bounded GUIDED
  velocity setpoints, the Model 3 mission state machine, detector/OCR/camera interfaces with mocks.
* ``rotorforge_sitl.ground_ai`` — the fibre AI ground station: detector on the ground video, stick
  commands out through an SBUS/CRSF input bridge.

``rotorforge_sitl.betaflight_check`` validates a generated Betaflight CLI against a target's resources.

Rules: this package may import ``rotorforge_engine``; the engine never imports this package. Nothing
here opens the network; the only network step is the Docker image build (``make sitl``).
"""
from __future__ import annotations

__version__ = "0.1.0"
