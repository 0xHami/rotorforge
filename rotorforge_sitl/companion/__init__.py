"""Companion-computer scaffold for the autonomous platform (docs/SERVICE.md component 2).

* ``link``       — MAVLink link (pymavlink) with heartbeat, GUIDED velocity setpoints bounded by the
                   build's limits, lost-link failsafe; ``FakeLink`` for tests.
* ``mission``    — Model 3 mission state machine (ascend, search, candidate, descend-confirm, OCR match,
                   land on target; abort/land-safe on lost link or low battery).
* ``perception`` — detector and OCR interfaces, mocks, text matching, a lazy YOLOv8 backend.
* ``camera``     — frame source interface and a synthetic image-stream stub for end-to-end simulation.
"""
