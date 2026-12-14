"""Per-room pause: while pause_flag is on the room behaves exactly as the house's Off mode.

Clement, 14 Dec 2026: in mild weather a room cools on its own, so a missed ON looks like the AC
working and the next OFF press turns a stopped AC on. Study, dining room and nursery are paused on
mild days (a separate HA automation decides); master bedroom and living room keep cooling.
"""
from homeassistant.setup import async_setup_component
from conftest import expand, INPUTS

BLUEPRINT = "hvac_recovering_thermostat.yaml"
PAUSE = "input_boolean.pause"
ZIGBEE = INPUTS | {"command_transport": "zha_click", "fingerbot_mode": "select.fingerbot_mode"}
PAUSED = ZIGBEE | {"pause_flag": PAUSE}


async def install(rig, belief="off", paused=True, target=21, inputs=PAUSED):
    rig.hass.states.async_set(PAUSE, "on" if paused else "off", {})
    await rig.call("input_number", "set_value", {"entity_id": "input_number.target", "value": target})
    await rig.set("select.fingerbot_mode", "CLICK")
    config = expand(BLUEPRINT, inputs) | {"id": "test_0", "alias": "Test 0"}
    assert await async_setup_component(rig.hass, "automation", {"automation": [config]})
    await rig.hass.async_start()
    await rig.settle()
    await rig.trust(belief)


async def report(rig, *temperatures, step=300):
    for value in temperatures:
        await rig.advance(step)
        await rig.set("sensor.temperature", value)
        await rig.tick()


def belief(rig):
    return rig.hass.states.get("input_boolean.cooling").state


async def test_a_paused_room_never_presses_on(rig):
    await install(rig, "off")
    await report(rig, 23.0, 24.0, 25.0)                   # well above 21 + 0.4
    assert rig.presses == [] and belief(rig) == "off"


async def test_natural_cooling_while_paused_does_not_flip_the_estimate(rig):
    """The 12 Dec failure: a cool room looked like the AC working."""
    await install(rig, "off", target=22)
    await report(rig, 22.0, 21.4, 20.8, 20.2, 19.6, 19.0)
    assert belief(rig) == "off" and rig.presses == []


async def test_unpausing_resumes_normal_control(rig):
    await install(rig, "off")
    await report(rig, 23.0)
    assert rig.presses == []
    rig.hass.states.async_set(PAUSE, "off", {})
    await rig.settle()
    await report(rig, 23.1, 23.2)                         # re-baselined, then normal ON rule
    assert len(rig.presses) == 1


async def test_unwired_and_unpaused_rooms_are_unchanged(rig):
    await install(rig, "off", paused=False)
    await rig.set("sensor.temperature", 22.0)
    await rig.tick()
    assert len(rig.presses) == 1                          # 22 > 21.4: ON, as without the input


async def test_unwired_instance_ignores_a_pause_entity(rig):
    await install(rig, "off", paused=True, inputs=ZIGBEE)  # flag on, but not wired to this room
    await rig.set("sensor.temperature", 22.0)
    await rig.tick()
    assert len(rig.presses) == 1


async def test_a_paused_room_believed_on_presses_nothing(rig):
    """Documented: pause only while believed off (the deciding automation checks it)."""
    await install(rig, "on")
    await report(rig, 19.0, 18.5)                         # below target: would be OFF in Cooling
    assert rig.presses == []


async def test_pause_and_unpause_both_rebaseline_the_journal(rig):
    await install(rig, "off", paused=False)
    await report(rig, 21.2)
    assert "m" not in rig.record and rig.presses == []
    rig.hass.states.async_set(PAUSE, "on", {})
    await report(rig, 20.6)
    assert rig.record["m"] == "Off" and rig.record["t"] == 20.6
    await report(rig, 19.4, 19.0)                         # natural cooling while paused: not evidence
    assert rig.record["t"] == 20.6 and belief(rig) == "off"
    rig.hass.states.async_set(PAUSE, "off", {})
    await report(rig, 21.0)
    assert rig.record["m"] == "Cooling" and rig.record["t"] == 21.0
    assert rig.presses == [] and belief(rig) == "off"


async def test_pause_also_holds_a_heating_room(rig):
    await rig.call("input_select", "set_options",
                   {"entity_id": "input_select.mode", "options": ["Cooling", "Heating", "Off"]})
    await rig.call("input_select", "select_option", {"entity_id": "input_select.mode", "option": "Heating"})
    await install(rig, "off", target=23)
    await report(rig, 21.5, 21.0)                         # well below the heating ON line (22.6)
    assert rig.presses == []
    rig.hass.states.async_set(PAUSE, "off", {})
    await report(rig, 21.0)
    assert len(rig.presses) == 1 and rig.record["m"] == "Heating"


async def test_unpaused_room_believed_on_turns_off_normally(rig):
    await install(rig, "on")
    await report(rig, 19.0)
    assert rig.presses == []
    rig.hass.states.async_set(PAUSE, "off", {})
    await report(rig, 19.0, 19.0)
    assert len(rig.presses) == 1 and rig.record["expected"] == "off"
