"""Config flow, options flow and the subentry flows for sensors, cameras and garages."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .const import (
    CAMERA_DEFAULTS,
    CONF_ALARM_LINK,
    CONF_ALARM_VOLUME,
    CONF_ALLOW_OPEN,
    CONF_ANNOUNCE_ENTITIES,
    CONF_ARM_COVER,
    CONF_ARM_COVER_POSITION,
    CONF_ARM_ON_ENTITIES,
    CONF_AUTO_BYPASS,
    CONF_CALL_ACK,
    CONF_CALL_ADDON,
    CONF_CALL_COOLDOWN,
    CONF_CALL_LANGUAGE,
    CONF_CALL_TARGETS,
    CONF_CALL_TTS,
    CONF_CALL_WAIT,
    CONF_CAMERA_ENTITY,
    CONF_CAMERA_PRESET,
    CONF_CLOSE_COVERS,
    CONF_CODE,
    CONF_CODE_ARM,
    CONF_DETECT_SWITCHES,
    CONF_DISARM_AFTER_TRIGGER,
    CONF_DISARM_ON_UNLOCK,
    CONF_DOCK_GRACE,
    CONF_ENTITY,
    CONF_ENTRY_DELAY,
    CONF_EXIT_DELAY,
    CONF_FAULT_SENSOR,
    CONF_GARAGE_DELAY,
    CONF_GARAGE_MOTION,
    CONF_GARAGE_NETWORKS,
    CONF_GARAGE_PANEL,
    CONF_GARAGE_TTS,
    CONF_GARAGE_TTS_REPEAT,
    CONF_GARAGE_TTS_STREAM,
    CONF_GARAGE_TTS_TEXT,
    CONF_HINT_DOOR,
    CONF_HINT_DURATION,
    CONF_HINT_ENTITY,
    CONF_HINT_WINDOWS,
    CONF_HOME_NETWORKS,
    CONF_KIDS_RESET_AFTER,
    CONF_KIDS_RESET_TIME,
    CONF_LANGUAGE,
    CONF_LOCK,
    CONF_LOCK_DOOR,
    CONF_LOCK_ON_ARM,
    CONF_NAME,
    CONF_NIGHT_DOOR,
    CONF_NIGHT_OFF_DAYS,
    CONF_NIGHT_OFF_SPEAK,
    CONF_NIGHT_OFF_TIME,
    CONF_NIGHT_OFF_VOLUME,
    CONF_NIGHT_OFF_VOLUME_PLAYERS,
    CONF_NIGHT_RESET_AFTER,
    CONF_NIGHT_SIRENS,
    CONF_NIGHT_SOUND_DEVICES,
    CONF_NIGHT_SPEAK,
    CONF_NIGHT_TAG,
    CONF_NIGHT_TEXT,
    CONF_NIGHT_TURN_ON,
    CONF_NIGHT_VOLUME_PLAYERS,
    CONF_NOTIFY,
    CONF_NOTIFY_ADMIN,
    CONF_NOTIFY_ALARM,
    CONF_NOTIFY_SUPPRESSED,
    CONF_NOTIFY_UNAVAILABLE,
    CONF_ONLY_UNAVAILABLE,
    CONF_PERSON_COUNT,
    CONF_PERSON_IMAGE,
    CONF_PERSON_PUSH,
    CONF_PERSON_SENSOR,
    CONF_PERSON_WIFI,
    CONF_PERSONS,
    CONF_POLICE_ANNOUNCE_ENTITIES,
    CONF_POLICE_NUMBERS,
    CONF_POLICE_PLAYERS,
    CONF_POLICE_REPEAT,
    CONF_POLICE_TEXT,
    CONF_POLICE_VOLUME,
    CONF_PRESENCE_MODE,
    CONF_PRESENCE_STABLE,
    CONF_PREWARN,
    CONF_PRIVACY,
    CONF_PRIVACY_DELAY,
    CONF_PTZ,
    CONF_PTZ_HOME,
    CONF_PTZ_PAGE_PRESETS,
    CONF_QUIET,
    CONF_RECORD_SWITCHES,
    CONF_RESET_AFTER,
    CONF_RESET_VOLUME,
    CONF_RETRY,
    CONF_SIRENS,
    CONF_SOUND,
    CONF_SOUND_DEVICES,
    CONF_SOUND_MEDIA,
    CONF_SPEAK_SERVICES,
    CONF_TEXT_PENDING,
    CONF_TEXT_TRIGGERED,
    CONF_TRIGGER_TIME,
    CONF_TURN_ON,
    CONF_TYPE,
    CONF_UNAVAILABLE_DELAY,
    CONF_UNKNOWN_PRESENCE,
    CONF_USE_ENTRY,
    CONF_USE_EXIT,
    CONF_VACUUM,
    CONF_VACUUM_CHARGING,
    CONF_VACUUM_HOLD,
    CONF_VOLUME_PLAYERS,
    CONF_WIFI_SENSORS,
    DEFAULTS,
    DOMAIN,
    GARAGE_DEFAULTS,
    LANGUAGE_OPTIONS,
    NAME,
    RANGES,
    SENSOR_DEFAULTS,
    SUBENTRY_CAMERA,
    SUBENTRY_GARAGE,
    SUBENTRY_PERSON,
    SUBENTRY_SENSOR,
    without_defaults,
)
from .logic.auto_arm import MODE_PERSONS, PRESENCE_MODES, UNKNOWN_PRESENCE
from .logic.code import hash_code, valid_code
from .logic.misc import WEEKDAYS
from .logic.state_machine import (
    SENSOR_TYPES,
    TYPE_DOOR,
    TYPE_MOTION,
    TYPE_OTHER,
    TYPE_WINDOW,
    type_defaults,
)
from .validation import FieldError, coerce_option, duplicate_sensor, wifi_sensors_of

CONF_NEW_CODE = "new_code"
CONF_CODE_CONFIRM = "code_confirm"
CONF_REMOVE_CODE = "remove_code"
SECTION_ANNOUNCE = "announce"
SECTION_SIREN = "siren"
SECTION_ACTIONS = "actions"
SECTION_KIDS = "kids"
SECTION_HINT = "hint"
SECTION_OFF = "switch_off"
CALL_LANGUAGES = ["auto", "de", "en"]
CONF_SENSORS = "sensors"
# binary sensor device classes offered at the setup and the sensor type they get
SENSOR_DEVICE_CLASSES = {
    "door": TYPE_DOOR,
    "garage_door": TYPE_DOOR,
    "window": TYPE_WINDOW,
    "opening": TYPE_OTHER,
    "motion": TYPE_MOTION,
    "occupancy": TYPE_MOTION,
    "presence": TYPE_MOTION,
}
# audio streams of the Android companion app for spoken notifications
TTS_STREAMS = ["alarm_stream_max", "alarm_stream", "music_stream", "notification_stream"]


def _number(key: str) -> NumberSelector:
    """Number field with the range of the option (const.RANGES)."""
    minimum, maximum, step, unit = RANGES[key]
    config = NumberSelectorConfig(min=minimum, max=maximum, step=step, mode=NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


def _entity(domains: list[str] | None = None, multiple: bool = False) -> EntitySelector:
    config = EntitySelectorConfig(multiple=multiple)
    if domains:
        config["domain"] = domains
    return EntitySelector(config)


def _choice(options: list[str], key: str, multiple: bool = False) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options,
            translation_key=key,
            multiple=multiple,
            mode=SelectSelectorMode.LIST if not multiple else SelectSelectorMode.DROPDOWN,
        )
    )


def _free_list() -> SelectSelector:
    """List of free text values (networks, call targets)."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[], multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _services(hass: HomeAssistant) -> SelectSelector:
    options = sorted(f"notify.{name}" for name in hass.services.async_services_for_domain("notify"))
    return SelectSelector(
        SelectSelectorConfig(
            options=options, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _alexa_devices() -> DeviceSelector:
    return DeviceSelector(DeviceSelectorConfig(integration="alexa_devices", multiple=True))


def _multiline() -> TextSelector:
    return TextSelector(TextSelectorConfig(multiline=True))


def _opt(key: str, values: dict[str, Any]) -> vol.Optional:
    """Optional field that can be cleared again."""
    return vol.Optional(key, description={"suggested_value": values.get(key)})


def _req(key: str, values: dict[str, Any], defaults: dict[str, Any] | None = None) -> vol.Required:
    defaults = defaults if defaults is not None else DEFAULTS
    return vol.Required(key, default=values.get(key, defaults.get(key)))


def _list(key: str, values: dict[str, Any]) -> vol.Optional:
    return vol.Optional(key, default=list(values.get(key) or []))


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    """Drop cleared optional values."""
    return {k: v for k, v in data.items() if v not in (None, "")}


def _flatten(user_input: dict[str, Any], sections: tuple[str, ...]) -> dict[str, Any]:
    flat = {k: v for k, v in user_input.items() if k not in sections}
    for key in sections:
        flat.update(user_input.get(key) or {})
    return flat


def _password() -> TextSelector:
    return TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _code_error(code: str, confirm: str) -> str | None:
    """Error key for a new code (None: valid)."""
    if not valid_code(code):
        return "code_invalid"
    if code != confirm:
        return "code_mismatch"
    return None


def _schema_keys(schema: vol.Schema) -> set[str]:
    keys: set[str] = set()
    for marker, value in schema.schema.items():
        if isinstance(value, section):
            keys |= _schema_keys(value.schema)
        else:
            keys.add(str(marker))
    return keys


# ---------------------------------------------------------------- global schemas


def _general_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _req(CONF_LANGUAGE, v): _choice(LANGUAGE_OPTIONS, "language"),
            _list(CONF_NOTIFY, v): _services(hass),
            _opt(CONF_ALARM_LINK, v): TextSelector(),
            _list(CONF_NOTIFY_ALARM, v): _services(hass),
            _list(CONF_NOTIFY_ADMIN, v): _services(hass),
        }
    )


def _alarm_fields(v: dict[str, Any]) -> dict[Any, Any]:
    return {
        _req(CONF_ENTRY_DELAY, v): _number(CONF_ENTRY_DELAY),
        _req(CONF_EXIT_DELAY, v): _number(CONF_EXIT_DELAY),
        _req(CONF_TRIGGER_TIME, v): _number(CONF_TRIGGER_TIME),
        _req(CONF_DISARM_AFTER_TRIGGER, v): BooleanSelector(),
        _req(CONF_CODE_ARM, v): BooleanSelector(),
        _list(CONF_ARM_ON_ENTITIES, v): _entity(None, True),
        _req(CONF_NOTIFY_UNAVAILABLE, v): BooleanSelector(),
        _req(CONF_UNAVAILABLE_DELAY, v): _number(CONF_UNAVAILABLE_DELAY),
    }


def _motion_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_VACUUM, v): _entity(["vacuum"]),
            _opt(CONF_VACUUM_CHARGING, v): _entity(["binary_sensor"]),
            _req(CONF_DOCK_GRACE, v): _number(CONF_DOCK_GRACE),
            _req(CONF_VACUUM_HOLD, v): _number(CONF_VACUUM_HOLD),
            _opt(CONF_FAULT_SENSOR, v): _entity(["binary_sensor"]),
            _req(CONF_NOTIFY_SUPPRESSED, v): BooleanSelector(),
        }
    )


def _reactions_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(SECTION_ANNOUNCE): section(
                vol.Schema(
                    {
                        _list(CONF_POLICE_NUMBERS, v): _free_list(),
                        _list(CONF_POLICE_ANNOUNCE_ENTITIES, v): _entity(["notify"], True),
                        _list(CONF_POLICE_PLAYERS, v): _entity(["media_player"], True),
                        _req(CONF_POLICE_VOLUME, v): _number(CONF_POLICE_VOLUME),
                        _opt(CONF_POLICE_TEXT, v): _multiline(),
                        _req(CONF_POLICE_REPEAT, v): _number(CONF_POLICE_REPEAT),
                        _list(CONF_ANNOUNCE_ENTITIES, v): _entity(["notify"], True),
                        _opt(CONF_TEXT_TRIGGERED, v): _multiline(),
                        _opt(CONF_TEXT_PENDING, v): _multiline(),
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(SECTION_SIREN): section(
                vol.Schema(
                    {
                        _list(CONF_VOLUME_PLAYERS, v): _entity(["media_player"], True),
                        _req(CONF_ALARM_VOLUME, v): _number(CONF_ALARM_VOLUME),
                        _req(CONF_RESET_VOLUME, v): _number(CONF_RESET_VOLUME),
                        _req(CONF_RESET_AFTER, v): _number(CONF_RESET_AFTER),
                        _list(CONF_SIRENS, v): _entity(["siren"], True),
                        _list(CONF_SOUND_DEVICES, v): _alexa_devices(),
                        _req(CONF_SOUND, v): TextSelector(),
                        _opt(CONF_SOUND_MEDIA, v): TextSelector(),
                        _list(CONF_SPEAK_SERVICES, v): _services(hass),
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(SECTION_ACTIONS): section(
                vol.Schema(
                    {
                        _list(CONF_TURN_ON, v): _entity(None, True),
                        _list(CONF_CLOSE_COVERS, v): _entity(["cover"], True),
                    }
                ),
                {"collapsed": False},
            ),
        }
    )


def _suggestions(options: list[str] | list[SelectOptionDict], multiple: bool) -> SelectSelector:
    """Free text with suggestions."""
    return SelectSelector(
        SelectSelectorConfig(
            options=options, multiple=multiple, custom_value=True, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _sip_addons(hass: HomeAssistant) -> list[str]:
    """Slugs of installed add-ons that look like ha-sip (empty without Supervisor)."""
    if "hassio" not in hass.config.components:
        return []
    try:
        from homeassistant.components.hassio import get_addons_info

        addons = get_addons_info(hass) or {}
    except Exception:
        return []
    return sorted(slug for slug in addons if "sip" in slug.lower())


def _tags(hass: HomeAssistant) -> list[SelectOptionDict]:
    """NFC tags known to Home Assistant."""
    return [
        SelectOptionDict(value=str(state.attributes["tag_id"]), label=state.name)
        for state in hass.states.async_all("tag")
        if state.attributes.get("tag_id")
    ]


def _networks_seen(hass: HomeAssistant, sensors: list[str]) -> list[str]:
    """Networks the Wi-Fi sensors report right now (suggestions for home networks)."""
    seen = {
        state.state
        for entity_id in sensors
        if (state := hass.states.get(entity_id)) is not None
        and state.state not in ("unavailable", "unknown", "<not connected>", "")
    }
    return sorted(seen)


def _call_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_CALL_ADDON, v): _suggestions(_sip_addons(hass), False),
            _list(CONF_CALL_TARGETS, v): _free_list(),
            _req(CONF_CALL_ACK, v): BooleanSelector(),
            _req(CONF_CALL_WAIT, v): _number(CONF_CALL_WAIT),
            _opt(CONF_CALL_TTS, v): _entity(["tts"]),
            _req(CONF_CALL_LANGUAGE, v): SelectSelector(
                SelectSelectorConfig(
                    options=CALL_LANGUAGES,
                    translation_key="call_language",
                    custom_value=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            _req(CONF_CALL_COOLDOWN, v): _number(CONF_CALL_COOLDOWN),
        }
    )


def _auto_arm_schema(v: dict[str, Any], networks: list[str]) -> vol.Schema:
    return vol.Schema(
        {
            _req(CONF_PRESENCE_MODE, v): _choice(PRESENCE_MODES, "presence_mode"),
            _list(CONF_WIFI_SENSORS, v): _entity(["sensor"], True),
            _list(CONF_HOME_NETWORKS, v): _suggestions(networks, True),
            _list(CONF_PERSONS, v): _entity(["person"], True),
            _req(CONF_QUIET, v): _number(CONF_QUIET),
            _req(CONF_PREWARN, v): _number(CONF_PREWARN),
            _req(CONF_RETRY, v): _number(CONF_RETRY),
            _req(CONF_PRESENCE_STABLE, v): _number(CONF_PRESENCE_STABLE),
            _req(CONF_UNKNOWN_PRESENCE, v): _choice(UNKNOWN_PRESENCE, "unknown_presence"),
        }
    )


def _lock_schema(v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_LOCK, v): _entity(["lock"]),
            _opt(CONF_LOCK_DOOR, v): _entity(["binary_sensor"]),
            _req(CONF_DISARM_ON_UNLOCK, v): BooleanSelector(),
            _req(CONF_LOCK_ON_ARM, v): BooleanSelector(),
        }
    )


def _night_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_NIGHT_DOOR, v): _entity(["binary_sensor"]),
            _opt(CONF_NIGHT_TAG, v): _suggestions(_tags(hass), False),
            _list(CONF_NIGHT_TURN_ON, v): _entity(None, True),
            _list(CONF_NIGHT_VOLUME_PLAYERS, v): _entity(["media_player"], True),
            _list(CONF_NIGHT_SIRENS, v): _entity(["siren"], True),
            _list(CONF_NIGHT_SOUND_DEVICES, v): _alexa_devices(),
            _list(CONF_NIGHT_SPEAK, v): _services(hass),
            _opt(CONF_NIGHT_TEXT, v): TextSelector(),
            _req(CONF_NIGHT_RESET_AFTER, v): _number(CONF_NIGHT_RESET_AFTER),
            vol.Required(SECTION_OFF): section(
                vol.Schema(
                    {
                        _req(CONF_NIGHT_OFF_TIME, v): TimeSelector(),
                        vol.Optional(
                            CONF_NIGHT_OFF_DAYS, default=list(v.get(CONF_NIGHT_OFF_DAYS) or [])
                        ): _choice(WEEKDAYS, "weekday", multiple=True),
                        _list(CONF_NIGHT_OFF_SPEAK, v): _services(hass),
                        _list(CONF_NIGHT_OFF_VOLUME_PLAYERS, v): _entity(["media_player"], True),
                        _req(CONF_NIGHT_OFF_VOLUME, v): _number(CONF_NIGHT_OFF_VOLUME),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _extras_schema(v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(SECTION_KIDS): section(
                vol.Schema(
                    {
                        _req(CONF_KIDS_RESET_AFTER, v): _number(CONF_KIDS_RESET_AFTER),
                        _req(CONF_KIDS_RESET_TIME, v): TimeSelector(),
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(SECTION_HINT): section(
                vol.Schema(
                    {
                        _opt(CONF_HINT_DOOR, v): _entity(["binary_sensor"]),
                        _list(CONF_HINT_WINDOWS, v): _entity(["binary_sensor"], True),
                        _opt(CONF_HINT_ENTITY, v): _entity(["switch", "light", "input_boolean"]),
                        _req(CONF_HINT_DURATION, v): _number(CONF_HINT_DURATION),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


SECTIONS = (
    SECTION_ANNOUNCE,
    SECTION_SIREN,
    SECTION_ACTIONS,
    SECTION_KIDS,
    SECTION_HINT,
    SECTION_OFF,
)


# ---------------------------------------------------------------- config flow


class AlarmConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup: notifications and alarm times."""

    VERSION = 1

    def __init__(self) -> None:
        self._options: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AlarmOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            SUBENTRY_SENSOR: SensorSubentryFlow,
            SUBENTRY_CAMERA: CameraSubentryFlow,
            SUBENTRY_GARAGE: GarageSubentryFlow,
            SUBENTRY_PERSON: PersonSubentryFlow,
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            try:
                coerce_option(CONF_ALARM_LINK, user_input.get(CONF_ALARM_LINK))
            except FieldError as err:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_general_schema(self.hass, user_input),
                    errors={err.field: err.code},
                )
            self._options.update(_clean(user_input))
            return await self.async_step_alarm()
        return self.async_show_form(
            step_id="user", data_schema=_general_schema(self.hass, {**DEFAULTS})
        )

    async def async_step_alarm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            code = str(data.pop(CONF_CODE, "") or "").strip()
            confirm = str(data.pop(CONF_CODE_CONFIRM, "") or "").strip()
            if code and (error := _code_error(code, confirm)):
                errors[CONF_CODE] = error
            else:
                self._options.update(data)
                if code:
                    self._options[CONF_CODE] = await self.hass.async_add_executor_job(
                        hash_code, code
                    )
                return await self.async_step_sensors()
        values = {**DEFAULTS, **_clean(user_input or {})}
        schema = vol.Schema(
            {
                **_alarm_fields(values),
                vol.Optional(CONF_CODE): _password(),
                vol.Optional(CONF_CODE_CONFIRM): _password(),
            }
        )
        return self.async_show_form(step_id="alarm", data_schema=schema, errors=errors)

    async def async_step_sensors(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional: take over existing contacts and motion sensors as sensor sub items."""
        if user_input is not None:
            subentries = [
                ConfigSubentryData(
                    data={CONF_ENTITY: entity_id, CONF_TYPE: self._sensor_type(entity_id)},
                    subentry_type=SUBENTRY_SENSOR,
                    title=self._entity_name(entity_id),
                    unique_id=None,
                )
                for entity_id in dict.fromkeys(user_input.get(CONF_SENSORS) or [])
            ]
            return self.async_create_entry(
                title=NAME, data={}, options=without_defaults(self._options), subentries=subentries
            )
        schema = vol.Schema(
            {
                vol.Optional(CONF_SENSORS, default=[]): EntitySelector(
                    EntitySelectorConfig(
                        domain="binary_sensor",
                        device_class=list(SENSOR_DEVICE_CLASSES),
                        multiple=True,
                    )
                )
            }
        )
        return self.async_show_form(step_id="sensors", data_schema=schema)

    def _entity_name(self, entity_id: str) -> str:
        state = self.hass.states.get(entity_id)
        return state.name if state else entity_id

    def _sensor_type(self, entity_id: str) -> str:
        state = self.hass.states.get(entity_id)
        device_class = state.attributes.get("device_class") if state else None
        return SENSOR_DEVICE_CLASSES.get(str(device_class), TYPE_OTHER)


# ---------------------------------------------------------------- options flow


class AlarmOptionsFlow(OptionsFlow):
    """All global settings, grouped in a menu."""

    @property
    def _values(self) -> dict[str, Any]:
        return {**DEFAULTS, **self.config_entry.options}

    def _save(self, schema: vol.Schema, user_input: dict[str, Any]) -> ConfigFlowResult:
        """Replace all values of this form (cleared optional fields are removed)."""
        options = {**self.config_entry.options}
        for key in _schema_keys(schema):
            options.pop(key, None)
        options.update(_clean(_flatten(user_input, SECTIONS)))
        return self.async_create_entry(data=without_defaults(options))

    async def _form(
        self,
        step_id: str,
        schema: Callable[[dict[str, Any]], vol.Schema],
        user_input: dict[str, Any] | None,
        check: Callable[[dict[str, Any]], dict[str, str]] | None = None,
    ) -> ConfigFlowResult:
        """Show the form, check the input and save it (shown again with errors)."""
        errors: dict[str, str] = {}
        values = self._values
        if user_input is not None:
            flat = _clean(_flatten(user_input, SECTIONS))
            errors = check(flat) if check else {}
            try:
                for key, value in flat.items():
                    coerce_option(key, value)
            except FieldError as err:
                errors[err.field] = err.code
            if not errors:
                return self._save(schema(values), user_input)
            values = {**DEFAULTS, **flat}
        return self.async_show_form(step_id=step_id, data_schema=schema(values), errors=errors)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "alarm",
                "general",
                "reactions",
                "auto_arm",
                "lock",
                "call",
                "motion",
                "night_door",
                "extras",
            ],
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._form("general", lambda v: _general_schema(self.hass, v), user_input)

    async def async_step_alarm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            new_code = str(data.pop(CONF_NEW_CODE, "") or "").strip()
            confirm = str(data.pop(CONF_CODE_CONFIRM, "") or "").strip()
            remove = bool(data.pop(CONF_REMOVE_CODE, False))
            if new_code and not remove and (error := _code_error(new_code, confirm)):
                errors[CONF_NEW_CODE] = error
            else:
                options = {**self.config_entry.options}
                for key in _schema_keys(vol.Schema(_alarm_fields({}))):
                    options.pop(key, None)
                options.update(_clean(data))
                if remove:
                    options.pop(CONF_CODE, None)
                elif new_code:
                    options[CONF_CODE] = await self.hass.async_add_executor_job(hash_code, new_code)
                return self.async_create_entry(data=without_defaults(options))
        values = {**self._values, **_clean(user_input or {})}
        schema = vol.Schema(
            {
                **_alarm_fields(values),
                vol.Optional(CONF_NEW_CODE): _password(),
                vol.Optional(CONF_CODE_CONFIRM): _password(),
                vol.Optional(CONF_REMOVE_CODE, default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="alarm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"code": "✔" if self._values.get(CONF_CODE) else "–"},
        )

    async def async_step_motion(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("motion", lambda v: _motion_schema(self.hass, v), user_input)

    async def async_step_reactions(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._form("reactions", lambda v: _reactions_schema(self.hass, v), user_input)

    async def async_step_call(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form(
            "call", lambda v: _call_schema(self.hass, v), user_input, self._check_call
        )

    async def async_step_auto_arm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        networks = _networks_seen(self.hass, wifi_sensors_of(self.config_entry))
        return await self._form(
            "auto_arm", lambda v: _auto_arm_schema(v, networks), user_input, self._check_auto_arm
        )

    async def async_step_lock(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("lock", _lock_schema, user_input, _check_lock)

    async def async_step_night_door(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._form("night_door", lambda v: _night_schema(self.hass, v), user_input)

    async def async_step_extras(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("extras", _extras_schema, user_input, _check_extras)

    def _check_call(self, v: dict[str, Any]) -> dict[str, str]:
        errors: dict[str, str] = {}
        if v.get(CONF_CALL_ADDON) and not v.get(CONF_CALL_TARGETS):
            errors[CONF_CALL_TARGETS] = "targets_required"
        elif v.get(CONF_CALL_TARGETS) and not v.get(CONF_CALL_ADDON):
            errors[CONF_CALL_ADDON] = "addon_required"
        elif v.get(CONF_CALL_ADDON) and not self.hass.services.has_service("hassio", "addon_stdin"):
            errors[CONF_CALL_ADDON] = "supervisor_required"
        return errors

    def _check_auto_arm(self, v: dict[str, Any]) -> dict[str, str]:
        if v.get(CONF_PRESENCE_MODE) == MODE_PERSONS:
            return {} if v.get(CONF_PERSONS) else {CONF_PERSONS: "persons_required"}
        has_phones = bool(v.get(CONF_WIFI_SENSORS)) or any(
            sub.subentry_type == SUBENTRY_PERSON for sub in self.config_entry.subentries.values()
        )
        if has_phones and not v.get(CONF_HOME_NETWORKS):
            return {CONF_HOME_NETWORKS: "home_networks_required"}
        return {}


def _check_lock(v: dict[str, Any]) -> dict[str, str]:
    if v.get(CONF_LOCK_DOOR) and not v.get(CONF_LOCK):
        return {CONF_LOCK: "lock_required"}
    return {}


def _check_extras(v: dict[str, Any]) -> dict[str, str]:
    if v.get(CONF_HINT_DOOR) and not (v.get(CONF_HINT_ENTITY) and v.get(CONF_HINT_WINDOWS)):
        return {"base": "hint_incomplete"}
    return {}


# ---------------------------------------------------------------- sensor subentry


class SensorSubentryFlow(ConfigSubentryFlow):
    """Add or change an alarm sensor: entity and type, then its behaviour."""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._reconfigure = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_basics(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        self._reconfigure = True
        self._values = {CONF_NAME: subentry.title, **subentry.data}
        return await self.async_step_basics()

    async def async_step_basics(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"other": ""}
        if user_input is not None:
            own_id = self._get_reconfigure_subentry().subentry_id if self._reconfigure else None
            other = duplicate_sensor(self._get_entry(), str(user_input[CONF_ENTITY]), own_id)
            if other is not None:
                errors[CONF_ENTITY] = "already_configured"
                placeholders["other"] = other
        if user_input is not None and not errors:
            if user_input.get(CONF_TYPE) != self._values.get(CONF_TYPE):
                # new type: start with its defaults
                for key in (CONF_USE_ENTRY, CONF_USE_EXIT, CONF_AUTO_BYPASS, CONF_ALLOW_OPEN):
                    self._values.pop(key, None)
            self._values.update(user_input)
            name = str(user_input.get(CONF_NAME, "") or "").strip()
            if not name:
                state = self.hass.states.get(str(user_input[CONF_ENTITY]))
                name = state.name if state else str(user_input[CONF_ENTITY])
            self._values[CONF_NAME] = name
            return await self.async_step_behavior()
        values = {**self._values, **(user_input or {})}
        schema = vol.Schema(
            {
                _opt(CONF_NAME, values): TextSelector(),
                vol.Required(CONF_ENTITY, default=values.get(CONF_ENTITY)): _entity(
                    ["binary_sensor", "input_boolean"]
                ),
                vol.Required(CONF_TYPE, default=values.get(CONF_TYPE, TYPE_WINDOW)): _choice(
                    SENSOR_TYPES, "sensor_type"
                ),
            }
        )
        return self.async_show_form(
            step_id="basics",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_behavior(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        if user_input is not None:
            for key in (CONF_ONLY_UNAVAILABLE, CONF_ARM_COVER, CONF_CAMERA_PRESET):
                self._values.pop(key, None)
            self._values.update(_clean(user_input))
            data = {k: v for k, v in self._values.items() if k != CONF_NAME}
            title = str(self._values[CONF_NAME])
            if self._reconfigure:
                return self.async_update_and_abort(
                    self._get_entry(), self._get_reconfigure_subentry(), title=title, data=data
                )
            return self.async_create_entry(title=title, data=data)
        v = {
            **SENSOR_DEFAULTS,
            **type_defaults(str(self._values.get(CONF_TYPE, TYPE_WINDOW))),
            **self._values,
        }
        mapping = {
            CONF_USE_ENTRY: "entry_delay",
            CONF_USE_EXIT: "exit_delay",
            CONF_AUTO_BYPASS: "auto_bypass",
            CONF_ALLOW_OPEN: "allow_open",
        }
        fields: dict[Any, Any] = {
            vol.Required(key, default=v.get(key, v.get(default_key))): BooleanSelector()
            for key, default_key in mapping.items()
        }
        fields.update(
            {
                _opt(CONF_ONLY_UNAVAILABLE, v): _entity(),
                _opt(CONF_ARM_COVER, v): _entity(["cover"]),
                _req(CONF_ARM_COVER_POSITION, v, SENSOR_DEFAULTS): _number(CONF_ARM_COVER_POSITION),
                _opt(CONF_CAMERA_PRESET, v): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="behavior",
            data_schema=vol.Schema(fields),
            description_placeholders={"name": str(self._values.get(CONF_NAME, ""))},
        )


# ---------------------------------------------------------------- camera subentry


def _camera_schema(v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=v.get(CONF_NAME, "")): TextSelector(),
            _opt(CONF_CAMERA_ENTITY, v): _entity(["camera"]),
            _list(CONF_PTZ_PAGE_PRESETS, v): _free_list(),
            _opt(CONF_PRIVACY, v): _entity(["switch"]),
            _opt(CONF_PTZ, v): _entity(["select"]),
            _opt(CONF_PTZ_HOME, v): TextSelector(),
            _req(CONF_PRIVACY_DELAY, v, CAMERA_DEFAULTS): _number(CONF_PRIVACY_DELAY),
            _list(CONF_RECORD_SWITCHES, v): _entity(["switch"], True),
            _list(CONF_DETECT_SWITCHES, v): _entity(["switch"], True),
            _opt(CONF_PERSON_SENSOR, v): _entity(["binary_sensor"]),
            _opt(CONF_PERSON_COUNT, v): _entity(["sensor"]),
            _opt(CONF_PERSON_IMAGE, v): _entity(["image", "camera"]),
            _req(CONF_PERSON_PUSH, v, CAMERA_DEFAULTS): BooleanSelector(),
        }
    )


def _garage_schema(hass: HomeAssistant, v: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=v.get(CONF_NAME, "")): TextSelector(),
            vol.Required(CONF_GARAGE_PANEL, default=v.get(CONF_GARAGE_PANEL)): _entity(
                ["alarm_control_panel"]
            ),
            _list(CONF_GARAGE_NETWORKS, v): _free_list(),
            _req(CONF_GARAGE_DELAY, v, GARAGE_DEFAULTS): _number(CONF_GARAGE_DELAY),
            _list(CONF_GARAGE_MOTION, v): _entity(["binary_sensor"], True),
            _list(CONF_GARAGE_TTS, v): _services(hass),
            _opt(CONF_GARAGE_TTS_TEXT, v): TextSelector(),
            _req(CONF_GARAGE_TTS_REPEAT, v, GARAGE_DEFAULTS): _number(CONF_GARAGE_TTS_REPEAT),
            _req(CONF_GARAGE_TTS_STREAM, v, GARAGE_DEFAULTS): SelectSelector(
                SelectSelectorConfig(
                    options=TTS_STREAMS,
                    custom_value=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


class _SimpleSubentryFlow(ConfigSubentryFlow):
    """Subentry with one form for adding and changing."""

    def _schema(self, values: dict[str, Any]) -> vol.Schema:
        raise NotImplementedError

    def _result(self, user_input: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        data = _clean(user_input)
        title = str(data.pop(CONF_NAME, "")).strip()
        return title, data

    def _errors(self, title: str, data: dict[str, Any]) -> dict[str, str]:
        """Field errors of the form (empty: valid)."""
        return {} if title else {CONF_NAME: "name_required"}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            title, data = self._result(user_input)
            if not (errors := self._errors(title, data)):
                return self.async_create_entry(title=title, data=data)
        return self.async_show_form(
            step_id="user", data_schema=self._schema(user_input or {}), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        values = {CONF_NAME: subentry.title, **subentry.data}
        if user_input is not None:
            title, data = self._result(user_input)
            if not (errors := self._errors(title, data)):
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=title, data=data
                )
            values = user_input
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(values), errors=errors
        )


class CameraSubentryFlow(_SimpleSubentryFlow):
    """Camera with privacy mode, preset and detection switches."""

    def _schema(self, values: dict[str, Any]) -> vol.Schema:
        return _camera_schema(values)


class GarageSubentryFlow(_SimpleSubentryFlow):
    """Garage cameras armed by the garage network."""

    def _schema(self, values: dict[str, Any]) -> vol.Schema:
        return _garage_schema(self.hass, values)

    def _errors(self, title: str, data: dict[str, Any]) -> dict[str, str]:
        errors = super()._errors(title, data)
        if data.get(CONF_GARAGE_NETWORKS) and not wifi_sensors_of(self._get_entry()):
            # the garage is switched by the Wi-Fi of the phones
            errors[CONF_GARAGE_NETWORKS] = "wifi_required"
        return errors


class PersonSubentryFlow(_SimpleSubentryFlow):
    """Person whose phone's Wi-Fi connection tells whether they are at home."""

    def _schema(self, values: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=values.get(CONF_NAME, "")): TextSelector(),
                vol.Required(CONF_PERSON_WIFI, default=values.get(CONF_PERSON_WIFI)): _entity(
                    ["sensor"]
                ),
            }
        )
