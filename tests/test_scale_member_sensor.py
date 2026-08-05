"""Tests for Wyze Scale family member sensors."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from custom_components.wyzeapi import sensor as sensor_module
from custom_components.wyzeapi.sensor import (
    WyzeScaleMemberLastMeasuredSensor,
    WyzeScaleMemberWeightSensor,
)


@pytest.fixture
def scale_member() -> tuple[SimpleNamespace, SimpleNamespace]:
    """Return a representative scale and pet profile."""
    record = SimpleNamespace(
        weight_kg=12.34,
        measure_ts=1_700_000_000_000,
        measure_type=1,
    )
    member = SimpleNamespace(
        id="pet-123",
        nickname="Pet Profile",
        available=True,
        user_type=3,
        member_type="pet",
        latest_record=record,
    )
    scale = SimpleNamespace(
        mac="WL_SC3.ABCDEF",
        nickname="Bathroom Scale",
        product_model="WL_SC3",
        firmware_ver="1.2.3",
        available=True,
        family_members=[member],
    )
    return scale, member


def test_member_weight_sensor(
    scale_member: tuple[SimpleNamespace, SimpleNamespace],
) -> None:
    """A member weight sensor exposes profile-specific cloud data."""
    scale, member = scale_member

    sensor = WyzeScaleMemberWeightSensor(scale, member)

    assert sensor.unique_id == "WL_SC3.ABCDEF-pet-123-weight"
    assert sensor.name == "Pet Profile Weight"
    assert sensor.available is True
    assert sensor.native_value == 12.34
    assert sensor.device_info["identifiers"] == {("wyzeapi", "WL_SC3.ABCDEF")}
    assert sensor.extra_state_attributes == {
        "attribution": "Data provided by Wyze",
        "device model": "WL_SC3",
        "family_member_id": "pet-123",
        "profile_name": "Pet Profile",
        "user_type": 3,
        "member_type": "pet",
        "measure_ts": 1_700_000_000_000,
        "measure_type": 1,
    }


def test_member_last_measured_sensor(
    scale_member: tuple[SimpleNamespace, SimpleNamespace],
) -> None:
    """A member timestamp sensor converts Wyze milliseconds to UTC."""
    scale, member = scale_member

    sensor = WyzeScaleMemberLastMeasuredSensor(scale, member)

    assert sensor.unique_id == "WL_SC3.ABCDEF-pet-123-last-measured"
    assert sensor.name == "Pet Profile Last Measured"
    assert sensor.native_value.isoformat() == "2023-11-14T22:13:20+00:00"


def test_member_update_replaces_profile(
    scale_member: tuple[SimpleNamespace, SimpleNamespace],
) -> None:
    """Dispatcher updates locate the matching profile by stable member id."""
    scale, member = scale_member
    sensor = WyzeScaleMemberWeightSensor(scale, member)
    sensor.async_write_ha_state = Mock()
    updated_member = SimpleNamespace(
        **{
            **vars(member),
            "latest_record": SimpleNamespace(
                weight_kg=13.0,
                measure_ts=1_700_000_100_000,
                measure_type=1,
            ),
        }
    )
    updated_scale = SimpleNamespace(
        **{**vars(scale), "family_members": [updated_member]}
    )

    sensor.handle_scale_update(updated_scale)

    assert sensor.native_value == 13.0
    sensor.async_write_ha_state.assert_called_once_with()


def test_removed_member_becomes_unavailable(
    scale_member: tuple[SimpleNamespace, SimpleNamespace],
) -> None:
    """A deleted profile does not leak its previous measurement."""
    scale, member = scale_member
    sensor = WyzeScaleMemberWeightSensor(scale, member)
    sensor.async_write_ha_state = Mock()
    updated_scale = SimpleNamespace(**{**vars(scale), "family_members": []})

    sensor.handle_scale_update(updated_scale)

    assert sensor.available is False
    assert sensor.native_value is None


@pytest.mark.asyncio
async def test_member_sensor_subscribes_to_scale_dispatcher(
    scale_member: tuple[SimpleNamespace, SimpleNamespace],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Member sensors receive updates from the scale's updater owner."""
    scale, member = scale_member
    sensor = WyzeScaleMemberWeightSensor(scale, member)
    sensor.hass = Mock()
    sensor.async_on_remove = Mock()
    unsubscribe = Mock()
    dispatcher_connect = Mock(return_value=unsubscribe)
    monkeypatch.setattr(sensor_module, "async_dispatcher_connect", dispatcher_connect)

    await sensor.async_added_to_hass()

    dispatcher_connect.assert_called_once_with(
        sensor.hass,
        "wyzeapi.scale_updated-WL_SC3.ABCDEF",
        sensor.handle_scale_update,
    )
    sensor.async_on_remove.assert_called_once_with(unsubscribe)
