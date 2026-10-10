"""SIT-008: SBUS / CRSF frame packing round trips and the ground station's stick command generation."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from rotorforge_sitl.companion.camera import Frame, ImageStreamStub
from rotorforge_sitl.companion.perception import Detection, MockDetector, ThresholdDetector
from rotorforge_sitl.ground_ai.input_bridge import (
    CHANNELS,
    CRSF_ADDRESS_FLIGHT_CONTROLLER,
    CRSF_FRAMETYPE_RC_CHANNELS_PACKED,
    SBUS_FLAG_FAILSAFE,
    SBUS_FLAG_FRAME_LOST,
    InputBridge,
    RecordingTransport,
    crc8_dvb_s2,
    pack_crsf_rc,
    pack_sbus,
    ticks_to_us,
    unpack_crsf_rc,
    unpack_sbus,
    us_to_ticks,
)
from rotorforge_sitl.ground_ai.station import GroundStation, StationConfig, StickCommand, station_config_from_build

SAMPLE = [172, 992, 1811, 1000, 1500, 500, 2047, 0, 192, 1792, 1234, 321, 777, 888, 999, 1600]


# --- scale ----------------------------------------------------------------------------------------------------------------------
def test_us_ticks_mapping():
    assert us_to_ticks(1500) == 992 and us_to_ticks(1000) == 192 and us_to_ticks(2000) == 1792
    assert us_to_ticks(988) == 173 and us_to_ticks(2012) == 1811
    assert us_to_ticks(-5000) == 0 and us_to_ticks(9000) == 2047
    assert ticks_to_us(992) == 1500 and ticks_to_us(172) == 987.5 and ticks_to_us(1811) == 2011.875
    for us in (1000, 1250, 1500, 1750, 2000):
        assert abs(ticks_to_us(us_to_ticks(us)) - us) <= 0.4


# --- SBUS -----------------------------------------------------------------------------------------------------------------------------
def test_sbus_round_trip_and_layout():
    frame = pack_sbus(SAMPLE, SBUS_FLAG_FAILSAFE)
    assert len(frame) == 25 and frame[0] == 0x0F and frame[-1] == 0x00 and frame[23] == SBUS_FLAG_FAILSAFE
    channels, flags = unpack_sbus(frame)
    assert channels == SAMPLE and flags == SBUS_FLAG_FAILSAFE
    # bit layout: channel 1 occupies the low 11 bits of bytes 1..2 (LSB first)
    assert (frame[1] | (frame[2] << 8)) & 0x7FF == SAMPLE[0]


def test_sbus_rejects_malformed_frames():
    good = pack_sbus(SAMPLE)
    with pytest.raises(ValueError):
        unpack_sbus(good[:-1])
    with pytest.raises(ValueError):
        unpack_sbus(b"\x00" + good[1:])
    with pytest.raises(ValueError):
        unpack_sbus(good[:-1] + b"\x01")
    with pytest.raises(ValueError):
        pack_sbus(SAMPLE[:15])
    with pytest.raises(ValueError):
        pack_sbus([2048] + SAMPLE[1:])
    with pytest.raises(ValueError):
        pack_sbus(SAMPLE, flags=0x10)


# --- CRSF -----------------------------------------------------------------------------------------------------------------------------
def test_crc8_dvb_s2_check_value():
    assert crc8_dvb_s2(b"123456789") == 0xBC  # CRC-8/DVB-S2 catalogue check value
    assert crc8_dvb_s2(b"") == 0


def test_crsf_round_trip_and_layout():
    frame = pack_crsf_rc(SAMPLE)
    assert len(frame) == 26 and frame[0] == CRSF_ADDRESS_FLIGHT_CONTROLLER and frame[1] == 24 and frame[2] == CRSF_FRAMETYPE_RC_CHANNELS_PACKED
    assert frame[-1] == crc8_dvb_s2(frame[2:-1])
    assert unpack_crsf_rc(frame) == SAMPLE


def test_crsf_rejects_bad_crc_length_and_type():
    frame = bytearray(pack_crsf_rc(SAMPLE))
    frame[5] ^= 0x01
    with pytest.raises(ValueError, match="CRC"):
        unpack_crsf_rc(bytes(frame))
    with pytest.raises(ValueError):
        unpack_crsf_rc(pack_crsf_rc(SAMPLE)[:-2])
    other = bytearray(pack_crsf_rc(SAMPLE))
    other[2] = 0x08
    other[-1] = crc8_dvb_s2(bytes(other[2:-1]))
    with pytest.raises(ValueError, match="RC_CHANNELS_PACKED"):
        unpack_crsf_rc(bytes(other))


# --- bridge ----------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("protocol", ["sbus", "crsf"])
def test_bridge_pads_channels_and_round_trips(protocol):
    rec = RecordingTransport()
    bridge = InputBridge(rec, protocol=protocol)
    data = bridge.send([1500, 1600, 1200, 1400, 2000])
    assert rec.frames == [data] and bridge.frames_sent == 1
    ticks = unpack_sbus(data)[0] if protocol == "sbus" else unpack_crsf_rc(data)
    assert len(ticks) == CHANNELS
    assert [round(ticks_to_us(t)) for t in ticks[:5]] == [1500, 1600, 1200, 1400, 2000]
    assert all(round(ticks_to_us(t)) == 1500 for t in ticks[5:])
    only_two = unpack_sbus(bridge.send([1500, 1500]))[0] if protocol == "sbus" else unpack_crsf_rc(bridge.send([1500, 1500]))
    assert round(ticks_to_us(only_two[2])) == 1000  # throttle defaults low, not mid


def test_sbus_failsafe_flags_are_set_by_the_bridge():
    bridge = InputBridge(RecordingTransport(), protocol="sbus")
    _, flags = unpack_sbus(bridge.send([1500] * 4, failsafe=True))
    assert flags & SBUS_FLAG_FAILSAFE and flags & SBUS_FLAG_FRAME_LOST
    with pytest.raises(ValueError):
        InputBridge(RecordingTransport(), protocol="ppm")


# --- station --------------------------------------------------------------------------------------------------------------------------------------
def test_stick_command_channel_mapping():
    cmd = StickCommand(roll=0.5, pitch=-1.0, throttle=0.25, yaw=0.0, aux_us=(1000,))
    assert cmd.to_channels_us() == [1750, 1000, 1250, 1500, 1000]
    assert StickCommand(roll=3.0, throttle=2.0).to_channels_us()[:3] == [2000, 1500, 2000]


def test_station_config_from_build_limits_stick_by_tilt(fibre_hexa, hexa_params):
    build, _ = fibre_hexa
    cfg = station_config_from_build(build, hexa_params)
    assert cfg.max_stick == pytest.approx(1.0) and "ANGLE_MAX" in cfg.origin["max_stick"]  # tilt bound 30 deg = full stick at ANGLE_MAX 30
    weak = SimpleNamespace(performance=SimpleNamespace(cruise_speed_kmh=30.0, climb_rate_ms=2.0, twr_derated=1.1))
    cfg_weak = station_config_from_build(weak)
    assert 0.8 < cfg_weak.max_stick < 0.85  # acos(1/1.1) = 24.6 deg of 30


def test_station_steers_towards_the_target_and_clamps():
    rec = RecordingTransport()
    bridge = InputBridge(rec, protocol="crsf")
    right = Detection("target", 0.9, (0.8, 0.45, 0.9, 0.55))
    ahead = Detection("target", 0.9, (0.45, 0.05, 0.55, 0.15))
    det = MockDetector([[right], [ahead], [], [Detection("car", 0.9, (0.1, 0.1, 0.2, 0.2))]])
    st = GroundStation(det, bridge, StationConfig(max_stick=0.4, gain_per_m=1.0))
    frame = Frame(np.zeros((240, 320), dtype=np.uint8), 0.0, 0)
    c1 = st.step(frame, 10.0, 0.0)
    assert c1.roll == pytest.approx(0.4) and abs(c1.pitch) < 1e-6 and c1.throttle == 0.5 and not c1.landing  # clamped to max_stick
    c2 = st.step(frame, 10.0, 0.1)
    assert c2.pitch > 0 and abs(c2.roll) < 1e-6
    c3 = st.step(frame, 10.0, 0.2)
    assert c3.roll == 0 and c3.pitch == 0  # nothing seen -> neutral
    c4 = st.step(frame, 10.0, 0.3)
    assert c4.roll == 0 and c4.pitch == 0  # wrong label -> neutral
    assert bridge.frames_sent == 4 and all(len(f) == 26 for f in rec.frames)
    chans = unpack_crsf_rc(rec.frames[0])
    assert round(ticks_to_us(chans[0])) == 1700 and round(ticks_to_us(chans[2])) == 1500  # roll +0.4, throttle mid


def test_station_without_altitude_uses_normalised_gain():
    st = GroundStation(MockDetector([[Detection("target", 0.9, (0.6, 0.6, 0.7, 0.7))]]), InputBridge(RecordingTransport()), StationConfig(max_stick=1.0, gain_per_norm=2.0))
    cmd = st.step(Frame(np.zeros((24, 32), dtype=np.uint8), 0.0, 0), None, 0.0)
    assert cmd.roll == pytest.approx(0.3) and cmd.pitch == pytest.approx(-0.3)  # right and behind


def test_station_lost_video_goes_neutral_then_lands():
    rec = RecordingTransport()
    bridge = InputBridge(rec, protocol="sbus")
    det = MockDetector([[Detection("target", 0.9, (0.8, 0.45, 0.9, 0.55))]])
    st = GroundStation(det, bridge, StationConfig(max_stick=1.0, video_timeout_s=1.0, video_lost_land_s=5.0, mode_channel_us=(1000, 2000)))
    frame = Frame(np.zeros((240, 320), dtype=np.uint8), 0.0, 0)
    assert st.step(frame, 10.0, 0.0).roll > 0
    held = st.step(None, 10.0, 0.5)  # brief gap: keep the last command
    assert held.roll > 0 and not held.landing
    neutral = st.step(None, 10.0, 2.0)
    assert neutral.roll == 0 and neutral.pitch == 0 and neutral.aux_us == (1000,) and not neutral.landing
    land = st.step(None, 10.0, 6.0)
    assert land.landing and land.aux_us == (2000,)
    _, flags = unpack_sbus(rec.frames[-1])
    assert flags & SBUS_FLAG_FAILSAFE
    _, flags_ok = unpack_sbus(rec.frames[0])
    assert flags_ok == 0


def test_station_on_synthetic_video_centres_the_target():
    """Ground AI on the stub video: with the sticks integrated as a crude vehicle, the offset shrinks."""
    state = {"x": 2.0, "y": 1.5, "alt": 8.0}
    stub = ImageStreamStub(lambda: (state["x"], state["y"], state["alt"]))
    st = GroundStation(ThresholdDetector(), InputBridge(RecordingTransport(), protocol="crsf"), StationConfig(max_stick=0.5, gain_per_m=0.3), camera=stub.camera)
    for i in range(200):
        cmd = st.step(stub.read(), state["alt"], i * 0.1)
        state["x"] += cmd.pitch * 1.0 * 0.1  # forward stick moves forward
        state["y"] += cmd.roll * 1.0 * 0.1
    assert abs(state["x"]) < 0.2 and abs(state["y"]) < 0.2, state
