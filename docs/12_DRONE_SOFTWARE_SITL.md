# 12 — Drone-side software and simulation (`rotorforge_sitl/`) — designed

The owner's requirement: anyone must be able to build and fly the design from the
outputs, including the software on the aircraft, with unit tests and simulation. The
engine already generates ArduPilot/Betaflight parameters (10_OUTPUTS). This package
tests those parameters and provides the companion-computer scaffold for the autonomous
platform, all without hardware.

## Components

1. **SITL harness** (`rotorforge_sitl/harness/`): Docker image with ArduPilot SITL
   (Copter) and MAVProxy; a runner that takes a build's generated parameter file, starts
   SITL with the matching frame class (quad X / hexa X), loads the params, arms in GUIDED,
   flies a scripted mission (takeoff, hover 60 s, cruise leg at the build's cruise speed,
   land) and asserts: arming checks pass, hover throttle learned within the expected band,
   battery failsafe triggers at the configured reserve, failsafe action is land (never RTL
   without GPS). Battery, mass and thrust parameters of the SITL model are set from the
   build so the simulated hover throttle is meaningful.
2. **Companion scaffold** (`rotorforge_sitl/companion/`): Python package for the onboard
   computer — MAVLink link (pymavlink/MAVSDK) with heartbeat and GUIDED velocity setpoints;
   a mission state machine for Model 3 (ascend → search → candidate detection → descend
   and confirm → OCR match → land on target), with detection and OCR behind interfaces
   (YOLOv8 and an OCR engine as pluggable backends, mocked in tests); camera interfaces
   (MIPI/USB) abstracted; a Gazebo/SITL camera plugin for simulation.
3. **Fibre AI ground station scaffold** (`rotorforge_sitl/ground_ai/`): consumes the
   fibre ground unit's video, runs the same detector, emits stick commands through the
   input bridge (SBUS/CRSF over USB) — per DECISIONS the aircraft does not change between
   human and AI piloting.
4. **Unit tests**: state machine transitions; setpoint generation bounds (max tilt/speed
   from the build's performance); failsafe behaviour on lost heartbeat; OCR match logic;
   parameter file round trip.

## Checklist
- [ ] SIT-001 Docker image with ArduPilot SITL + MAVProxy; `make sitl` — test: SITL boots and answers heartbeat
- [ ] SIT-002 Runner loads a build's generated params, selects frame class, flies the scripted mission — test: hover throttle within band; failsafe = land
- [ ] SIT-003 SITL battery/mass/thrust parameters set from the build — test: simulated hover throttle within ±15 % of the engine's hover fraction
- [ ] SIT-004 Companion MAVLink link with heartbeat, GUIDED velocity setpoints, lost-link failsafe — tests with SITL
- [ ] SIT-005 Model 3 mission state machine with mocked detector/OCR — unit tests
- [ ] SIT-006 Detector/OCR backend interfaces with a YOLOv8 implementation (optional dependency) — test: mock backend; real backend smoke test when weights present
- [ ] SIT-007 Gazebo camera plugin or image-stream stub for end-to-end simulation — test: frames flow to the detector
- [ ] SIT-008 Fibre AI ground station scaffold with input-bridge output — unit tests on command generation
- [ ] SIT-009 Betaflight configuration validation (CLI diff against a target's resources, CAT-016) — test
- [ ] SIT-010 "Software" section of the build guide references these packages and the tests that must pass before first flight — doc + test that the guide links exist
