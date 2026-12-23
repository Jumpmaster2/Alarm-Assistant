"""One-time automatic arming skip and mobile warning lifecycle."""

from datetime import timedelta

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.alarm_assistant.const import EVENT_LOGBOOK

from .conftest import HOME, MOTION, WIFI_A, WIFI_B, advance, make_entry, set_state, setup_entry

WARNING = "binary_sensor.alarm_assistant_automatic_arming_warning"


async def start_warning(hass, freezer, **options):
    mobile = async_mock_service(hass, "notify", "mobile_app_a")
    second = async_mock_service(hass, "notify", "mobile_app_b")
    entry = make_entry(
        wifi_sensors=[WIFI_A, WIFI_B],
        home_networks=[HOME],
        notify_services=["notify.mobile_app_a", "mobile_app_b", "notify.phone"],
        **options,
    )
    await setup_entry(hass, entry)
    await set_state(hass, WIFI_A, "Mobile")
    await set_state(hass, WIFI_B, "Mobile")
    await advance(hass, freezer, 150)
    assert entry.runtime_data.prewarn_until is not None
    return entry, mobile, second


async def tap(hass, action):
    hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await hass.async_block_till_done(wait_background_tasks=True)


def action(calls):
    return [
        c.data["data"]["actions"][0]["action"] for c in calls if "actions" in c.data.get("data", {})
    ][-1]


async def test_skip_and_return(hass, base_states, calls, freezer):
    logs = []
    hass.bus.async_listen(EVENT_LOGBOOK, lambda event: logs.append(event.data["message"]))
    entry, mobile, second = await start_warning(hass, freezer)
    engine = entry.runtime_data
    button = action(mobile)
    assert entry.entry_id in button
    assert action(second) == button
    assert mobile[0].data["data"]["actions"][0]["title"] == "Not this time"
    assert "data" not in calls["notify"][0].data
    await tap(hass, "foreign_action")
    assert engine.prewarn_until is not None
    await tap(hass, button)
    assert "Automatic arming skipped this time" in logs
    assert engine.auto_arm_skipped and engine.auto_arm_enabled
    assert engine.prewarn_until is None
    assert "prewarn" not in engine._timers
    assert "auto_arm_check" not in engine._timers
    assert hass.states.get(WARNING).attributes["skipped"] is True
    assert engine.diagnostics()["auto_arm"]["skipped"] is True
    assert mobile[-2].data == {
        "message": "clear_notification",
        "data": {"tag": mobile[0].data["data"]["tag"]},
    }
    assert mobile[-1].data["title"] == "Alarm stays disarmed"
    assert "data" not in mobile[-1].data
    assert not any(c.data["message"] == "clear_notification" for c in calls["notify"])
    count = len(mobile)
    await tap(hass, button)
    assert len(mobile) == count
    await engine.async_set_kids(True)
    await engine.async_set_kids(False)
    engine.disarm()
    await set_state(hass, WIFI_A, "unknown")
    await set_state(hass, WIFI_B, "unavailable")
    assert engine.auto_arm_skipped
    await advance(hass, freezer, 900)
    assert engine.state == "disarmed"
    assert "auto_arm_check" not in engine._timers
    await set_state(hass, WIFI_A, HOME)
    assert not engine.auto_arm_skipped
    await set_state(hass, WIFI_A, "Mobile")
    await set_state(hass, WIFI_B, "Mobile")
    await advance(hass, freezer, 150)
    assert engine.prewarn_until is not None
    assert action(mobile) != button


async def test_old_token_during_new_warning(hass, base_states, calls, freezer):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    old = action(mobile)
    tag = mobile[0].data["data"]["tag"]
    await set_state(hass, WIFI_A, HOME)
    assert engine.prewarn_until is None
    await set_state(hass, WIFI_A, "Mobile")
    await advance(hass, freezer, 150)
    assert action(mobile) != old
    assert mobile[-1].data["data"]["tag"] == tag
    until = engine.prewarn_until
    await tap(hass, old)
    assert engine.prewarn_until == until
    assert not engine.auto_arm_skipped
    assert mobile[-1].data["message"] == "Too late: this warning is no longer running."


@pytest.mark.parametrize("delay", [0, 60])
async def test_old_button_never_disarms(hass, base_states, calls, freezer, delay):
    entry, mobile, _ = await start_warning(hass, freezer, exit_delay=delay)
    engine = entry.runtime_data
    button = action(mobile)
    engine.arm()
    expected = "arming" if delay else "armed_away"
    assert engine.state == expected
    await tap(hass, button)
    assert engine.state == expected
    assert not engine.auto_arm_skipped
    if delay:
        await advance(hass, freezer, 90)
        await tap(hass, button)
        assert engine.state == "armed_away"


@pytest.mark.parametrize("end", ["expiry", "kids", "switch", "motion", "manual"])
async def test_warning_cleared_once(hass, base_states, calls, freezer, end):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    if end == "expiry":
        await advance(hass, freezer, 330)
    elif end == "kids":
        await engine.async_set_kids(True)
    elif end == "switch":
        await engine.async_set_auto_arm(False)
    elif end == "motion":
        await set_state(hass, MOTION, "on")
    else:
        engine.arm()
    await hass.async_block_till_done(wait_background_tasks=True)
    engine._cancel_prewarn()
    await hass.async_block_till_done()
    cleared = [c.data for c in mobile if c.data["message"] == "clear_notification"]
    assert cleared == [
        {"message": "clear_notification", "data": {"tag": mobile[0].data["data"]["tag"]}}
    ]
    assert not any(c.data["message"] == "clear_notification" for c in calls["notify"])
    assert all("data" not in c.data for c in calls["notify"])


@pytest.mark.parametrize("reset", ["arm", "switch_on", "switch_off"])
async def test_explicit_reset(hass, base_states, calls, freezer, reset):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    await tap(hass, action(mobile))
    if reset == "arm":
        assert engine.arm().ok
    else:
        await engine.async_set_auto_arm(reset == "switch_on")
    assert not engine.auto_arm_skipped


@pytest.mark.parametrize("home", [False, True])
async def test_restart_with_skip(hass, base_states, calls, freezer, home):
    entry, mobile, _ = await start_warning(hass, freezer)
    await tap(hass, action(mobile))
    assert entry.runtime_data._data_to_save()["auto_arm_skipped"] is True
    assert await hass.config_entries.async_unload(entry.entry_id)
    await set_state(hass, WIFI_A, HOME if home else "unknown")
    await set_state(hass, WIFI_B, "unavailable")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    engine = entry.runtime_data
    assert engine.auto_arm_skipped is not home
    assert engine.prewarn_until is None
    assert "auto_arm_check" not in engine._timers


async def test_expired_deadline(hass, base_states, calls, freezer):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    engine.prewarn_until = dt_util.utcnow() - timedelta(seconds=1)
    await tap(hass, action(mobile))
    assert not engine.auto_arm_skipped


async def test_person_unknown_does_not_reset_skip(hass, base_states, calls, freezer):
    await set_state(hass, "person.alex", "not_home")
    entry, mobile, _ = await start_warning(
        hass, freezer, presence_mode="persons", persons=["person.alex"]
    )
    engine = entry.runtime_data
    await tap(hass, action(mobile))
    await set_state(hass, "person.alex", "unknown")
    assert engine.auto_arm_skipped
    await set_state(hass, "person.alex", "unavailable")
    assert engine.auto_arm_skipped
    await set_state(hass, "person.alex", "home")
    assert not engine.auto_arm_skipped
    await set_state(hass, "person.alex", "not_home")
    await advance(hass, freezer, 150)
    assert engine.prewarn_until is not None


async def test_failed_manual_arm_keeps_skip(hass, base_states, calls, freezer):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    await tap(hass, action(mobile))
    await set_state(hass, "binary_sensor.front_door", "on")
    assert not engine.arm().ok
    assert engine.auto_arm_skipped


async def test_old_store_and_listener_unload(hass, base_states, calls, freezer):
    entry, mobile, _ = await start_warning(hass, freezer)
    engine = entry.runtime_data
    engine._restore({})
    assert not engine.auto_arm_skipped
    button = action(mobile)
    assert await hass.config_entries.async_unload(entry.entry_id)
    count = len(mobile)
    await tap(hass, button)
    assert len(mobile) == count
    assert not engine.auto_arm_skipped
