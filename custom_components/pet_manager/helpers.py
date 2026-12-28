"""Pure-Python helpers for Pet Manager (GPS tracking, photo validation, summaries)."""

from __future__ import annotations

import base64
import binascii
import contextlib
from datetime import UTC, date, datetime, timedelta
import math
import re
from typing import Any
import unicodedata

# GPS walk distance tracking thresholds
TRACK_MIN_STEP_M = 10.0  # ignore micro-jitter
TRACK_MAX_ACCURACY_M = 50.0  # ignore inaccurate fixes
TRACK_MAX_POINTS = 2000  # points kept during an active walk
TRACK_ARCHIVE_POINTS = 300  # points kept after downsampling on archive
TRACK_MAX_SPEED_KMH = 50.0  # reject impossible teleport jumps (> 50 km/h)
TRACK_MAX_SHORT_JUMP_M = 500.0  # reject > 500 m single-step jump under 10 s
TRACK_SHORT_JUMP_WINDOW_S = 10.0

MAX_PHOTO_BYTES = 2 * 1024 * 1024
JPEG_MAGIC = b"\xff\xd8\xff"
MAX_EXPOSED_RECORDS = 50
_SAFE_PET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class PhotoValidationError(ValueError):
    """Raised when a profile photo fails security or format validation."""

    def __init__(self, translation_key: str, message: str = "") -> None:
        super().__init__(message or translation_key)
        self.translation_key = translation_key


def slugify_pet_id(value: str) -> str:
    """Create a stable ASCII pet identifier from a display name."""
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_") or "pet"


def normalize_utc(value: datetime) -> datetime:
    """Normalize a naive or aware datetime to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_datetime_utc(value: str | None) -> datetime | None:
    """Parse an ISO-8601 datetime string and normalize it to UTC."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return normalize_utc(parsed)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance in meters between two GPS coordinates."""
    radius = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(a)))


def add_track_point(
    walk: dict[str, Any],
    lat: float,
    lon: float,
    accuracy: float | None = None,
    recorded_at: datetime | None = None,
) -> bool:
    """Append a GPS point to an active walk, filtering noise and teleport jumps."""
    if accuracy is not None and accuracy > TRACK_MAX_ACCURACY_M:
        return False

    now_utc = normalize_utc(recorded_at) if recorded_at is not None else datetime.now(UTC)
    track = walk.setdefault("track", [])
    if track:
        step = haversine_m(track[-1][0], track[-1][1], lat, lon)
        if step < TRACK_MIN_STEP_M:
            return False
        last_ts = parse_datetime_utc(walk.get("_last_point_at"))
        if last_ts is not None:
            elapsed_s = max(0.0, (now_utc - last_ts).total_seconds())
            if elapsed_s < TRACK_SHORT_JUMP_WINDOW_S and step > TRACK_MAX_SHORT_JUMP_M:
                return False
            if elapsed_s >= 1.0 and (step / elapsed_s) * 3.6 > TRACK_MAX_SPEED_KMH:
                return False
        walk["distance_m"] = round(float(walk.get("distance_m", 0)) + step, 1)
    else:
        walk.setdefault("distance_m", 0)

    track.append([round(lat, 6), round(lon, 6)])
    walk["_last_point_at"] = now_utc.isoformat()
    if len(track) > TRACK_MAX_POINTS:
        del track[1 : len(track) - TRACK_MAX_POINTS + 1]
    return True


def add_pet_point(walk: dict[str, Any], lat: float, lon: float, accuracy: float | None) -> bool:
    """Append a collar position, kept apart from the walk itself (no effect on distance)."""
    if accuracy is not None and accuracy > TRACK_MAX_ACCURACY_M:
        return False
    track = walk.setdefault("pet_track", [])
    if track and haversine_m(track[-1][0], track[-1][1], lat, lon) < TRACK_MIN_STEP_M:
        return False
    track.append([round(lat, 6), round(lon, 6)])
    if len(track) > TRACK_MAX_POINTS:
        del track[0]
    return True


def downsample_track(track: list[Any], limit: int = TRACK_ARCHIVE_POINTS) -> list[Any]:
    """Reduce a GPS polyline to at most `limit` evenly spaced points."""
    if len(track) <= limit:
        return list(track)
    step = (len(track) - 1) / (limit - 1)
    return [track[round(i * step)] for i in range(limit)]


def strip_track(record: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of a record without internal or heavy GPS track fields."""
    return {
        k: v for k, v in record.items() if k not in ("track", "pet_track") and not k.startswith("_")
    }


def cap_exposed_records(
    records: list[dict[str, Any]], limit: int = MAX_EXPOSED_RECORDS
) -> list[dict[str, Any]]:
    """Return the most recent lightweight records without GPS coordinate arrays."""
    recent = records[-limit:] if limit > 0 else []
    return [strip_track(record) for record in recent]


def validate_photo_input(photo: str, pet_id: str) -> tuple[str, bytes | None]:
    """Validate a profile photo (base64 JPEG upload or safe URL/local path).

    Performs pure in-memory validation only (no filesystem access on the event loop).
    Returns `(stored_url, raw_jpeg_bytes_or_none)`. For base64 JPEG uploads,
    `stored_url` is `""` because the image is stored privately outside `www`
    and served through the authenticated `image` entity.
    Raises `PhotoValidationError` on invalid or unsafe input.
    """
    if not isinstance(photo, str):
        raise PhotoValidationError("invalid_photo_url", "Photo must be a string.")
    if photo == "":
        return "", None
    if any(ch in photo for ch in ("\x00", "\r", "\n")):
        raise PhotoValidationError("invalid_photo_url", "Control characters are not allowed.")

    if photo.startswith("data:image/jpeg;base64,"):
        payload = photo.split(",", 1)[1]
        try:
            image_bytes = base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error) as err:
            raise PhotoValidationError("invalid_photo_jpeg", "Invalid base64 JPEG.") from err
        if len(image_bytes) > MAX_PHOTO_BYTES:
            raise PhotoValidationError("photo_too_large", "Photo exceeds 2 MB limit.")
        if len(image_bytes) < 3 or image_bytes[:3] != JPEG_MAGIC:
            raise PhotoValidationError("invalid_photo_jpeg", "Decoded bytes are not a valid JPEG.")
        if not isinstance(pet_id, str) or not _SAFE_PET_ID_RE.fullmatch(pet_id):
            raise PhotoValidationError("invalid_photo_path", "Invalid pet identifier for photo.")
        return "", image_bytes

    stripped = photo.strip()
    if stripped.startswith("/local/"):
        if ".." in stripped.split("/"):
            raise PhotoValidationError("invalid_photo_url", "Path traversal is not allowed.")
        return stripped, None
    if stripped.startswith("https://") and len(stripped) > len("https://"):
        return stripped, None

    raise PhotoValidationError(
        "invalid_photo_url",
        "Photo must be a JPEG upload, a /local/ path, or an https:// URL.",
    )


def compute_pet_age(
    birth_date_str: str | None, today: date | None = None
) -> tuple[float | None, dict[str, Any]]:
    """Compute a pet's age in decimal years plus exact (years, months)."""
    if not birth_date_str:
        return None, {}
    try:
        born = date.fromisoformat(str(birth_date_str)[:10])
    except ValueError:
        return None, {}
    ref = today or date.today()
    if born > ref:
        return None, {}

    years = ref.year - born.year
    months = ref.month - born.month
    if ref.day < born.day:
        months -= 1
    if months < 0:
        years -= 1
        months += 12

    decimal_years = round(years + months / 12.0, 1)
    return decimal_years, {
        "years": years,
        "months": months,
        "birth_date": born.isoformat(),
    }


def build_veterinary_summary(
    entry_data: dict[str, Any],
    records: list[dict[str, Any]],
    days: int = 30,
    today: date | None = None,
) -> str:
    """Generate a clean Markdown veterinary summary report for a pet."""
    ref_day = today or date.today()
    cutoff_dt = datetime(ref_day.year, ref_day.month, ref_day.day, tzinfo=UTC) - timedelta(
        days=max(1, days)
    )
    name = entry_data.get("name") or entry_data.get("pet_id") or "Pet"
    species = entry_data.get("species", "other")
    breed = entry_data.get("breed") or "—"
    birth_date = entry_data.get("birth_date") or "—"
    age_val, age_meta = compute_pet_age(entry_data.get("birth_date"), ref_day)
    age_str = (
        f"{age_meta['years']}y {age_meta['months']}m ({age_val} yr)" if age_val is not None else "—"
    )

    lines = [
        f"# Veterinary Summary — {name}",
        f"*Generated on {ref_day.isoformat()} (last {days} days)*",
        "",
        "## Profile",
        f"- **Name:** {name}",
        f"- **Species:** {species}",
        f"- **Breed:** {breed}",
        f"- **Date of birth:** {birth_date}",
        f"- **Age:** {age_str}",
        "",
    ]

    # Weight trend
    weights: list[tuple[datetime, float, str]] = []
    for rec in records:
        if rec.get("type") != "weight":
            continue
        dt = parse_datetime_utc(rec.get("created_at"))
        try:
            val = float(rec.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if dt is not None:
            weights.append((dt, val, str(rec.get("note") or "")))
    weights.sort(key=lambda item: item[0])

    lines.append("## Weight Trend")
    if weights:
        latest_val = weights[-1][1]
        min_val = min(w[1] for w in weights)
        max_val = max(w[1] for w in weights)
        period_weights = [w for w in weights if w[0] >= cutoff_dt]
        lines.append(
            f"- **Latest weight:** {latest_val:.2f} kg ({weights[-1][0].date().isoformat()})"
        )
        lines.append(
            f"- **All-time range:** {min_val:.2f} kg – {max_val:.2f} kg ({len(weights)} records)"
        )
        if len(period_weights) >= 2:
            delta = period_weights[-1][1] - period_weights[0][1]
            sign = "+" if delta > 0 else ""
            lines.append(f"- **{days}-day change:** {sign}{delta:.2f} kg")
        lines.append("")
        lines.append("| Date | Weight (kg) | Note |")
        lines.append("| --- | ---: | --- |")
        for dt, val, note in weights[-10:][::-1]:
            lines.append(f"| {dt.date().isoformat()} | {val:.2f} | {note or '—'} |")
    else:
        lines.append("- No weight measurements recorded.")
    lines.append("")

    # Upcoming & completed care
    upcoming_care: list[tuple[date, dict[str, Any]]] = []
    completed_care: list[tuple[str, dict[str, Any]]] = []
    health_notes: list[tuple[str, str, str]] = []
    for rec in records:
        if rec.get("type") != "health_event":
            continue
        title = str(rec.get("title") or "Care")
        note = " · ".join(
            part
            for part in (
                str(rec.get("description") or "").strip(),
                str(rec.get("note") or "").strip(),
            )
            if part
        )
        if note:
            dt = parse_datetime_utc(rec.get("created_at"))
            stamp = dt.date().isoformat() if dt else str(rec.get("due_date") or "")
            health_notes.append((stamp, title, note))
        if rec.get("completed"):
            done_at = str(rec.get("completed_at") or str(rec.get("created_at") or "")[:10])
            completed_care.append((done_at, rec))
        elif rec.get("due_date"):
            try:
                due = date.fromisoformat(str(rec["due_date"])[:10])
                upcoming_care.append((due, rec))
            except ValueError:
                pass

    upcoming_care.sort(key=lambda item: item[0])
    completed_care.sort(key=lambda item: item[0], reverse=True)

    lines.append("## Upcoming & Overdue Care")
    if upcoming_care:
        for due, rec in upcoming_care:
            status = "OVERDUE" if due < ref_day else "Due"
            repeat = f" (every {rec['repeat_days']} d)" if rec.get("repeat_days") else ""
            lines.append(
                f"- **{due.isoformat()}** [{status}] — {rec.get('title', 'Care')} "
                f"({rec.get('category', 'other')}){repeat}"
            )
    else:
        lines.append("- No pending care scheduled.")
    lines.append("")

    lines.append("## Recent Completed Care")
    if completed_care:
        for done_at, rec in completed_care[:10]:
            lines.append(
                f"- **{done_at}** — {rec.get('title', 'Care')} ({rec.get('category', 'other')})"
            )
    else:
        lines.append("- No completed care recorded.")
    lines.append("")

    # Nutrition & hydration averages over period
    meal_days: dict[date, float] = {}
    water_days: dict[date, float] = {}
    walks_period: list[dict[str, Any]] = []
    for rec in records:
        dt = parse_datetime_utc(rec.get("created_at"))
        if dt is None or dt < cutoff_dt:
            continue
        kind = rec.get("type")
        if kind == "meal":
            with contextlib.suppress(TypeError, ValueError):
                meal_days[dt.date()] = meal_days.get(dt.date(), 0.0) + float(rec.get("value", 0))
        elif kind == "water":
            with contextlib.suppress(TypeError, ValueError):
                water_days[dt.date()] = water_days.get(dt.date(), 0.0) + float(rec.get("value", 0))
        elif kind == "walk":
            walks_period.append(rec)

    lines.append(f"## Nutrition & Activity (Last {days} Days)")
    if meal_days:
        avg_food = sum(meal_days.values()) / len(meal_days)
        lines.append(
            f"- **Daily food average:** {avg_food:.0f} g/day (across {len(meal_days)} logged day(s))"
        )
    else:
        lines.append("- **Daily food average:** No meals logged in period.")
    if water_days:
        avg_water = sum(water_days.values()) / len(water_days)
        lines.append(
            f"- **Daily water average:** {avg_water:.0f} ml/day (across {len(water_days)} logged day(s))"
        )
    else:
        lines.append("- **Daily water average:** No water logged in period.")
    if walks_period:
        total_dur_min = round(sum(int(w.get("duration_seconds") or 0) for w in walks_period) / 60)
        total_dist_km = sum(float(w.get("distance_m") or 0) for w in walks_period) / 1000.0
        total_pee = sum(int(w.get("pee_count") or 0) for w in walks_period)
        total_poop = sum(int(w.get("poop_count") or 0) for w in walks_period)
        lines.append(
            f"- **Walks:** {len(walks_period)} walk(s), {total_dur_min} min total, "
            f"{total_dist_km:.2f} km, {total_pee} pee / {total_poop} poop"
        )
    else:
        lines.append("- **Walks:** No walks logged in period.")
    lines.append("")

    if health_notes:
        lines.append("## Recent Health Notes")
        for stamp, title, note in sorted(health_notes, reverse=True)[:10]:
            lines.append(f"- **{stamp}** — {title}: {note}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"
