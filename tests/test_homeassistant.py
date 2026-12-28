"""Home Assistant runtime tests for Pet Manager services, platforms, and reminders."""

from __future__ import annotations

import asyncio
import base64
from datetime import timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock

import pytest
import voluptuous as vol

# Ensure the repository root is importable when pytest selects tests/ as rootdir.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from homeassistant.components.image import async_get_image
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.core import Context
    from homeassistant.exceptions import ServiceValidationError, Unauthorized
    from homeassistant.helpers import (
        device_registry as dr,
        entity_registry as er,
        issue_registry as ir,
    )
    from homeassistant.setup import async_setup_component
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

    from custom_components.pet_manager import _async_check_pet_care_reminders
    from custom_components.pet_manager.const import CONF_CARE_NOTIFY_SERVICE, DOMAIN
    from custom_components.pet_manager.device_tracker import (
        MARKER_DAYS,
        PetEventTracker,
        _event_id,
        _recent,
    )
    from custom_components.pet_manager.diagnostics import async_get_config_entry_diagnostics
    from custom_components.pet_manager.sensor import PetEventsSensor
except ModuleNotFoundError as err:
    raise unittest.SkipTest("homeassistant not installed in local environment") from err


@pytest.fixture(autouse=True)
def enable_custom_integrations_fixture(hass, enable_custom_integrations):
    """Allow loading the local custom integration in Home Assistant tests."""
    hass.config.language = "fr"
    yield


async def setup_pet(hass, pet_id="max", name="Max", options=None, extra_data=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=name,
        data={
            "pet_id": pet_id,
            "name": name,
            "species": "dog",
            "kind": "pet",
            **(extra_data or {}),
        },
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def event_sensor(hass, pet_id="max"):
    return next(
        state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("pet_id") == pet_id
        and isinstance(state.attributes.get("records"), list)
    )


def pet_state(hass, suffix, domain="sensor"):
    entity_id = next(eid for eid in hass.states.async_entity_ids(domain) if eid.endswith(suffix))
    return hass.states.get(entity_id)


@pytest.mark.asyncio
async def test_options_flow_loads_and_allows_clearing_entities(hass):
    entry = await setup_pet(hass, options={"tracker": "device_tracker.collar"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    assert result["step_id"] == "init"

    # Submitting empty dict clears previously configured options
    submitted = await hass.config_entries.options.async_configure(result["flow_id"], user_input={})
    assert submitted["type"] == "create_entry"
    assert entry.options == {}


@pytest.mark.asyncio
async def test_reconfigure_flow_updates_pet_profile(hass, monkeypatch):
    entry = await setup_pet(hass, extra_data={"breed": "Beagle"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"

    reload = AsyncMock(wraps=hass.config_entries.async_reload)
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)
    updated = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            "name": "Maxou",
            "species": "dog",
            "breed": "Labrador",
            "birth_date": "2022-05-10",
            "photo": "/local/pets/max.jpg",
        },
    )
    assert updated["type"] == "abort"
    assert updated["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert reload.await_count == 1
    assert entry.data["name"] == "Maxou"
    assert entry.data["breed"] == "Labrador"


@pytest.mark.asyncio
async def test_gps_events_with_same_timestamp_have_distinct_ids():
    first = {"id": "event-one", "created_at": "2026-12-13T10:00:00+01:00", "type": "pee"}
    second = {"id": "event-two", "created_at": "2026-12-13T10:00:00+01:00", "type": "pee"}
    assert _event_id(first) != _event_id(second)


@pytest.mark.asyncio
async def test_gps_markers_in_same_minute_have_distinct_names():
    names = [
        PetEventTracker(
            "max", {"id": created, "created_at": created, "type": "pee"}
        )._attr_translation_placeholders["timestamp"]
        for created in ("2026-12-24T10:55:17.669519+01:00", "2026-12-24T10:55:46.886383+01:00")
    ]
    assert names == ["2026-12-24 10:55:17", "2026-12-24 10:55:46"]


@pytest.mark.asyncio
async def test_event_create_edit_clear_due_date_and_delete(hass):
    await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN,
        "log_meal",
        {"pet_id": "max", "amount_g": 45, "note": "Croquettes"},
        blocking=True,
    )
    record = event_sensor(hass).attributes["records"][-1]
    assert record["type"] == "meal"
    assert record["value"] == 45
    assert record["id"]

    await hass.services.async_call(
        DOMAIN,
        "edit_event",
        {"pet_id": "max", "event_id": record["id"], "note": "Repas du soir"},
        blocking=True,
    )
    edited = next(r for r in event_sensor(hass).attributes["records"] if r["id"] == record["id"])
    assert edited["note"] == "Repas du soir"

    # Clearing due_date on a health event removes the field
    await hass.services.async_call(
        DOMAIN,
        "add_health_event",
        {"pet_id": "max", "category": "vaccine", "title": "Vaccin", "due_date": "2030-06-01"},
        blocking=True,
    )
    care = event_sensor(hass).attributes["records"][-1]
    assert care["due_date"] == "2030-06-01"
    await hass.services.async_call(
        DOMAIN,
        "edit_event",
        {"pet_id": "max", "event_id": care["id"], "due_date": ""},
        blocking=True,
    )
    cleared = next(r for r in event_sensor(hass).attributes["records"] if r["id"] == care["id"])
    assert "due_date" not in cleared

    await hass.services.async_call(
        DOMAIN,
        "delete_event",
        {"pet_id": "max", "event_id": record["id"]},
        blocking=True,
    )
    assert all(r["id"] != record["id"] for r in event_sensor(hass).attributes["records"])


def _read_bytes_if_exists(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _write_bytes_with_parents(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.mark.asyncio
async def test_profile_update_service_and_photo_validation(hass):
    entry = await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN,
        "update_profile",
        {"pet_id": "max", "name": "Max modifié", "breed": "Croisé"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert entry.data["name"] == "Max modifié"
    assert entry.title == "Max modifié"

    # Unsafe photo URL rejected with ServiceValidationError
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "update_profile",
            {"pet_id": "max", "photo": "javascript:alert(1)"},
            blocking=True,
        )

    # Non-JPEG disguised as JPEG rejected
    fake_b64 = "data:image/jpeg;base64," + base64.b64encode(b"<svg/>").decode()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "update_profile",
            {"pet_id": "max", "photo": fake_b64},
            blocking=True,
        )

    # Valid JPEG accepted, stored privately outside www, and served by image entity
    raw_jpeg = b"\xff\xd8\xff\xe0test"
    good_b64 = "data:image/jpeg;base64," + base64.b64encode(raw_jpeg).decode()
    await hass.services.async_call(
        DOMAIN,
        "update_profile",
        {"pet_id": "max", "photo": good_b64},
        blocking=True,
    )
    await hass.async_block_till_done()
    private_photo = Path(hass.config.path("pet_manager", "max.jpg"))
    public_photo = Path(hass.config.path("www", "pet_manager", "max.jpg"))
    assert await hass.async_add_executor_job(_read_bytes_if_exists, private_photo) == raw_jpeg
    assert await hass.async_add_executor_job(_read_bytes_if_exists, public_photo) is None
    assert "photo" not in entry.data

    photo_entity_id = next(
        eid
        for eid in hass.states.async_entity_ids("image")
        if hass.states.get(eid).attributes.get("pet_id") == "max"
    )
    photo_state = hass.states.get(photo_entity_id)
    assert photo_state.state not in ("unknown", "unavailable")
    assert photo_state.attributes["entity_picture"].startswith("/api/image_proxy/")
    served = await async_get_image(hass, photo_entity_id)
    assert served.content == raw_jpeg
    assert served.content_type == "image/jpeg"


@pytest.mark.asyncio
async def test_due_care_reminder_sent_once_even_under_concurrency(hass):
    notify = AsyncMock()
    hass.services.async_register("notify", "test_phone", notify)
    await async_setup_component(hass, "persistent_notification", {})
    await hass.async_block_till_done()
    entry = await setup_pet(hass, options={CONF_CARE_NOTIFY_SERVICE: "notify.test_phone"})

    due = (dt_util.now().date() - timedelta(days=1)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        "add_health_event",
        {"pet_id": "max", "category": "vaccine", "title": "Rappel vaccin", "due_date": due},
        blocking=True,
    )
    await hass.async_block_till_done()
    record = event_sensor(hass).attributes["records"][-1]
    assert record["reminder_sent"] is True
    notify.assert_awaited_once()
    assert notify.await_args.args[0].data["title"].startswith("Pet Manager")

    # Concurrent reminder checks must not duplicate notifications.
    # Les attributs d'état sont une copie : on réarme le soin dans les données de l'intégration.
    stored = next(r for r in entry.runtime_data.records if r["id"] == record["id"])
    stored["reminder_sent"] = False
    notify.reset_mock()
    await asyncio.gather(
        _async_check_pet_care_reminders(hass, entry.runtime_data, dt_util.now()),
        _async_check_pet_care_reminders(hass, entry.runtime_data, dt_util.now()),
    )
    notify.assert_awaited_once()


@pytest.mark.asyncio
async def test_walk_sensor_binary_sensor_and_buttons(hass):
    await setup_pet(hass)

    def walk_sensor():
        return next(
            state
            for state in hass.states.async_all("sensor")
            if state.attributes.get("pet_id") == "max" and "walk_active" in state.attributes
        )

    assert walk_sensor().state == "idle"
    assert walk_sensor().attributes["walk_active"] is False
    assert pet_state(hass, "promenade_active", "binary_sensor").state == "off"

    # Trigger start_walk via button platform
    start_btn = next(
        eid
        for eid in hass.states.async_entity_ids("button")
        if eid.endswith("demarrer_la_promenade")
    )
    await hass.services.async_call("button", "press", {"entity_id": start_btn}, blocking=True)
    await hass.async_block_till_done()

    state = walk_sensor()
    assert state.state == "active"
    assert state.attributes["walk_active"] is True
    assert state.attributes["started_at"]
    assert pet_state(hass, "promenade_active", "binary_sensor").state == "on"


@pytest.mark.asyncio
async def test_entities_are_grouped_under_one_device_per_pet(hass):
    entry = await setup_pet(hass)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert (DOMAIN, "max") in device.identifiers
    assert device.name == "Max"
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert entities
    assert all(entity.device_id == device.id for entity in entities)


@pytest.mark.asyncio
async def test_shared_devices_cleanup_and_repairs(hass):
    hass.states.async_set("sensor.croquettes", "42", {"unit_of_measurement": "%"})
    entry = await setup_pet(
        hass,
        pet_id="laya",
        name="Laya",
        options={
            "shared_feeder_remaining": "sensor.croquettes",
            "shared_fountain_level": "sensor.missing_fountain",
        },
    )
    linked = [
        s
        for s in hass.states.async_all("sensor")
        if s.attributes.get("pet_manager_pet_id") == "laya"
    ]
    assert len(linked) == 2

    # Repair issue created for missing linked entity
    issue_reg = ir.async_get(hass)
    assert (
        issue_reg.async_get_issue(
            DOMAIN, f"missing_linked_entity_{entry.entry_id}_shared_fountain_level"
        )
        is not None
    )

    # Clearing option removes orphaned entity from registry and clears repair issue
    hass.config_entries.async_update_entry(entry, options={})
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, "laya_s30d_food_remaining") is None
    assert (
        issue_reg.async_get_issue(
            DOMAIN, f"missing_linked_entity_{entry.entry_id}_shared_fountain_level"
        )
        is None
    )


@pytest.mark.asyncio
async def test_potty_accepts_coordinates_from_phone_and_get_walk_track(hass):
    await setup_pet(hass)
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    await hass.services.async_call(
        DOMAIN,
        "log_potty",
        {
            "pet_id": "max",
            "potty_type": "pee",
            "latitude": 43.55,
            "longitude": 6.97,
            "gps_accuracy": 12,
            "source": "Application Android",
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    track_resp = await hass.services.async_call(
        DOMAIN, "get_walk_track", {"pet_id": "max"}, blocking=True, return_response=True
    )
    assert track_resp["active"] is True
    assert len(track_resp["potty_events"]) == 1
    assert track_resp["potty_events"][0]["latitude"] == 43.55
    assert len(track_resp["track"]) == 1


@pytest.mark.asyncio
async def test_diagnostics_hide_personal_content(hass):
    entry = await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN,
        "log_meal",
        {"pet_id": "max", "amount_g": 80, "note": "Croquettes secrètes"},
        blocking=True,
    )
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    await hass.services.async_call(
        DOMAIN,
        "log_potty",
        {"pet_id": "max", "potty_type": "pee", "latitude": 43.55, "longitude": 6.97},
        blocking=True,
    )
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["records"]["by_type"]["meal"] == 1
    assert diag["active_walk"] is not None
    text = str(diag)
    assert "Croquettes secrètes" not in text
    assert "43.55" not in text


@pytest.mark.asyncio
async def test_walk_distance_is_tracked_and_archived(hass):
    hass.states.async_set(
        "device_tracker.phone",
        "not_home",
        {"latitude": 43.5500, "longitude": 6.9700, "gps_accuracy": 5},
    )
    await setup_pet(hass, options={"walk_location": "device_tracker.phone"})
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    # ~111 m north, then an inaccurate position ignored
    hass.states.async_set(
        "device_tracker.phone",
        "not_home",
        {"latitude": 43.5510, "longitude": 6.9700, "gps_accuracy": 5},
    )
    await hass.async_block_till_done()
    hass.states.async_set(
        "device_tracker.phone",
        "not_home",
        {"latitude": 43.5600, "longitude": 6.9700, "gps_accuracy": 500},
    )
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "max"}, blocking=True)
    walk = event_sensor(hass).attributes["records"][-1]
    assert walk["type"] == "walk"
    assert 100 < walk["distance_m"] < 125
    assert "track" not in walk
    distance = pet_state(hass, "distance_promenades_7_jours")
    assert 0.1 < float(distance.state) < 0.125
    weekly = pet_state(hass, "promenades_7_jours")
    assert weekly.state == "1"


@pytest.mark.asyncio
async def test_daily_food_water_age_and_export_summary(hass):
    await setup_pet(hass, extra_data={"birth_date": "2023-01-15"})
    await hass.services.async_call(
        DOMAIN, "log_meal", {"pet_id": "max", "amount_g": 120}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, "log_meal", {"pet_id": "max", "amount_g": 80}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, "log_water", {"pet_id": "max", "amount_ml": 250}, blocking=True
    )
    await hass.async_block_till_done()

    assert float(pet_state(hass, "nourriture_aujourd_hui").state) == 200.0
    assert float(pet_state(hass, "eau_aujourd_hui").state) == 250.0
    assert float(pet_state(hass, "age").state) > 0

    summary = await hass.services.async_call(
        DOMAIN, "export_summary", {"pet_id": "max", "days": 30}, blocking=True, return_response=True
    )
    assert "# Veterinary Summary — Max" in summary["markdown"]
    assert "200 g/day" in summary["markdown"]
    assert "250 ml/day" in summary["markdown"]


@pytest.mark.asyncio
async def test_calendar_and_care_overdue_binary_sensor(hass):
    await setup_pet(hass)
    yesterday = (dt_util.now().date() - timedelta(days=1)).isoformat()
    await hass.services.async_call(
        DOMAIN,
        "add_health_event",
        {
            "pet_id": "max",
            "category": "deworming",
            "title": "Vermifuge",
            "due_date": yesterday,
            "repeat_days": 30,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    assert pet_state(hass, "soin_en_retard", "binary_sensor").state == "on"
    cal = pet_state(hass, "calendrier_des_soins", "calendar")
    assert cal is not None
    assert cal.attributes.get("message") == "Vermifuge"


@pytest.mark.asyncio
async def test_last_potty_sensor_and_marker_picture(hass):
    await setup_pet(hass)
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    await hass.services.async_call(
        DOMAIN,
        "log_potty",
        {"pet_id": "max", "potty_type": "poop", "latitude": 43.55, "longitude": 6.97},
        blocking=True,
    )
    await hass.async_block_till_done()
    last = pet_state(hass, "dernier_caca")
    assert last.state not in ("unknown", "unavailable")
    assert last.attributes["minutes_since"] == 0
    assert pet_state(hass, "dernier_pipi").state == "unknown"
    tracker = next(
        s for s in hass.states.async_all("device_tracker") if s.attributes.get("pet_id") == "max"
    )
    assert tracker.attributes["entity_picture"] == "/pet_manager/markers/poop.svg"


@pytest.mark.asyncio
async def test_recurring_care_is_rescheduled_when_completed(hass):
    await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN,
        "add_health_event",
        {
            "pet_id": "max",
            "category": "deworming",
            "title": "Vermifuge",
            "due_date": "2030-01-01",
            "repeat_days": 90,
        },
        blocking=True,
    )
    care = event_sensor(hass).attributes["records"][-1]
    assert pet_state(hass, "prochain_soin").state == "2030-01-01"
    await hass.services.async_call(
        DOMAIN,
        "complete_care",
        {"pet_id": "max", "event_id": care["id"], "done_date": "2030-01-02"},
        blocking=True,
    )
    records = event_sensor(hass).attributes["records"]
    done = next(r for r in records if r["id"] == care["id"])
    assert done["completed"] is True
    following = records[-1]
    assert following["due_date"] == "2030-04-02"
    assert following["repeat_days"] == 90
    assert pet_state(hass, "prochain_soin").state == "2030-04-02"


@pytest.mark.asyncio
async def test_periodic_refresh_and_daily_reminder_run_in_event_loop(hass):
    await setup_pet(hass)
    now = dt_util.now()
    async_fire_time_changed(hass, now + timedelta(minutes=6))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, now.replace(hour=8, minute=0, second=0) + timedelta(days=1))
    await hass.async_block_till_done()
    assert pet_state(hass, "promenades_7_jours").state == "0"


@pytest.mark.asyncio
async def test_only_recent_potty_markers_are_kept():
    now = dt_util.utcnow()
    old = {
        "id": "old",
        "type": "pee",
        "created_at": (now - timedelta(days=MARKER_DAYS + 1)).isoformat(),
    }
    new = {
        "id": "new",
        "type": "poop",
        "created_at": (now - timedelta(days=1)).isoformat(),
    }
    naive = {
        "id": "naive",
        "type": "pee",
        "created_at": (now - timedelta(hours=2)).replace(tzinfo=None).isoformat(),
    }
    undated = {"id": "undated", "type": "pee"}
    kept = {e["id"] for e in _recent([old, new, naive, undated], now)}
    assert kept == {"new", "naive", "undated"}


@pytest.mark.asyncio
async def test_get_events_and_sensor_records_cap(hass):
    await setup_pet(hass)
    for i in range(60):
        await hass.services.async_call(
            DOMAIN, "log_meal", {"pet_id": "max", "amount_g": 40 + i}, blocking=True
        )
    sensor_state = event_sensor(hass)
    assert sensor_state.state == "60"
    assert len(sensor_state.attributes["records"]) == 50
    assert sensor_state.attributes["total_records"] == 60
    assert sensor_state.attributes["truncated"] is True

    all_events = await hass.services.async_call(
        DOMAIN,
        "get_events",
        {"pet_id": "max", "type": "meal", "limit": 100},
        blocking=True,
        return_response=True,
    )
    assert all_events["total"] == 60
    assert len(all_events["events"]) == 60


@pytest.mark.asyncio
async def test_journal_is_not_recorded_but_stays_readable(hass):
    await setup_pet(hass)
    state = event_sensor(hass)
    assert "records" in state.attributes
    assert "records" in state.state_info["unrecorded_attributes"]
    assert "records" in PetEventsSensor._unrecorded_attributes


@pytest.mark.asyncio
@pytest.mark.parametrize(("language", "expected"), [("fr", "Prochain soin"), ("en", "Next care")])
async def test_sensor_names_are_translated(hass, language, expected):
    hass.config.language = language
    await setup_pet(hass)
    names = {s.attributes.get("friendly_name") for s in hass.states.async_all("sensor")}
    assert f"Max {expected}" in names
    assert all(name and name != "Max" for name in names)


@pytest.mark.asyncio
async def test_last_meal_and_walk_time_today(hass):
    entry = await setup_pet(hass)
    registry = er.async_get(hass)

    def by_key(key):
        entity_id = next(
            e.entity_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
            if e.translation_key == key
        )
        return hass.states.get(entity_id)

    assert by_key("last_meal").state == "unknown"
    assert float(by_key("walk_time_today").state) == 0
    await hass.services.async_call(
        DOMAIN, "log_meal", {"pet_id": "max", "amount_g": 150}, blocking=True
    )
    await hass.async_block_till_done()
    assert by_key("last_meal").state not in ("unknown", "unavailable")
    assert by_key("last_meal").attributes["amount_g"] == 150


def add_collar(hass, official=True, standalone=False):
    """Register a Tractive collar as both integrations expose it. Returns the device id."""
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    plus = MockConfigEntry(domain="tractive_plus")
    plus.add_to_hass(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=plus.entry_id, identifiers={("tractive_plus", "ABC")}, name="Max"
    )

    def add(entry, dev, domain, unique_id, object_id):
        return ent_reg.async_get_or_create(
            domain,
            entry.domain,
            unique_id,
            suggested_object_id=object_id,
            config_entry=entry,
            device_id=dev.id,
        ).entity_id

    add(plus, device, "switch", "ABC_plus_live_tracking", "max_live")
    add(plus, device, "sensor", "PET_plus_activity_active_minutes", "max_activity")
    if standalone:
        add(plus, device, "device_tracker", "ABC_plus_tracker", "max_plus")
    if official:
        tractive = MockConfigEntry(domain="tractive")
        tractive.add_to_hass(hass)
        collar = dev_reg.async_get_or_create(
            config_entry_id=tractive.entry_id, identifiers={("tractive", "ABC")}, name="Traceur"
        )
        add(tractive, collar, "device_tracker", "ABC", "collar")
        add(tractive, collar, "sensor", "ABC_battery_level", "collar_battery")
    hass.states.async_set("switch.max_live", "off")
    return device.id


def move(hass, entity_id, latitude, longitude=6.97, accuracy=5):
    hass.states.async_set(
        entity_id,
        "not_home",
        {"latitude": latitude, "longitude": longitude, "gps_accuracy": accuracy},
    )


async def walk_track(hass):
    return await hass.services.async_call(
        DOMAIN, "get_walk_track", {"pet_id": "max"}, blocking=True, return_response=True
    )


@pytest.mark.asyncio
async def test_tractive_plus_collar_is_linked_and_live_during_walks(hass):
    device_id = add_collar(hass)
    calls = []
    for service in ("turn_on", "turn_off"):
        hass.services.async_register("switch", service, lambda call: calls.append(call))
    move(hass, "device_tracker.collar", 43.55)
    hass.states.async_set("sensor.collar_battery", "87", {"unit_of_measurement": "%"})
    await setup_pet(hass, options={"tractive_device": device_id})
    assert pet_state(hass, "batterie_du_traceur").state == "87.0"

    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    await hass.async_block_till_done()
    assert [(c.service, c.data["entity_id"]) for c in calls] == [("turn_on", "switch.max_live")]
    move(hass, "device_tracker.collar", 43.551)
    await hass.async_block_till_done()
    got = await walk_track(hass)
    assert got["pet_position"]["latitude"] == 43.551
    assert got["pet_position"]["battery"] == "87"
    assert len(got["track"]) == len(got["pet_track"]) == 2
    walk_state = next(s for s in hass.states.async_all("sensor") if "walk_active" in s.attributes)
    assert not {"track", "pet_track", "_live_switch"} & set(walk_state.attributes)

    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "max"}, blocking=True)
    await hass.async_block_till_done()
    assert calls[-1].service == "turn_off"
    got = await walk_track(hass)
    assert got["active"] is False
    assert got["pet_position"] is None
    assert len(got["pet_track"]) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("option", "state"), [(False, "off"), (True, "on")])
async def test_live_tracking_is_left_alone(hass, option, state):
    device_id = add_collar(hass)
    hass.states.async_set("switch.max_live", state)
    calls = []
    for service in ("turn_on", "turn_off"):
        hass.services.async_register("switch", service, lambda call: calls.append(call))
    await setup_pet(hass, options={"tractive_device": device_id, "tractive_live": option})
    for service in ("start_walk", "end_walk"):
        await hass.services.async_call(DOMAIN, service, {"pet_id": "max"}, blocking=True)
    await hass.async_block_till_done()
    assert calls == []


@pytest.mark.asyncio
async def test_walk_starts_even_if_tractive_is_down(hass):
    device_id = add_collar(hass)

    async def fail(call):
        raise RuntimeError("Tractive down")

    hass.services.async_register("switch", "turn_on", fail)
    await setup_pet(hass, options={"tractive_device": device_id})
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    await hass.async_block_till_done()
    assert (await walk_track(hass))["active"] is True


@pytest.mark.asyncio
async def test_standalone_collar_is_refreshed_during_walks(hass):
    device_id = add_collar(hass, official=False, standalone=True)
    updates = []
    entry = await setup_pet(hass, options={"tractive_device": device_id})
    hass.services.async_register("homeassistant", "update_entity", lambda c: updates.append(c.data))
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert updates[0]["entity_id"] in ("device_tracker.max_plus", ["device_tracker.max_plus"])
    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "max"}, blocking=True)
    assert entry.runtime_data.refresh_unsub is None


@pytest.mark.asyncio
async def test_phone_points_draw_the_walk_and_collar_stays_apart(hass):
    device_id = add_collar(hass)
    # Old collar position, 11 km away: it must not count as the start of the walk.
    move(hass, "device_tracker.collar", 43.65)
    await setup_pet(hass, options={"tractive_device": device_id})
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    now = dt_util.utcnow()

    async def send(*points):
        await hass.services.async_call(
            DOMAIN, "add_walk_points", {"pet_id": "max", "points": list(points)}, blocking=True
        )

    def point(latitude, seconds):
        return {
            "latitude": latitude,
            "longitude": 6.97,
            "gps_accuracy": 6,
            "recorded_at": (now - timedelta(seconds=seconds)).isoformat(),
        }

    # Sent out of order: 3 points, about 222 m in total.
    await send(point(43.552, 0), point(43.550, 200), point(43.551, 100))
    got = await walk_track(hass)
    assert [p[0] for p in got["track"]] == [43.55, 43.551, 43.552]
    assert 215 < got["distance_m"] < 230
    move(hass, "device_tracker.collar", 43.5525)
    await hass.async_block_till_done()
    got = await walk_track(hass)
    assert len(got["track"]) == 3
    assert got["pet_track"][-1][0] == 43.5525

    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "max"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await send(point(43.553, 0))


@pytest.mark.asyncio
@pytest.mark.parametrize("plus_state", ["unknown", "unavailable"])
async def test_collar_sound_and_light(hass, plus_state):
    device_id = add_collar(hass)
    ent_reg = er.async_get(hass)
    official = ent_reg.async_get("device_tracker.collar")
    for platform, dev, unique_id, name in (
        ("tractive_plus", device_id, "ABC_plus_buzzer_control", "plus_buzzer"),
        ("tractive_plus", device_id, "ABC_plus_led_control", "plus_led"),
        ("tractive", official.device_id, "PET_buzzer", "buzzer"),
        ("tractive", official.device_id, "PET_led", "led"),
    ):
        ent_reg.async_get_or_create(
            "switch", platform, unique_id, suggested_object_id=name, device_id=dev
        )
        hass.states.async_set(f"switch.{name}", plus_state if "plus" in name else "off")
    calls = []
    for service in ("turn_on", "turn_off"):
        hass.services.async_register("switch", service, lambda call: calls.append(call))
    await setup_pet(hass, options={"tractive_device": device_id, "tractive_live": False})

    async def set_collar(**data):
        await hass.services.async_call(
            DOMAIN, "set_collar", {"pet_id": "max", **data}, blocking=True
        )

    # The official state is pushed by the collar; Tractive Plus takes the orders when it can.
    prefix = "plus_" if plus_state == "unknown" else ""
    await set_collar(buzzer=True)
    await set_collar(led=False)
    assert [(c.service, c.data["entity_id"]) for c in calls] == [
        ("turn_on", f"switch.{prefix}buzzer"),
        ("turn_off", f"switch.{prefix}led"),
    ]
    hass.states.async_set("switch.buzzer", "on")
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    assert (await walk_track(hass))["collar"] == {
        "buzzer": True,
        "led": False,
        "live": False,
    }
    got = await hass.services.async_call(DOMAIN, "get_map", {}, blocking=True, return_response=True)
    assert got["pets"][0]["collar"] == {
        "buzzer": True,
        "led": False,
        "live": False,
    }

    with pytest.raises(vol.Invalid):
        await set_collar()
    for name in ("buzzer", "plus_buzzer"):
        hass.states.async_set(f"switch.{name}", "unavailable")
    assert (await walk_track(hass))["collar"]["buzzer"] is None
    with pytest.raises(ServiceValidationError):
        await set_collar(buzzer=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["night", "day", "option_off", "by_hand"])
async def test_light_is_automatic_at_night_in_known_zones(hass, monkeypatch, case):
    monkeypatch.setattr("custom_components.pet_manager.is_up", lambda hass: case == "day")
    device_id = add_collar(hass)
    er.async_get(hass).async_get_or_create(
        "switch",
        "tractive_plus",
        "ABC_plus_led_control",
        suggested_object_id="led",
        device_id=device_id,
    )
    hass.states.async_set("switch.led", "off")
    calls = []
    for service in ("turn_on", "turn_off"):
        hass.services.async_register("switch", service, lambda call: calls.append(call.service))
    options = {"tractive_device": device_id, "tractive_live": False}
    entry = await setup_pet(
        hass, options={**options, "tractive_light": False} if case == "option_off" else options
    )
    for name, latitude in (("home", 43.55), ("parc", 43.56)):
        hass.states.async_set(
            f"zone.{name}", "0", {"latitude": latitude, "longitude": 6.97, "radius": 50}
        )

    async def at(latitude):
        move(hass, "device_tracker.collar", latitude)
        await hass.async_block_till_done()
        return calls

    await at(43.55)
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "max"}, blocking=True)
    assert await at(43.555) == []  # at home, then in the street: nothing
    lit = ["turn_on"] if case in ("night", "by_hand") else []
    assert await at(43.56) == lit
    assert await at(43.56055) == lit  # 61 m away: still within the margin
    if case == "by_hand":
        await hass.services.async_call(
            DOMAIN, "set_collar", {"pet_id": "max", "led": True}, blocking=True
        )
        assert await at(43.565) == ["turn_on", "turn_on"]
        return
    off = ["turn_off"] if lit else []
    assert await at(43.565) == lit + off
    assert await at(43.56) == lit + off + lit
    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "max"}, blocking=True)
    await hass.async_block_till_done()
    assert calls == lit + off + lit + off
    assert entry.runtime_data.active_walk is None


@pytest.mark.asyncio
async def test_options_refuse_a_collar_without_position(hass):
    device_id = add_collar(hass, official=False)
    entry = await setup_pet(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"tractive_device": device_id}
    )
    assert result["errors"] == {"tractive_device": "tractive_no_position"}
    result = await hass.config_entries.options.async_configure(flow["flow_id"], {})
    assert result["type"] == "create_entry"


@pytest.mark.asyncio
async def test_map_gives_positions_and_zones_without_a_walk(hass):
    async def get_map():
        return await hass.services.async_call(
            DOMAIN, "get_map", {}, blocking=True, return_response=True
        )

    device_id = add_collar(hass)
    await setup_pet(hass, options={"tractive_device": device_id})
    hass.states.async_set(
        "zone.jardin",
        "0",
        {"latitude": 43.56, "longitude": 6.98, "radius": 45, "friendly_name": "Jardin"},
    )
    assert (await get_map())["pets"] == [
        {"pet_id": "max", "position": None, "collar": {"live": False}}
    ]

    move(hass, "device_tracker.collar", 43.55)
    got = await get_map()
    assert got["pets"][0]["position"]["latitude"] == 43.55
    assert got["pets"][0]["position"]["gps_accuracy"] == 5
    zones = {z["name"]: z for z in got["zones"]}
    assert zones["Jardin"] == {
        "name": "Jardin",
        "latitude": 43.56,
        "longitude": 6.98,
        "radius": 45.0,
        "home": False,
    }
    assert sum(z["home"] for z in got["zones"]) == 1


@pytest.mark.asyncio
async def test_legacy_www_photo_migrated_on_setup_and_deleted_on_remove_entry(hass):
    legacy_photo = Path(hass.config.path("www", "pet_manager", "max.jpg"))
    private_photo = Path(hass.config.path("pet_manager", "max.jpg"))
    await hass.async_add_executor_job(private_photo.unlink, True)
    raw_jpeg = b"\xff\xd8\xff\xe0migrated"
    await hass.async_add_executor_job(_write_bytes_with_parents, legacy_photo, raw_jpeg)

    entry = await setup_pet(hass, extra_data={"photo": "/local/pet_manager/max.jpg"})
    assert await hass.async_add_executor_job(_read_bytes_if_exists, legacy_photo) is None
    assert await hass.async_add_executor_job(_read_bytes_if_exists, private_photo) == raw_jpeg
    assert "photo" not in entry.data

    photo_entity_id = next(
        eid
        for eid in hass.states.async_entity_ids("image")
        if hass.states.get(eid).attributes.get("pet_id") == "max"
    )
    served = await async_get_image(hass, photo_entity_id)
    assert served.content == raw_jpeg

    # Removing the config entry from the integrations page cleans up the private photo
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.async_add_executor_job(_read_bytes_if_exists, private_photo) is None


@pytest.mark.asyncio
async def test_profile_services_require_admin(hass):
    from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER

    await setup_pet(hass)
    non_admin = await hass.auth.async_create_user("Non Admin", group_ids=[GROUP_ID_USER])
    admin = await hass.auth.async_create_user("Admin", group_ids=[GROUP_ID_ADMIN])

    # Non-admin users cannot rewrite or delete a pet config entry
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "update_profile",
            {"pet_id": "max", "name": "Hacked"},
            blocking=True,
            context=Context(user_id=non_admin.id),
        )
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "delete_profile",
            {"pet_id": "max"},
            blocking=True,
            context=Context(user_id=non_admin.id),
        )

    # Non-admin users can still use regular logging services
    await hass.services.async_call(
        DOMAIN,
        "log_meal",
        {"pet_id": "max", "amount_g": 100},
        blocking=True,
        context=Context(user_id=non_admin.id),
    )

    # Admin users can update and delete profiles
    await hass.services.async_call(
        DOMAIN,
        "update_profile",
        {"pet_id": "max", "name": "Max Admin"},
        blocking=True,
        context=Context(user_id=admin.id),
    )
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN,
        "delete_profile",
        {"pet_id": "max"},
        blocking=True,
        context=Context(user_id=admin.id),
    )
    await hass.async_block_till_done()
    assert hass.config_entries.async_entries(DOMAIN) == []
