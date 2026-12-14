"""Tests for the integration's global device."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType

from custom_components.alarm_assistant.const import DOMAIN, NAME
from custom_components.alarm_assistant.entity import device_info_kwargs

from .conftest import make_entry, setup_entry


def test_device_info_kwargs() -> None:
    """Support both dataclass-style and TypedDict device info."""
    expected = {"name": "Alarm Assistant"}

    class DeviceInfoStub:
        def as_dict(self):
            return expected

    assert device_info_kwargs(DeviceInfoStub()) == expected
    assert device_info_kwargs(expected) == expected


async def test_setup_creates_global_device(hass: HomeAssistant, base_states) -> None:
    """Setup registers the integration's global device with its original metadata."""
    entry = make_entry()
    await setup_entry(hass, entry)

    devices = [
        device
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        if (DOMAIN, entry.entry_id) in device.identifiers
    ]
    assert len(devices) == 1
    device = devices[0]
    assert device.identifiers == {(DOMAIN, entry.entry_id)}
    assert device.name == NAME
    assert device.manufacturer == NAME
    assert device.model == "Alarm panel"
    assert device.entry_type == DeviceEntryType.SERVICE
