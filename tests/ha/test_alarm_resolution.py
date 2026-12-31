"""Alarm snapshots, resolution and police announcements."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.alarm_assistant.engine import RESTORE_TIMEOUT, AlarmEngine
from custom_components.alarm_assistant.logic import state_machine as sm
from custom_components.alarm_assistant.validation import FieldError, coerce_option

from .conftest import advance, make_entry, setup_entry

pytestmark = pytest.mark.timeout(20)

LIGHT = "light.example"
COVER = "cover.example"
PLAYER = "media_player.example"


async def alarm(hass, **options):
    entry = make_entry(
        sensors=[],
        exit_delay=0,
        turn_on_entities=[LIGHT],
        close_covers=[COVER],
        volume_players=[PLAYER],
        **options,
    )
    hass.states.async_set(
        LIGHT,
        "on",
        {
            "brightness": 80,
            "color_mode": "hs",
            "hs_color": [20, 40],
            "rgb_color": [255, 0, 0],
            "effect": "steady",
        },
    )
    hass.states.async_set(COVER, "closing", {"current_position": 45, "supported_features": 4})
    hass.states.async_set(PLAYER, "idle", {"volume_level": 0.23})
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.arm()
    engine._trigger(dt_util.utcnow())
    return entry, engine


async def test_snapshot_before_reaction_and_restart(hass, base_states, calls):
    entry, engine = await alarm(hass)
    original = engine.snapshot
    assert original["entities"][LIGHT] == {
        "state": "on",
        "brightness": 80,
        "hs_color": [20, 40],
        "effect": "steady",
    }
    assert original["entities"][COVER]["position"] == 45
    assert original["entities"][PLAYER]["volume_level"] == 0.23
    await hass.async_block_till_done(wait_background_tasks=True)
    stored = await engine._store.async_load()
    assert stored["snapshot"] == original
    hass.states.async_set(LIGHT, "on", {"brightness": 255})
    engine._trigger(dt_util.utcnow())
    assert engine.snapshot is original
    restored = AlarmEngine(hass, entry)
    restored._restore(stored)
    assert restored.snapshot == original
    assert restored.alarm_open
    assert restored.diagnostics()["snapshot_entities"] == 3
    assert "snapshot" not in restored.diagnostics()
    await restored.async_shutdown()


@pytest.mark.parametrize("state", [sm.TRIGGERED, sm.PENDING, sm.DISARMED, sm.ARMED_AWAY])
async def test_false_alarm_restores_after_alarm(hass, base_states, calls, state):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    if state == sm.DISARMED:
        engine.disarm(by_lock=True)
    else:
        engine.state = state
    await engine.async_false_alarm()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert engine.state == sm.DISARMED
    assert engine.snapshot is None
    assert engine.false_alarm_question
    assert calls["light_on"][-1].data["brightness"] == 80
    assert calls["set_cover_position"][-1].data["position"] == 45
    assert calls["volume"][-1].data["volume_level"] == 0.23
    assert not calls["turn_off"]
    engine.keep_disarmed()
    assert not engine.false_alarm_question


async def test_no_alarm_rejected_and_pending_allowed(hass, base_states, calls):
    entry = make_entry(sensors=[])
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    for state in [sm.DISARMED, sm.ARMED_AWAY, sm.ARMING]:
        engine.state = state
        with pytest.raises(HomeAssistantError):
            await engine.async_false_alarm()
        with pytest.raises(HomeAssistantError):
            await engine.async_police_announce()
        assert engine.state == state
    engine.state = sm.PENDING
    await engine.async_false_alarm()
    assert engine.state == sm.DISARMED


async def test_false_alarm_concurrent_and_failed_target(hass, base_states, calls):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    started, release = asyncio.Event(), asyncio.Event()
    original = engine._async_restore_entity

    async def restore(entity, data):
        started.set()
        await release.wait()
        if entity == LIGHT:
            return entity
        return await original(entity, data)

    with patch.object(engine, "_async_restore_entity", restore):
        task = asyncio.create_task(engine.async_false_alarm())
        await started.wait()
        await engine.async_false_alarm()
        assert engine.restoring
        release.set()
        await task
    assert not engine.restoring
    assert LIGHT in calls["notify"][-1].data["message"]
    assert calls["set_cover_position"][-1].data["position"] == 45


async def test_context_expiry_and_question_timer(hass, base_states, calls, freezer):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.disarm()
    await advance(hass, freezer, 12 * 3600, step=3600)
    assert not engine.alarm_open
    assert engine.snapshot is None
    engine.state = sm.PENDING
    await engine.async_false_alarm()
    await advance(hass, freezer, 1800, step=600)
    assert not engine.false_alarm_question


@pytest.mark.parametrize(
    "value",
    [
        "https://example.org",
        "//example.org",
        "dashboard/one",
        "/\\example.org",
        " /dashboard",
        "/bad path",
    ],
)
def test_invalid_link(value):
    with pytest.raises(FieldError, match="invalid_alarm_link"):
        coerce_option("alarm_link", value)


@pytest.mark.parametrize("value", ["", "/", "/dashboard-alarm/overview"])
def test_valid_link(value):
    assert coerce_option("alarm_link", value) == (value or None)


async def test_mobile_alarm_payload_only(hass, base_states, calls):
    entry = make_entry(sensors=[], alarm_link="/dashboard-alarm/overview")
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    with patch.object(engine, "_async_call") as send:
        await engine._async_notify(
            ["notify.mobile_app_example", "notify.phone"], "ALARM", "Alarm", alarm=True
        )
        assert send.call_args_list[0].args[2]["data"] == {
            "ttl": 0,
            "priority": "high",
            "url": "/dashboard-alarm/overview",
            "clickAction": "/dashboard-alarm/overview",
        }
        assert "data" not in send.call_args_list[1].args[2]
        send.reset_mock()
        await engine._async_notify(
            ["notify.mobile_app_example", "notify.phone"],
            "Person",
            "Person",
            data={"image": "https://example.org/image"},
            person=True,
        )
        assert send.call_args_list[0].args[2]["data"]["image"].endswith("/image")
        assert "url" not in send.call_args_list[1].args[2]["data"]


async def test_police_parallel_failure_duplicate_and_volume(hass, base_states, calls):
    _, engine = await alarm(
        hass,
        police_announce_entities=["notify.unavailable", "notify.example"],
        police_players=[PLAYER],
        police_repeat=2,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    started, release = asyncio.Event(), asyncio.Event()
    spoken = []

    async def speak(call):
        if call.data["entity_id"] == "notify.unavailable":
            raise HomeAssistantError("Unavailable")
        spoken.append(call.data["message"])
        started.set()
        await release.wait()

    hass.services.async_register("notify", "send_message", speak)
    await engine.async_police_announce()
    task = engine._tasks["police"]
    assert task is not asyncio.current_task()
    await started.wait()
    await engine.async_police_announce()
    assert engine._tasks["police"] is task
    assert len(spoken) == 1
    assert engine._police_running
    release.set()
    await task
    assert len(spoken) == 1
    assert spoken[0] == " ".join([engine.t("police_text")] * 2)
    assert not engine._police_running
    assert engine.police_failed
    assert calls["volume"][-1].data["volume_level"] == 0.23


async def test_auto_arm_skip_and_successful_rearm(hass, base_states, calls):
    _, engine = await alarm(hass, presence_mode="persons", persons=["person.example"])
    await hass.async_block_till_done(wait_background_tasks=True)
    await engine.async_false_alarm()
    assert engine.auto_arm_skipped
    engine._auto_arm_check(dt_util.utcnow())
    assert engine.state == sm.DISARMED
    engine.keep_disarmed()
    assert engine.auto_arm_skipped
    assert engine.arm().ok
    assert not engine.false_alarm_question
    assert not engine.auto_arm_skipped
    assert engine.snapshot is None


async def test_snapshot_filters_unknown_and_off_light(hass, base_states, calls):
    entry = make_entry(
        sensors=[],
        exit_delay=0,
        turn_on_entities=[LIGHT, "switch.example", "light.unknown"],
        volume_players=[PLAYER],
    )
    hass.states.async_set(LIGHT, "off")
    hass.states.async_set("switch.example", "off")
    hass.states.async_set("light.unknown", "unavailable")
    hass.states.async_set(PLAYER, "idle", {"volume_level": 0.19})
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.arm_test(["volume"])
    engine._trigger(dt_util.utcnow())
    assert set(engine.snapshot["entities"]) == {LIGHT, "switch.example"}
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(LIGHT, "on")
    hass.states.async_set("switch.example", "on")
    await engine.async_false_alarm()
    assert {c.data["entity_id"] for c in calls["turn_off"]} == {LIGHT, "switch.example"}


async def test_failed_service_does_not_stop_restore(hass, base_states, calls):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    async def fail(call):
        raise HomeAssistantError("Unavailable")

    hass.services.async_register("light", "turn_on", fail)
    await engine.async_false_alarm()
    assert LIGHT in calls["notify"][-1].data["message"]
    assert calls["volume"][-1].data["volume_level"] == 0.23


async def test_volume_reset_cancelled(hass, base_states, calls):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    release = asyncio.Event()

    async def reset():
        await release.wait()
        await engine._async_volume([PLAYER], 0.99)

    engine._task("volume_reset", reset())
    await engine.async_false_alarm()
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert calls["volume"][-1].data["volume_level"] == 0.23


async def test_invalid_link_in_flows(hass, base_states):
    from custom_components.alarm_assistant.const import DOMAIN

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"alarm_link": "//example.org"}
    )
    assert result["errors"] == {"alarm_link": "invalid_alarm_link"}
    entry = make_entry(sensors=[])
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "general"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"alarm_link": "https://example.org"}
    )
    assert result["errors"] == {"alarm_link": "invalid_alarm_link"}


async def test_invalid_link_websocket(hass, base_states, hass_ws_client):
    entry = make_entry(sensors=[])
    await setup_entry(hass, entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "alarm_assistant/save_options", "options": {"alarm_link": "//example.org"}}
    )
    result = await client.receive_json()
    assert not result["success"]
    assert "invalid_alarm_link" in result["error"]["message"]


async def test_old_store_and_expired_snapshot(hass, base_states, calls, freezer):
    entry, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    stored = engine._data_to_save()
    engine.disarm()
    await advance(hass, freezer, 12 * 3600, step=3600)
    restored = AlarmEngine(hass, entry)
    restored._restore(stored)
    assert restored.snapshot is None
    assert not restored.alarm_open
    restored._restore({})
    assert restored.snapshot is None
    await restored.async_shutdown()


async def test_missing_snapshot_entry_never_added(hass, base_states, calls):
    entry = make_entry(sensors=[], exit_delay=0, turn_on_entities=[LIGHT])
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.arm()
    engine._trigger(dt_util.utcnow())
    assert LIGHT not in engine.snapshot["entities"]
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(LIGHT, "on", {"brightness": 255})
    engine._trigger(dt_util.utcnow())
    assert LIGHT not in engine.snapshot["entities"]
    await engine.async_false_alarm()
    assert not calls["turn_off"]


async def test_police_uses_spoken_test_prefix(hass, base_states, calls):
    _, engine = await alarm(hass, police_announce_entities=["notify.example"], police_repeat=1)
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.test = set()
    await engine.async_police_announce()
    await engine._tasks["police"]
    assert calls["send_message"][-1].data["message"].startswith(engine.t("test_spoken"))


async def test_cover_without_position_support(hass, base_states, calls):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(COVER, "closing", {"supported_features": 3})
    opened = []

    async def open_cover(call):
        opened.append(call)

    hass.services.async_register("cover", "open_cover", open_cover)
    assert await engine._async_restore_entity(COVER, {"state": "open", "position": 45}) is None
    assert opened[-1].data["entity_id"] == COVER
    assert await engine._async_restore_entity(COVER, {"state": "closed"}) is None
    assert calls["close_cover"][-1].data["entity_id"] == COVER


@pytest.mark.parametrize("state,linked", [(sm.TRIGGERED, True), (sm.ARMED_AWAY, False)])
async def test_person_image_link_only_during_alarm(hass, base_states, state, linked):
    from homeassistant.core import Event, State

    from custom_components.alarm_assistant.engine import Camera

    entry = make_entry(sensors=[], alarm_link="/dashboard-alarm/overview")
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.state = state
    engine.cameras["example"] = Camera(
        "example",
        "Example",
        {
            "person_sensor": "binary_sensor.person_example",
            "person_push": True,
            "person_image": "image.example",
        },
    )
    hass.states.async_set("image.example", "ready", {"entity_picture": "/api/image/example"})
    event = Event(
        "state_changed",
        {
            "new_state": State("binary_sensor.person_example", "on"),
            "old_state": State("binary_sensor.person_example", "off"),
        },
    )
    with (
        patch.object(engine, "_base_url", return_value="https://example.org"),
        patch.object(engine, "_notify") as notify,
    ):
        engine._on_person(event)
        assert notify.call_args.kwargs["person"] is linked
        assert notify.call_args.kwargs["data"] == {"image": "https://example.org/api/image/example"}


@pytest.mark.parametrize("call_allowed", [True, False])
async def test_alarm_links_in_call_branches(hass, base_states, call_allowed):
    entry = make_entry(
        sensors=[],
        call_addon="example",
        call_targets=["sip:example@example.org"],
        notify_services=["notify.mobile_app_example"],
    )
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.state = sm.TRIGGERED
    with patch.object(engine, "_async_notify") as notify, patch.object(engine, "_async_call"):
        await engine._async_alarm_messages("Example", call_allowed)
        assert len(notify.call_args_list) == 2
        assert all(call.kwargs["alarm"] for call in notify.call_args_list)


@pytest.mark.parametrize("configured", [False, True])
async def test_new_entities_and_conditional_police_button(hass, base_states, configured):
    from custom_components.alarm_assistant.websocket import config_payload

    entry = make_entry(
        sensors=[], police_announce_entities=["notify.example"] if configured else []
    )
    await setup_entry(hass, entry)
    entities = config_payload(hass, entry)["entities"]
    assert {"alarm_open", "false_alarm_question", "false_alarm", "keep_disarmed"} <= entities.keys()
    assert ("police_announce" in entities) is configured
    engine = entry.runtime_data
    assert hass.states.get(entities["alarm_open"]).state != "on"
    engine.state = sm.TRIGGERED
    engine._changed()
    await hass.async_block_till_done()
    assert hass.states.get(entities["alarm_open"]).state == "on"
    assert hass.states.get(entities["alarm_open"]).attributes["restoring"] is False


@pytest.mark.parametrize("hang", [False, True])
async def test_alarm_reactions_independent_of_save(hass, base_states, calls, hang):
    entry = make_entry(sensors=[], exit_delay=0, volume_players=[PLAYER])
    hass.states.async_set(PLAYER, "idle", {"volume_level": 0.2})
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.arm()
    started = asyncio.Event()

    async def save(data):
        started.set()
        if hang:
            await asyncio.Event().wait()
        raise OSError("Example storage failure")

    with patch.object(engine._store, "async_save", save):
        engine._trigger(dt_util.utcnow())
        assert {"siren", "announce", "reactions", "call", "snapshot_save"} <= engine._tasks.keys()
        assert "alarm_start" not in engine._tasks
        await started.wait()
        await engine._tasks["siren"]
        await engine._tasks["call"]
        assert calls["volume"]
        assert calls["notify"]
        saving = engine._tasks["snapshot_save"]
        engine._stop_tasks(("snapshot_save",))
        await asyncio.gather(saving, return_exceptions=True)


async def test_second_alarm_refreshes_context(hass, base_states, calls, freezer):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    entities = engine.snapshot["entities"]
    first = engine.snapshot["triggered_at"]
    engine.disarm()
    await advance(hass, freezer, 11 * 3600, step=3600)
    engine.trip_names = ["Example second cause"]
    engine._trigger(dt_util.utcnow())
    assert engine.snapshot["entities"] is entities
    assert engine.snapshot["triggered_at"] != first
    assert engine.snapshot["cause"] == "Example second cause"
    engine.disarm()
    await advance(hass, freezer, 2 * 3600, step=3600)
    assert engine.snapshot_valid
    await advance(hass, freezer, 10 * 3600, step=3600)
    assert engine.snapshot is None


@pytest.mark.parametrize("reset_after", [1, 200])
async def test_police_speech_wait_and_volume_order(hass, base_states, calls, reset_after):
    _, engine = await alarm(
        hass,
        police_announce_entities=["notify.example"],
        police_players=[PLAYER],
        police_text="Example message",
        police_repeat=3,
        reset_volume_after=reset_after,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    events = []

    async def volume(call):
        events.append(("volume", call.data["volume_level"]))

    async def speak(call):
        events.append(("speak", call.data["message"]))

    async def wait(seconds):
        events.append(("wait", seconds))

    hass.services.async_register("media_player", "volume_set", volume)
    hass.services.async_register("notify", "send_message", speak)
    with patch("custom_components.alarm_assistant.engine._sleep", wait):
        await engine.async_police_announce()
        await engine._tasks["police"]
    message = " ".join(["Example message"] * 3)
    assert events == [
        ("volume", float(engine.opt("police_volume"))),
        ("speak", message),
        ("wait", max(reset_after, len(message) / 12 + 5)),
        ("volume", 0.23),
    ]


async def test_police_only_stops_speech_and_restores_all_players(hass, base_states, calls):
    _, engine = await alarm(hass, police_announce_entities=["notify.example"])
    await hass.async_block_till_done(wait_background_tasks=True)
    release = asyncio.Event()
    for key in ("siren", "announce", "volume_reset", "call", "push", "reactions"):
        engine._task(key, release.wait())
    running = dict(engine._tasks)
    await engine.async_police_announce()
    await engine._tasks["police"]
    for key in ("siren", "announce", "volume_reset"):
        assert running[key].cancelled()
    for key in ("call", "push", "reactions"):
        assert not running[key].done()
    assert calls["volume"][-1].data["volume_level"] == 0.23
    release.set()


async def test_false_alarm_cancels_police_and_updates_sensor(hass, base_states, calls):
    from custom_components.alarm_assistant.websocket import config_payload

    entry, engine = await alarm(
        hass, police_announce_entities=["notify.example"], police_players=[PLAYER]
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    started = asyncio.Event()

    async def wait(seconds):
        started.set()
        await asyncio.Event().wait()

    sensor = config_payload(hass, entry)["entities"]["alarm_open"]
    with patch("custom_components.alarm_assistant.engine._sleep", wait):
        await engine.async_police_announce()
        await started.wait()
        await hass.async_block_till_done()
        assert hass.states.get(sensor).attributes["police_running"] is True
        await engine.async_false_alarm()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(sensor).attributes["police_running"] is False
    assert calls["volume"][-1].data["volume_level"] == 0.23
    assert not engine.restoring


async def test_restore_timeout_disarms_and_keeps_question(hass, base_states, calls, freezer):
    _, engine = await alarm(hass, presence_mode="persons", persons=["person.example"])
    await hass.async_block_till_done(wait_background_tasks=True)
    cancelled = asyncio.Event()

    async def hang(call):
        try:
            # Advance the frozen event-loop clock after the timeout was scheduled.
            freezer.tick(1)
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    hass.services.async_register("light", "turn_on", hang)
    assert RESTORE_TIMEOUT == 30
    with patch("custom_components.alarm_assistant.engine.RESTORE_TIMEOUT", 0.01):
        await engine.async_false_alarm()
    assert cancelled.is_set()
    assert not engine.restoring
    assert engine.state == sm.DISARMED
    assert engine.false_alarm_question
    assert engine.auto_arm_skipped
    assert LIGHT in calls["notify"][-1].data["message"]
    assert calls["volume"][-1].data["volume_level"] == 0.23


@pytest.mark.parametrize("effect", ["steady", "None", "off"])
@pytest.mark.parametrize("brightness", [None, 80])
async def test_light_restore_fallback(hass, base_states, calls, effect, brightness):
    _, engine = await alarm(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    attempts = []

    async def light(call):
        attempts.append(dict(call.data))
        if "hs_color" in call.data:
            raise HomeAssistantError("Unsupported color")

    hass.services.async_register("light", "turn_on", light)
    data = {"state": "on", "hs_color": [20, 40], "effect": effect}
    if brightness is not None:
        data["brightness"] = brightness
    assert await engine._async_restore_entity(LIGHT, data) is None
    assert len(attempts) == 2
    assert ("effect" in attempts[0]) is (effect == "steady")
    assert attempts[1] == {"entity_id": LIGHT, **({"brightness": brightness} if brightness else {})}


@pytest.mark.parametrize("police_players", [[], [PLAYER]])
async def test_police_cancelled_siren_without_snapshot_uses_reset(
    hass, base_states, calls, police_players
):
    _, engine = await alarm(
        hass, police_announce_entities=["notify.example"], police_players=police_players
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.snapshot = None
    engine._task("siren", asyncio.Event().wait())
    await engine.async_police_announce()
    await engine._tasks["police"]
    assert calls["volume"][-1].data["volume_level"] == float(engine.opt("reset_volume"))


async def test_police_cancel_before_start_clears_running(hass, base_states, calls):
    _, engine = await alarm(hass, police_announce_entities=["notify.example"])
    await hass.async_block_till_done(wait_background_tasks=True)
    # Exercise cancellation even before the background coroutine has entered its finally.
    original = engine._task

    def deferred(key, coro, restart=False):
        if key == "police":
            engine._tasks[key] = asyncio.create_task(coro)
        else:
            original(key, coro, restart=restart)

    with patch.object(engine, "_task", deferred):
        await engine.async_police_announce()
        await engine.async_false_alarm()
    assert not engine.police_running
    assert not engine.restoring
    assert calls["volume"][-1].data["volume_level"] == 0.23
