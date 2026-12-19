"""Home Assistant runtime tests for Pet Manager services and reminders."""
from datetime import timedelta
from pathlib import Path
import sys
from unittest.mock import AsyncMock

import pytest

# Ensure the repository root is importable when pytest selects tests/ as rootdir.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pet_manager.const import DOMAIN, CONF_CARE_NOTIFY_SERVICE
from custom_components.pet_manager.device_tracker import _event_id


@pytest.fixture(autouse=True)
def enable_custom_integrations_fixture(hass, enable_custom_integrations):
    """Allow loading the local custom integration in Home Assistant tests."""
    hass.config.language = "fr"  # les identifiants attendus viennent des noms français
    yield


async def setup_pet(hass, options=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Django",
        data={"pet_id": "django", "name": "Django", "species": "dog", "kind": "pet"},
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def event_sensor(hass):
    return next(
        state for state in hass.states.async_all("sensor")
        if state.attributes.get("pet_id") == "django"
        and isinstance(state.attributes.get("records"), list)
    )


@pytest.mark.asyncio
async def test_options_flow_loads_without_constructor_error(hass):
    entry = await setup_pet(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    assert result["step_id"] == "init"


@pytest.mark.asyncio
async def test_gps_events_with_same_timestamp_have_distinct_ids():
    first = {"id": "event-one", "created_at": "2026-12-13T10:00:00+01:00", "type": "pee"}
    second = {"id": "event-two", "created_at": "2026-12-13T10:00:00+01:00", "type": "pee"}
    assert _event_id(first) != _event_id(second)


@pytest.mark.asyncio
async def test_event_create_edit_delete_services(hass):
    await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN, "log_meal",
        {"pet_id": "django", "amount_g": 45, "note": "Croquettes"},
        blocking=True,
    )
    record = event_sensor(hass).attributes["records"][-1]
    assert record["type"] == "meal"
    assert record["value"] == 45
    assert record["id"]

    await hass.services.async_call(
        DOMAIN, "edit_event",
        {"pet_id": "django", "event_id": record["id"], "note": "Repas du soir"},
        blocking=True,
    )
    edited = next(r for r in event_sensor(hass).attributes["records"] if r["id"] == record["id"])
    assert edited["note"] == "Repas du soir"

    await hass.services.async_call(
        DOMAIN, "delete_event",
        {"pet_id": "django", "event_id": record["id"]},
        blocking=True,
    )
    assert all(r["id"] != record["id"] for r in event_sensor(hass).attributes["records"])


@pytest.mark.asyncio
async def test_profile_update_service(hass):
    entry = await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN, "update_profile",
        {"pet_id": "django", "name": "Django modifié", "breed": "Croisé"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert entry.data["name"] == "Django modifié"
    assert entry.title == "Django modifié"


@pytest.mark.asyncio
async def test_due_care_reminder_creates_persistent_and_mobile_notification(hass):
    notify = AsyncMock()
    hass.services.async_register("notify", "test_phone", notify)
    await async_setup_component(hass, "persistent_notification", {})
    await hass.async_block_till_done()
    await setup_pet(hass, {CONF_CARE_NOTIFY_SERVICE: "notify.test_phone"})

    due = (dt_util.now().date() - timedelta(days=1)).isoformat()
    await hass.services.async_call(
        DOMAIN, "add_health_event",
        {"pet_id": "django", "category": "vaccine", "title": "Rappel vaccin", "due_date": due},
        blocking=True,
    )
    await hass.async_block_till_done()
    record = event_sensor(hass).attributes["records"][-1]

    reminded = next(r for r in event_sensor(hass).attributes["records"] if r["id"] == record["id"])
    assert reminded["reminder_sent"] is True
    notify.assert_awaited_once()
    assert notify.await_args.args[0].data["title"].startswith("Pet Manager")


@pytest.mark.asyncio
async def test_walk_sensor_exposes_pet_id_for_card(hass):
    await setup_pet(hass)
    def walk_sensor():
        return next(
            state for state in hass.states.async_all("sensor")
            if state.attributes.get("pet_id") == "django" and "walk_active" in state.attributes
        )
    assert walk_sensor().attributes["walk_active"] is False
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    await hass.async_block_till_done()
    state = walk_sensor()
    assert state.attributes["walk_active"] is True
    assert state.attributes["started_at"]
    assert state.attributes["events"] == []


@pytest.mark.asyncio
async def test_entities_are_grouped_under_one_device_per_pet(hass):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    entry = await setup_pet(hass)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert (DOMAIN, "django") in device.identifiers
    assert device.name == "Django"
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert entities
    assert all(entity.device_id == device.id for entity in entities)


@pytest.mark.asyncio
async def test_shared_devices_are_available_for_every_pet(hass):
    hass.states.async_set("sensor.croquettes", "42", {"unit_of_measurement": "%"})
    entry = MockConfigEntry(
        domain=DOMAIN, title="Laya",
        data={"pet_id": "laya", "name": "Laya", "species": "cat", "kind": "pet"},
        options={"shared_feeder_remaining": "sensor.croquettes"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    linked = [
        s for s in hass.states.async_all("sensor")
        if s.attributes.get("pet_manager_pet_id") == "laya"
    ]
    assert len(linked) == 1
    assert linked[0].state == "42.0"


@pytest.mark.asyncio
async def test_potty_accepts_coordinates_from_the_phone(hass):
    await setup_pet(hass)
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "log_potty",
        {"pet_id": "django", "potty_type": "pee", "latitude": 43.55, "longitude": 6.97,
         "gps_accuracy": 12, "source": "Application Android"},
        blocking=True,
    )
    await hass.async_block_till_done()
    walk = next(
        s for s in hass.states.async_all("sensor")
        if s.attributes.get("pet_id") == "django" and "walk_active" in s.attributes
    )
    event = walk.attributes["events"][0]
    assert event["latitude"] == 43.55
    assert event["longitude"] == 6.97
    assert event["gps_accuracy"] == 12
    assert event["location_entity"] == "Application Android"


@pytest.mark.asyncio
async def test_diagnostics_hide_personal_content(hass):
    from custom_components.pet_manager.diagnostics import async_get_config_entry_diagnostics

    entry = await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN, "log_meal", {"pet_id": "django", "amount_g": 80, "note": "Croquettes secrètes"}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "log_potty", {"pet_id": "django", "potty_type": "pee", "latitude": 43.55, "longitude": 6.97},
        blocking=True,
    )
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["records"]["by_type"]["meal"] == 1
    assert diag["active_walk"] is not None
    text = str(diag)
    assert "Croquettes secrètes" not in text
    assert "43.55" not in text


def pet_state(hass, suffix):
    entity_id = next(
        eid for eid in hass.states.async_entity_ids("sensor")
        if eid.endswith(suffix)
    )
    return hass.states.get(entity_id)


@pytest.mark.asyncio
async def test_walk_distance_is_tracked_and_archived(hass):
    hass.states.async_set("device_tracker.phone", "not_home", {"latitude": 43.5500, "longitude": 6.9700, "gps_accuracy": 5})
    await setup_pet(hass, {"walk_location": "device_tracker.phone"})
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    # ~111 m vers le nord, puis une position imprécise ignorée
    hass.states.async_set("device_tracker.phone", "not_home", {"latitude": 43.5510, "longitude": 6.9700, "gps_accuracy": 5})
    await hass.async_block_till_done()
    hass.states.async_set("device_tracker.phone", "not_home", {"latitude": 43.5600, "longitude": 6.9700, "gps_accuracy": 500})
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "django"}, blocking=True)
    walk = event_sensor(hass).attributes["records"][-1]
    assert walk["type"] == "walk"
    assert 100 < walk["distance_m"] < 125
    assert "track" not in walk  # pas exposé dans l'état
    distance = pet_state(hass, "distance_promenades_7_jours")
    assert 0.1 < float(distance.state) < 0.125
    weekly = pet_state(hass, "promenades_7_jours")
    assert weekly.state == "1"


@pytest.mark.asyncio
async def test_last_potty_sensor_and_marker_picture(hass):
    await setup_pet(hass)
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "log_potty",
        {"pet_id": "django", "potty_type": "poop", "latitude": 43.55, "longitude": 6.97},
        blocking=True,
    )
    await hass.async_block_till_done()
    last = pet_state(hass, "dernier_caca")
    assert last.state not in ("unknown", "unavailable")
    assert last.attributes["minutes_since"] == 0
    assert pet_state(hass, "dernier_pipi").state == "unknown"
    tracker = next(s for s in hass.states.async_all("device_tracker") if s.attributes.get("pet_id") == "django")
    assert tracker.attributes["entity_picture"] == "/pet_manager/markers/poop.svg"


@pytest.mark.asyncio
async def test_recurring_care_is_rescheduled_when_completed(hass):
    await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN, "add_health_event",
        {"pet_id": "django", "category": "deworming", "title": "Vermifuge", "due_date": "2030-01-01", "repeat_days": 90},
        blocking=True,
    )
    care = event_sensor(hass).attributes["records"][-1]
    assert pet_state(hass, "prochain_soin").state == "2030-01-01"
    await hass.services.async_call(
        DOMAIN, "complete_care",
        {"pet_id": "django", "event_id": care["id"], "done_date": "2030-01-02"},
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
    """Les rafraîchissements programmés ne doivent pas lever d'erreur de thread."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    await setup_pet(hass)
    now = dt_util.now()
    async_fire_time_changed(hass, now + timedelta(minutes=6))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, now.replace(hour=8, minute=0, second=0) + timedelta(days=1))
    await hass.async_block_till_done()
    assert pet_state(hass, "promenades_7_jours").state == "0"


@pytest.mark.asyncio
async def test_only_recent_potty_markers_are_kept():
    from custom_components.pet_manager.device_tracker import MARKER_DAYS, _recent

    now = dt_util.utcnow()
    old = {"id": "old", "type": "pee", "created_at": (now - timedelta(days=MARKER_DAYS + 1)).isoformat()}
    new = {"id": "new", "type": "poop", "created_at": (now - timedelta(days=1)).isoformat()}
    naive = {"id": "naive", "type": "pee", "created_at": (now - timedelta(hours=2)).replace(tzinfo=None).isoformat()}
    undated = {"id": "undated", "type": "pee"}
    kept = {e["id"] for e in _recent([old, new, naive, undated], now)}
    assert kept == {"new", "naive", "undated"}


@pytest.mark.asyncio
async def test_get_events_filters_and_hides_track(hass):
    await setup_pet(hass)
    await hass.services.async_call(
        DOMAIN, "log_meal", {"pet_id": "django", "amount_g": 45}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "start_walk", {"pet_id": "django"}, blocking=True)
    await hass.services.async_call(DOMAIN, "end_walk", {"pet_id": "django"}, blocking=True)

    async def get(**data):
        return await hass.services.async_call(
            DOMAIN, "get_events", {"pet_id": "django", **data},
            blocking=True, return_response=True,
        )

    everything = await get()
    assert everything["total"] == 2
    assert everything["events"][0]["type"] == "walk"  # le plus récent d'abord
    assert "track" not in everything["events"][0]
    assert [e["value"] for e in (await get(type="meal"))["events"]] == [45]
    limited = await get(limit=1)
    assert (limited["total"], len(limited["events"])) == (2, 1)


@pytest.mark.asyncio
async def test_journal_is_not_recorded_but_stays_readable(hass):
    from custom_components.pet_manager.sensor import PetEventsSensor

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
    assert f"Django {expected}" in names
    assert all(name and name != "Django" for name in names)
