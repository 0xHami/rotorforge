# 12 — Drone-side software and simulation (`rotorforge_sitl/`) — built (09–13 round, 2026-10-10)

The owner's requirement: anyone must be able to build and fly the design from the outputs,
including the software on the aircraft, with unit tests and simulation. The engine generates
ArduPilot, PX4 and Betaflight parameters (10_OUTPUTS). This package tests those parameters
against a real ArduPilot simulator and provides the companion-computer scaffold for the
autonomous platform and the ground-station scaffold for the fibre AI platform, all without
hardware. Built by a delegated build in the 09–13 round; every number below was measured.

## Components (as built)

```
rotorforge_sitl/
  harness/Dockerfile          ubuntu:24.04 + the prebuilt ArduCopter SITL binary (firmware.ardupilot.org, Copter 4.7.1, version files kept)
                              + MAVProxy 1.8.75 + pymavlink; ArduPilot's SITL default parameter files saved verbatim (GPL-3 note)
  harness/runner.py           write_param_file / read_param_file, frame_class_for, sitl_model_name, frame_json_from_build -> FrameJson,
                              sitl_overlay (recorded, reasoned parameter overlay), battery_scale_for, start_sitl -> SitlProcess (pause/unpause/stop),
                              MissionPlan, run_mission -> SitlReport (arming, EKF readiness, hover throttle learned, cruise leg, failsafe mode seen)
  harness/__main__.py         python -m rotorforge_sitl.harness --params FILE --frame quad|hexa [--frame-json FILE] [--request JSON] [--speedup N]
                              [--hover S] [--cruise S] [--battery-minutes M]; JSON report on stdout
  companion/link.py           Limits.from_build (speed from cruise, climb, descent, tilt from acos(1/twr_derated) capped by ANGLE_MAX), Setpoint,
                              bound_setpoint, Telemetry, MavlinkLink (pymavlink; heartbeat and receiver threads; GUIDED, arm, takeoff, velocity
                              setpoints, params, RC override; lost link -> LAND), FakeLink for tests
  companion/mission.py        MissionController: IDLE -> ASCEND -> SEARCH -> CANDIDATE -> DESCEND_CONFIRM -> OCR_MATCH -> LAND_ON_TARGET -> DONE;
                              LAND_SAFE / ABORT on lost link, battery at reserve, search timeout
  companion/perception.py     Detection, OcrResult, Detector and OCR protocols, MockDetector, MockOCR, ThresholdDetector (numpy),
                              YoloDetector (lazy `ultralytics`), normalise_text / edit_distance / text_matches
  companion/camera.py         Frame, FrameSource, CameraModel (pinhole, nadir), ImageStreamStub (synthetic target), OpenCvFrameSource (lazy cv2)
  ground_ai/station.py        StickCommand, StationConfig, station_config_from_build, GroundStation (detector -> sticks -> bridge; lost video -> neutral -> LAND)
  ground_ai/input_bridge.py   SBUS 25-byte pack/unpack, CRSF RC_CHANNELS_PACKED + CRC8 DVB-S2, microseconds <-> ticks, InputBridge,
                              RecordingTransport, SerialTransport (lazy pyserial)
  betaflight_check.py         parse_cli, validate_betaflight_cli(cli_lines, target_config_text, esc_channels=None) -> findings, has_errors, summarise
Makefile                      sitl (build the image: the only network step), sitl-test (pytest tests_sitl -m sitl), sitl-unit
tests_sitl/                   conftest (engine and build fixtures; `sitl` marker, skipped without Docker or the image; ROTORFORGE_SKIP_SITL),
                              test_params (13), test_link (10), test_state_machine (12), test_perception (8), test_input_bridge (15),
                              test_betaflight_check (9) — unit, always; test_sitl_integration (8) — against the simulator
```

Dependencies: pymavlink only (the `sitl` extra). `ultralytics`, `opencv-python` and `pyserial` are lazy optionals the
code reports as unavailable. The engine never imports this package; it imports the engine's firmware output and the
Betaflight target parser.

## What the simulator run showed (2026-10-10, `make sitl-test`: 8 passed in 56 s)

| | Autonomous Model 3 quad (flow-only, no GPS) | Fibre cargo hexa (`hexax`) |
|---|---|---|
| Image, heartbeat | ArduCopter 4.7.1; container up 0.4 s; first heartbeat 0.02–0.10 s; "Loaded model params from frame.json"; FRAME_CLASS, BATT_FS_LOW_ACT = 1 and MOT_THST_HOVER read back equal to the generated file | same |
| Readiness and arming | EKF ready at sim 23.6 s (flags 39); armed in ALT_HOLD; stick climb to 4.5 m; EKF flags 367; GUIDED accepted at 4.8 m | ready at sim 41.6 s (flags 831); GUIDED + NAV_TAKEOFF to 9.7 m |
| Hover 60 s | learned **MOT_THST_HOVER 0.304 vs the engine's seed 0.28 (+8.7 %)**; throttle mean 0.294; current 24.9 A (engine 26.4 A) | learned **0.349 vs seed 0.32 (+8.9 %)**; mean 0.335; current 44.4 A (engine 47.5 A) |
| Cruise leg | max 11.3 m/s against a 16.7 m/s target: the autopilot's flow-navigation limit (10.7 m/s at 7.2 m height) | 9.9 m/s on a 9.7 m/s target |
| Battery failsafe | **mode LAND** at sim 182 s ("Battery 1 is low 20.65 V", BATT_LOW_VOLT 21 V, 23 % remaining); never RTL; landed and disarmed | **LAND** at sim 202 s (41.30 V at BATT_LOW_VOLT 42 V, 23 %); landed, disarmed |
| Companion link (SIT-004) | north velocity 2.99–3.01 m/s on a 3 m/s setpoint; a 100 m/s request leaves clamped to the build's limit; `docker pause` → lost link detected after 1.95–1.99 s (limit 2.0 s), LAND queued; after unpause the autopilot is in LAND | |

Wall time per mission run 18–24 s at speedup 10.

## Facts learned in the simulator (each verified in ArduPilot's source or observed)

1. **SITL model names:** the engine's `FRAME_TYPE 1` is the X layout; SITL's `quad` / `hexa` are plus layouts, so the runner uses `x` / `hexax`.
2. **The frame JSON path must be relative** to SITL's working directory; an absolute path fails to load (ArduPilot's own model file failed the same way).
3. **A GPS-less build cannot arm in GUIDED on the ground** ("Need Position Estimate"). The harness follows ArduPilot's optical-flow procedure: arm in ALT_HOLD, climb on the throttle through RC override (allowed only from the GCS system id, so the harness identifies as the GCS), wait for the EKF's relative position (flags 367 appear once airborne), then GUIDED.
4. **Flow-navigation height ceiling:** EKF3 limits height to 0.7 × `RNGFND1_MAX` − 1 m (observed exactly: 3.9 m with ArduPilot's 7 m default, 7.4 m with a 12 m lidar). The engine now emits `RNGFND1_MAX` and `RNGFND1_MIN` from the chosen rangefinder's range (OUT-021/`ardupilot_params(build, req, cat)`), and the guide's software section states the ceiling.
5. **Flow-navigation speed ceiling:** EKF3 limits ground speed to (`EK3_FLOW_MAX` − 1 rad/s) × height, 10.7 m/s at 7.2 m. **The autonomous reference build's 60 km/h cruise is not reachable under flow-only navigation**; it needs a rangefinder of about 17 m (height 11 m) or a GPS or visual-odometry velocity source. The guide says so for every autonomous build whose cruise exceeds the limit; the engine check that would refuse or flag it is a candidate for the next engine round (docs/16).
6. **SITL's battery model trips the voltage reserve first** (`BATT_LOW_VOLT` 3.5 V/cell at about 23 % remaining) before the mAh reserve; the report states which tripped. The harness scales the pack (`BATT_CAPACITY`, `BATT_LOW_MAH`, `BATT_CRT_MAH` together, reserve fraction unchanged) so the failsafe trips within about three simulated minutes; `--battery-minutes` or scale 1 for the full pack.
7. **The hover-throttle comparison is a consistency check,** not an independent thrust validation: SITL's frame model is parametric (`hoverThrOut` = 1 / published thrust-to-weight = the engine's seed when the derate is 0.7), so the +8.7 % / +8.9 % say the generated set (expo, spin, PWM range, voltage compensation, pack voltage, mass, hover power) is self-consistent with the build's thrust model.
8. **Other recorded overlay keys:** `FLOW_TYPE 10` + `SIM_FLOW_ENABLE 1` + `SIM_TERRAIN 0`, `RNGFND1_TYPE 100` (the SITL rangefinder; 4.7 parameter names), `WPNAV_SPEED` from the cruise speed (now also emitted by the engine), the readiness wait on the pre-arm bit and the EKF position flags, and arming followed by take-off at once (`DISARM_DELAY` 10 s).
9. `FS_GCS_ENABLE` was 0 in the generated set: with the companion as the GCS, the autopilot had no link-loss failsafe of its own while the companion was down. The engine now emits `FS_GCS_ENABLE 5` (land) for onboard-autonomy builds; the companion-side LAND remains for the case where the companion is up and the link is not. **The simulator caught the consequence at once:** at speed-up 10 the harness's wall-clock heartbeat looks like one every 10 simulated seconds and the autopilot landed on a "GCS Failsafe" 41 s into the first run. The harness now scales `FS_GCS_TIMEOUT` by the speed-up (a recorded overlay; unchanged on the aircraft) and takes `RNGFND1_MAX` from the generated set when it carries one.

## Checklist
- [x] SIT-001 Docker image with ArduPilot SITL (prebuilt Copter 4.7.1) + MAVProxy 1.8.75; `make sitl` — test: tests_sitl/test_sitl_integration.py::test_sitl_boots_and_answers_heartbeat (heartbeat under 0.1 s, frame JSON loaded, parameters read back)
- [x] SIT-002 Runner loads the generated parameters, selects the frame class (quad X → SITL `x`, hexa X → `hexax`), flies take-off / hover 60 s / cruise out-and-back / battery failsafe — tests: test_sitl_integration.py::test_autonomous_mission_arms_flies_and_lands_on_battery_failsafe, ::test_hexa_mission_arms_flies_and_lands_on_battery_failsafe, ::test_battery_failsafe_trips_at_the_configured_reserve, ::test_cruise_leg_reaches_the_build_speed_or_the_autopilots_flow_limit; unit: tests_sitl/test_params.py (parameter round trip, frame class, overlay, battery scale)
- [x] SIT-003 SITL frame JSON from the build (mass, diagonal, disc area, hover power and voltage, pack capacity, `hoverThrOut` = 1 / published thrust-to-weight; expo, PWM and spin from the file) — tests: test_params.py::test_frame_json_from_autonomous_build, ::test_frame_json_from_hexa_build; test_sitl_integration.py::test_hover_throttle_within_band_of_the_engine_seed (+8.7 % quad, +8.9 % hexa against the ±15 % band)
- [x] SIT-004 Companion MAVLink link (pymavlink; heartbeat thread; GUIDED velocity setpoints bounded by `Limits.from_build`; lost link → LAND) — unit: tests_sitl/test_link.py; SITL: test_sitl_integration.py::test_companion_link_against_sitl (`docker pause` → failsafe in 2 s → LAND)
- [x] SIT-005 Model 3 mission state machine with mocked detector and OCR — tests_sitl/test_state_machine.py (12 tests: happy path, candidate lost, OCR mismatch, lost link, battery reserve, search timeout, bounded setpoints, OCR match rule)
- [x] SIT-006 Detector and OCR interfaces with mocks, a numpy threshold detector and a lazy YOLOv8 backend — tests_sitl/test_perception.py (::test_yolo_backend_reports_why_it_is_unavailable; ::test_yolo_backend_smoke_on_a_synthetic_frame runs when `ROTORFORGE_YOLO_WEIGHTS` points at weights)
- [x] SIT-007 Image-stream stub and pinhole camera model for end-to-end simulation (instead of a Gazebo plugin; the doc allowed either) — test_perception.py::test_frames_flow_from_stream_to_detector_to_mission_and_close_the_loop
- [x] SIT-008 Fibre AI ground station with the SBUS/CRSF input bridge — tests_sitl/test_input_bridge.py (15 tests: SBUS and CRSF round trips, the CRC8 DVB-S2 check value, stick generation and clamping from the build, lost video → LAND)
- [x] SIT-009 Betaflight configuration validation against a target's resources — tests_sitl/test_betaflight_check.py (9 tests on the saved MATEKH743, KAKUTEH7 and SPEEDYBEEF405V4 configs)
- [x] SIT-010 "Software and simulation" section of the build guide: the packages, the simulator run, the tests that must pass before the first flight, and for optical-flow autonomy the autopilot's height and speed ceilings against the build's cruise speed — tests: tests/test_outputs_round.py::test_guide_software_section_names_the_packages_and_tests, ::test_ardupilot_params_carry_the_rangefinder_range_speed_and_lean_limits; tests/test_guide.py (nine sections)

Follow-ups recorded in docs/16 (M7): the companion's `MissionController.start()` uses GUIDED, arm, take-off, which a GPS-less aircraft refuses on the ground; the real aircraft needs the ALT_HOLD-then-GUIDED take-off the harness implements. The engine should flag an autonomous cruise speed above the flow-navigation limit (candidate ENG-139).
