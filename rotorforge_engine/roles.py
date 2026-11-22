"""The words for a build's part roles in the engine's own text (refusals, proofs): a role key never reaches a reader."""
from __future__ import annotations

ROLE_LABELS = {"ground_computer": "ground computer", "compute": "onboard computer", "cam_down": "downward camera", "cam_fwd": "forward camera",
               "optical_flow": "optical-flow sensor", "rangefinder": "rangefinder", "input_bridge": "video input bridge", "monitor": "monitor",
               "goggles": "goggles", "pdb": "power distribution board", "fibre_kit": "fibre-optic kit", "receiver": "receiver",
               "vtx": "video transmitter", "camera": "camera", "antenna": "antenna", "radio": "handset", "gps": "GPS", "release": "payload release"}


def role_words(role: str) -> str:
    """The words for a role key (`ROLE_LABELS`), else the key with its underscores as spaces."""
    return ROLE_LABELS.get(role, role.replace("_", " "))


def role_of_words(words: str) -> str:
    """The role key `role_words` writes as `words` (the inverse of `ROLE_LABELS`, else the words with spaces as underscores)."""
    return next((r for r, w in ROLE_LABELS.items() if w == words), words.replace(" ", "_"))
