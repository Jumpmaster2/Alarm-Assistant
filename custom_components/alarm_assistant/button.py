"""Buttons: acknowledge the alarm call, send a test message."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_POLICE_ANNOUNCE_ENTITIES
from .engine import AlarmConfigEntry, AlarmEngine
from .entity import AlarmEntity, remove_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AlarmConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    engine = entry.runtime_data
    entities: list[ButtonEntity] = [
        TestButton(engine),
        ActionButton(engine, "false_alarm"),
        ActionButton(engine, "keep_disarmed"),
    ]
    if engine.opt_list(CONF_POLICE_ANNOUNCE_ENTITIES):
        entities.append(ActionButton(engine, "police_announce"))
    else:
        remove_entities(hass, entry.entry_id, "button", ["police_announce"])
    if engine.call_configured:
        # pressed by ha-sip when the callee presses 1
        entities.append(AcknowledgeButton(engine))
    else:
        remove_entities(hass, entry.entry_id, "button", ["call_acknowledge"])
    async_add_entities(entities)


class AcknowledgeButton(AlarmEntity, ButtonEntity):
    """Pressed by the phone call (key 1): no further numbers are called."""

    def __init__(self, engine: AlarmEngine) -> None:
        super().__init__(engine, "call_acknowledge")

    async def async_press(self) -> None:
        self.coordinator.acknowledge_call()


class TestButton(AlarmEntity, ButtonEntity):
    """Send a test message with the open sensors (nothing else happens)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, engine: AlarmEngine) -> None:
        super().__init__(engine, "test")

    async def async_press(self) -> None:
        await self.coordinator.async_send_test()


class ActionButton(AlarmEntity, ButtonEntity):
    """Resolve an alarm or announce that police have been informed."""

    def __init__(self, engine: AlarmEngine, key: str) -> None:
        super().__init__(engine, key)
        self._key = key

    async def async_press(self) -> None:
        if self._key == "keep_disarmed":
            self.coordinator.keep_disarmed()
        elif self._key == "false_alarm":
            await self.coordinator.async_false_alarm()
        else:
            await self.coordinator.async_police_announce()
