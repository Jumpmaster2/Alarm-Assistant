"""Integrated alarm page: safe payload, options, links and lifecycle."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.helpers import entity_registry as er

from custom_components.alarm_assistant.const import DOMAIN
from custom_components.alarm_assistant.logic.code import hash_code
from custom_components.alarm_assistant.panel import async_register_panel, async_unregister_panel
from custom_components.alarm_assistant.validation import (
    FieldError,
    coerce_option,
    validate_subentry,
)

from .conftest import make_entry, setup_entry

pytestmark = pytest.mark.timeout(20)


@pytest.mark.parametrize(
    "language,name,number", [("de", "Polizei 110", "110"), ("en", "Emergency 112", "112")]
)
async def test_alarm_page_payload(hass, base_states, hass_ws_client, language, name, number):
    entry = make_entry(
        sensors=[],
        language=language,
        code=hash_code("1234"),
        code_arm_required=True,
        call_targets=["sip:example@example.org"],
        extra_subentries=[
            ConfigSubentryData(
                data={
                    "camera_entity": "camera.example",
                    "ptz_select": "select.example",
                    "ptz_home_preset": "Home",
                    "privacy_switch": "switch.example",
                    "ptz_page_presets": ["Garden", "Home"],
                },
                subentry_id="example_camera",
                subentry_type="camera",
                title="Example",
                unique_id=None,
            )
        ],
    )
    await setup_entry(hass, entry)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "alarm_control_panel", DOMAIN, f"{entry.entry_id}_panel"
    )
    registry.async_update_entity(entity_id, new_entity_id="alarm_control_panel.renamed_example")
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "alarm_assistant/alarm_page"})
    msg = await client.receive_json()
    assert msg["success"]
    data = msg["result"]
    assert data["entities"]["panel"] == "alarm_control_panel.renamed_example"
    assert data["language"] == language
    assert data["code_arm_required"] is True
    assert data["police_numbers"] == [{"name": name, "number": number}]
    assert data["cameras"] == [
        {
            "name": "Example",
            "camera": "camera.example",
            "ptz_select": "select.example",
            "ptz_home": "Home",
            "privacy_switch": "switch.example",
            "ptz_page_presets": ["Garden", "Home"],
        }
    ]
    assert "1234" not in json.dumps(data)
    assert entry.options["code"] not in json.dumps(data)
    assert "sip:" not in json.dumps(data)
    assert set(data) == {"entities", "cameras", "language", "code_arm_required", "police_numbers"}


async def test_alarm_page_requires_admin(
    hass, base_states, hass_ws_client, hass_read_only_access_token
):
    entry = make_entry(sensors=[])
    await setup_entry(hass, entry)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "alarm_assistant/alarm_page"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("path", ["", "/example-alarm"])
async def test_notification_alarm_page_link(hass, base_states, path):
    entry = make_entry(sensors=[], alarm_link=path)
    await setup_entry(hass, entry)
    with patch.object(entry.runtime_data, "_async_call") as send:
        await entry.runtime_data._async_notify(
            ["notify.mobile_app_example"], "Alarm", "Example", alarm=True
        )
    assert send.call_args.args[2]["data"]["url"] == (path or "/alarm-assistant-alarm")


@pytest.mark.parametrize("value", ["Example|110", "Example|+49 123 / 456-7", "Example|112"])
def test_police_numbers_valid(value):
    assert coerce_option("police_numbers", [value]) == [value]


@pytest.mark.parametrize(
    "value",
    [
        "Example|12",
        "Example|123456789012345678901",
        "Example|tel:110",
        "|110",
        "Example",
        "Example|++110",
        "Example|110;123",
        "Example|---",
    ],
)
def test_police_numbers_invalid(value):
    with pytest.raises(FieldError, match="invalid_police_number"):
        coerce_option("police_numbers", [value])


def test_camera_page_fields():
    data = {"camera_entity": "camera.example", "ptz_page_presets": ["Garden", "Home"]}
    assert validate_subentry("camera", data) == data
    with pytest.raises(FieldError):
        validate_subentry("camera", {"camera_entity": "sensor.example"})


async def test_panel_registration_and_removal(hass):
    hass.config.components.add("frontend")
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with (
        patch("homeassistant.components.frontend.async_panel_exists", return_value=False),
        patch(
            "homeassistant.components.panel_custom.async_register_panel", new_callable=AsyncMock
        ) as register,
    ):
        await async_register_panel(hass, "example")
    assert register.await_count == 2
    alarm = register.call_args_list[0].kwargs
    assert alarm["frontend_url_path"] == "alarm-assistant-alarm"
    assert alarm["require_admin"] is True
    assert "sidebar_title" not in alarm and "sidebar_icon" not in alarm
    assert "/alarm.js?" in alarm["module_url"]
    with (
        patch("homeassistant.components.frontend.async_panel_exists", return_value=True),
        patch("homeassistant.components.frontend.async_remove_panel") as remove,
    ):
        async_unregister_panel(hass)
    assert {call.args[1] for call in remove.call_args_list} == {
        "alarm-assistant",
        "alarm-assistant-alarm",
    }


async def test_snapshot_failure_cannot_prevent_alarm(hass, base_states):
    entry = make_entry(sensors=[], exit_delay=0)
    await setup_entry(hass, entry)
    engine = entry.runtime_data
    engine.arm()
    with patch.object(
        engine, "_capture_snapshot", side_effect=ValueError("Example invalid attribute")
    ):
        from homeassistant.util import dt as dt_util

        engine._trigger(dt_util.utcnow())
    assert engine.state == "triggered"
    assert {"siren", "announce", "reactions", "call"} <= engine._tasks.keys()


async def test_page_options_and_camera_via_websocket(hass, base_states, hass_ws_client):
    entry = make_entry(sensors=[])
    await setup_entry(hass, entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "alarm_assistant/save_options",
            "options": {"police_numbers": ["Example|+123 456-7"]},
        }
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    await client.send_json_auto_id(
        {
            "type": "alarm_assistant/save_subentry",
            "subentry_type": "camera",
            "title": "Example",
            "data": {"camera_entity": "camera.example", "ptz_page_presets": ["Garden", "Home"]},
        }
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "alarm_assistant/alarm_page"})
    msg = await client.receive_json()
    assert msg["success"]
    assert msg["result"]["police_numbers"] == [{"name": "Example", "number": "+123 456-7"}]
    assert msg["result"]["cameras"][0]["ptz_page_presets"] == ["Garden", "Home"]
