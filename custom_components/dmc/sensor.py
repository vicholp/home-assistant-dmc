"""Sensors for DMC Chile."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    DEGREE,
    PERCENTAGE,
    UnitOfIrradiance,
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_STATION, DOMAIN
from .coordinator import DmcCoordinator

MEASUREMENT = SensorStateClass.MEASUREMENT


@dataclass(frozen=True, kw_only=True)
class DmcSensorDescription(SensorEntityDescription):
    value_key: str


def _desc(name: str, device_class, unit, state_class=MEASUREMENT) -> DmcSensorDescription:
    return DmcSensorDescription(
        key=name,
        value_key=name,
        translation_key=name,
        device_class=device_class,
        native_unit_of_measurement=unit,
        state_class=state_class,
    )


_TEMP = (SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS)
_PRESSURE = (SensorDeviceClass.ATMOSPHERIC_PRESSURE, UnitOfPressure.HPA)
_RAIN = (SensorDeviceClass.PRECIPITATION, UnitOfPrecipitationDepth.MILLIMETERS)
_WIND = (SensorDeviceClass.WIND_SPEED, UnitOfSpeed.KNOTS)

SENSORS: tuple[DmcSensorDescription, ...] = (
    _desc("temperature", *_TEMP),
    _desc("dew_point", *_TEMP),
    _desc("humidity", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    _desc("pressure_station", *_PRESSURE),
    _desc("pressure_sea_level", *_PRESSURE),
    _desc("rain_6h", *_RAIN),
    _desc("rain_24h", *_RAIN),
    _desc("wind_speed", *_WIND),
    _desc("wind_speed_10m_avg", *_WIND),
    _desc("wind_direction", None, DEGREE),
    _desc("solar_radiation", SensorDeviceClass.IRRADIANCE, UnitOfIrradiance.WATTS_PER_SQUARE_METER),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: DmcCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [DmcSensor(coordinator, entry, d) for d in SENSORS]
    entities.append(DmcObservedAtSensor(coordinator, entry))
    async_add_entities(entities)


class _Base(CoordinatorEntity[DmcCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: DmcCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        station = entry.data[CONF_STATION]
        self._attr_unique_id = f"{station}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, station)},
            name=entry.title,
            manufacturer="Dirección Meteorológica de Chile",
            model=f"Estación {station}",
        )


class DmcSensor(_Base):
    entity_description: DmcSensorDescription

    def __init__(self, coordinator, entry, description: DmcSensorDescription) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        # None (field absent or in an unexpected unit) shows as unknown, never as 0.
        return self.coordinator.data.values.get(self.entity_description.value_key)


class DmcObservedAtSensor(_Base):
    _attr_translation_key = "observed_at"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "observed_at")

    @property
    def native_value(self):
        return self.coordinator.data.observed_at
