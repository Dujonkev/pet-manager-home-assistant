"""Calendar platform exposing upcoming and recurring pet care events."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import SIGNAL_UPDATE, pet_device_info
from .models import PetManagerConfigEntry, PetRuntimeData

PARALLEL_UPDATES = 0
MAX_RECURRING_PROJECTIONS = 50


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetManagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Pet Manager care calendar entity."""
    async_add_entities([PetCareCalendar(entry, entry.runtime_data)])


def _build_calendar_event(
    record: dict[str, Any], due: date, *, projected: bool = False
) -> CalendarEvent:
    title = str(record.get("title") or "Care")
    if record.get("completed"):
        summary = f"✓ {title}"
    elif projected:
        summary = f"🔁 {title}"
    else:
        summary = title

    parts = []
    if category := record.get("category"):
        parts.append(f"Category: {category}")
    if repeat := record.get("repeat_days"):
        parts.append(f"Repeats every {repeat} days")
    if desc := record.get("description"):
        parts.append(str(desc))
    if note := record.get("note"):
        parts.append(str(note))

    return CalendarEvent(
        summary=summary,
        start=due,
        end=due + timedelta(days=1),
        description="\n".join(parts) if parts else None,
        uid=f"{record.get('id', '')}_{due.isoformat()}",
    )


class PetCareCalendar(CalendarEntity):
    """Calendar exposing scheduled and recurring vet/health/care events."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PetManagerConfigEntry, pet: PetRuntimeData) -> None:
        self.entry = entry
        self.pet = pet
        self._attr_unique_id = f"{entry.data['pet_id']}_care_calendar"
        self._attr_translation_key = "care_calendar"
        self._attr_device_info = pet_device_info(entry.data)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_UPDATE}_{self.entry.data['pet_id']}",
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def event(self) -> CalendarEvent | None:
        """Return the next upcoming (or active/overdue uncompleted) care event."""
        upcoming: list[tuple[date, dict[str, Any]]] = []
        for record in self.pet.records:
            if record.get("type") != "health_event" or record.get("completed"):
                continue
            try:
                due = date.fromisoformat(str(record.get("due_date", ""))[:10])
            except ValueError:
                continue
            upcoming.append((due, record))
        if not upcoming:
            return None
        today = dt_util.now().date()
        upcoming.sort(key=lambda item: item[0])
        # Prefer earliest event from today onward, otherwise earliest overdue event.
        future = [item for item in upcoming if item[0] >= today]
        due, record = future[0] if future else upcoming[0]
        return _build_calendar_event(record, due)

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return all care events (and recurring projections) within the requested range."""
        range_start = dt_util.as_local(start_date).date()
        range_end = dt_util.as_local(end_date).date()
        events: list[CalendarEvent] = []

        for record in self.pet.records:
            if record.get("type") != "health_event":
                continue
            try:
                due = date.fromisoformat(str(record.get("due_date", ""))[:10])
            except ValueError:
                continue

            if due < range_end and (due + timedelta(days=1)) > range_start:
                events.append(_build_calendar_event(record, due))

            # Project future occurrences for uncompleted recurring care events
            repeat = record.get("repeat_days")
            if not record.get("completed") and repeat and int(repeat) > 0:
                step = timedelta(days=int(repeat))
                next_due = due + step
                count = 0
                while next_due < range_end and count < MAX_RECURRING_PROJECTIONS:
                    if (next_due + timedelta(days=1)) > range_start:
                        events.append(_build_calendar_event(record, next_due, projected=True))
                    next_due += step
                    count += 1

        events.sort(key=lambda ev: ev.start)
        return events
