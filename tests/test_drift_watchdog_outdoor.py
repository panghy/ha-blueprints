"""Outdoor gate on the drift watchdog's forward (stuck-on) branch.

Clement, 30 Nov 2026: in cool weather a room rests below its setpoint on its own, which looks
like a stuck-on AC (master bedroom 19-21°C under the 26.5 standby; alerts on 25-30 Nov 2026 all
at 19-22.4°C outside). Wired, Cooling forward alerts need outdoor >= 24, Heating forward alerts
need outdoor <= heating_max_outdoor (default 25). Unwired: unchanged. Unreadable: closed for 30
min (brief reloads), open after that. The reverse branch is never gated.
"""
import pytest

from test_drift_watchdog_heating import check, watchdog

OUT = "sensor.outdoor"


async def run(rig, mode, belief, temp, outdoor, **kw):
    if outdoor is not None:
        await rig.set(OUT, outdoor)
        kw.setdefault("outdoor_sensor", OUT)
    calls = await watchdog(rig, mode, belief, temp, **kw)
    await check(rig)
    return calls


@pytest.mark.parametrize("outdoor, alerts", [
    ("20.9", False),       # 30 Nov 08:35 study alert: 20.9 outside
    ("23.9", False),
    ("24.0", True),
    ("28.5", True),        # a summer day
    ("unavailable", True), # unreadable since before the 46-min run-up: stale -> open
    ("unknown", True),
])
async def test_cooling_stuck_on_needs_a_warm_day(rig, outdoor, alerts):
    calls = await run(rig, "Cooling", "off", 20.5, outdoor)
    assert bool(calls) == alerts


async def test_unwired_is_unchanged(rig):
    calls = await run(rig, "Cooling", "off", 20.5, None)
    assert calls


async def test_custom_cooling_threshold(rig):
    calls = await run(rig, "Cooling", "off", 20.5, "22.5", cooling_min_outdoor=22.0)
    assert calls


@pytest.mark.parametrize("outdoor, alerts", [("12.0", True), ("22.0", True), ("25.0", True), ("25.5", False)])
async def test_heating_default_threshold_is_effectively_off(rig, outdoor, alerts):
    calls = await run(rig, "Heating", "off", 26.5, outdoor)
    assert bool(calls) == alerts


@pytest.mark.parametrize("outdoor, alerts", [("18.0", True), ("18.5", False)])
async def test_custom_heating_threshold(rig, outdoor, alerts):
    calls = await run(rig, "Heating", "off", 26.5, outdoor, heating_max_outdoor=18.0)
    assert bool(calls) == alerts


async def test_a_brief_sensor_reload_keeps_the_gate_closed_then_a_dead_sensor_opens_it(rig):
    """Review of #31: sensor.outdoor_temperature went unknown for 10 min four times in 20-30 Nov."""
    calls = await run(rig, "Cooling", "off", 20.5, "20.9")
    assert not calls
    await rig.set(OUT, "unknown")
    await rig.advance(10 * 60)
    await check(rig)
    assert not calls                                     # a 10-min reload: still closed
    await rig.advance(21 * 60)
    await check(rig)
    assert calls                                         # unreadable 31 min: open again


async def test_a_padded_entity_id_is_trimmed(rig):
    calls = await run(rig, "Cooling", "off", 20.5, "20.9", outdoor_sensor=" sensor.outdoor ")
    assert not calls


@pytest.mark.parametrize("mode, temp, outdoor", [("Cooling", 23.5, "15.0"), ("Heating", 20.5, "26.0")])
async def test_reverse_branch_is_never_gated(rig, mode, temp, outdoor):
    """Believed ON but the room isn't moving: a cool (or warm) day doesn't explain that."""
    toggle = temp
    calls = await run(rig, mode, "on", temp, outdoor, toggle=toggle)
    assert calls
