"""Pure-Python unit tests for Pet Manager core helpers (runs without Home Assistant)."""

from __future__ import annotations

import base64
from datetime import UTC, date, datetime, timedelta
import importlib.util
from pathlib import Path
import tempfile
import unittest

HELPERS_PATH = (
    Path(__file__).resolve().parents[1] / "custom_components" / "pet_manager" / "helpers.py"
)

_spec = importlib.util.spec_from_file_location("pet_manager_helpers", HELPERS_PATH)
assert _spec and _spec.loader
helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helpers)


class PetManagerHelperTests(unittest.TestCase):
    def test_slugify_pet_id(self):
        self.assertEqual(helpers.slugify_pet_id("Chloé & Max"), "chloe_max")
        self.assertEqual(helpers.slugify_pet_id("   "), "pet")

    def test_haversine_known_distance(self):
        # 0.001 deg latitude is ~111.2 m
        dist = helpers.haversine_m(43.5500, 6.9700, 43.5510, 6.9700)
        self.assertGreater(dist, 105.0)
        self.assertLess(dist, 118.0)

    def test_add_track_point_filters_noise_and_gps_jumps(self):
        t0 = datetime(2026, 6, 1, 10, 0, 0, tzinfo=UTC)
        walk: dict = {}

        # First point accepted
        self.assertTrue(
            helpers.add_track_point(walk, 43.5500, 6.9700, accuracy=8.0, recorded_at=t0)
        )
        self.assertEqual(len(walk["track"]), 1)
        self.assertEqual(walk["distance_m"], 0)

        # Inaccurate fix rejected (> 50 m)
        self.assertFalse(
            helpers.add_track_point(
                walk, 43.5510, 6.9700, accuracy=80.0, recorded_at=t0 + timedelta(seconds=30)
            )
        )

        # Micro-jitter rejected (< 10 m)
        self.assertFalse(
            helpers.add_track_point(
                walk, 43.55002, 6.9700, accuracy=5.0, recorded_at=t0 + timedelta(seconds=10)
            )
        )

        # Realistic walking step (~111 m in 60 s = ~6.7 km/h) -> accepted
        self.assertTrue(
            helpers.add_track_point(
                walk, 43.5510, 6.9700, accuracy=5.0, recorded_at=t0 + timedelta(seconds=60)
            )
        )
        self.assertEqual(len(walk["track"]), 2)
        dist_after_valid = walk["distance_m"]
        self.assertGreater(dist_after_valid, 100.0)

        # Teleport speed jump (~556 m in 10 s = ~200 km/h) -> rejected
        self.assertFalse(
            helpers.add_track_point(
                walk, 43.5560, 6.9700, accuracy=10.0, recorded_at=t0 + timedelta(seconds=70)
            )
        )
        # Short-window large jump (~1.1 km in 0.5 s) -> rejected
        self.assertFalse(
            helpers.add_track_point(
                walk, 43.5610, 6.9700, accuracy=10.0, recorded_at=t0 + timedelta(seconds=60.5)
            )
        )
        # Distance unchanged after rejected jumps
        self.assertEqual(walk["distance_m"], dist_after_valid)
        self.assertEqual(len(walk["track"]), 2)

    def test_downsample_track(self):
        pts = [[43.0 + i * 0.001, 6.0] for i in range(500)]
        reduced = helpers.downsample_track(pts, limit=100)
        self.assertEqual(len(reduced), 100)
        self.assertEqual(reduced[0], pts[0])
        self.assertEqual(reduced[-1], pts[-1])

    def test_parse_datetime_utc_handles_naive_and_aware(self):
        naive = helpers.parse_datetime_utc("2026-06-01T10:00:00")
        aware = helpers.parse_datetime_utc("2026-06-01T12:00:00+02:00")
        self.assertIsNotNone(naive)
        self.assertIsNotNone(aware)
        assert naive is not None and aware is not None
        self.assertEqual(naive.tzinfo, UTC)
        self.assertEqual(aware.tzinfo, UTC)
        self.assertEqual((aware - naive).total_seconds(), 0)
        self.assertIsNone(helpers.parse_datetime_utc("not-a-date"))
        self.assertIsNone(helpers.parse_datetime_utc(None))

    def test_validate_photo_input_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            www_dir = Path(tmp) / "pet_manager"
            www_dir.mkdir()

            # Valid JPEG magic bytes
            valid_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 32
            b64_ok = "data:image/jpeg;base64," + base64.b64encode(valid_jpeg).decode()
            url, raw = helpers.validate_photo_input(b64_ok, www_dir, "max")
            self.assertEqual(url, "/local/pet_manager/max.jpg")
            self.assertEqual(raw, valid_jpeg)

            # Empty clears photo
            self.assertEqual(helpers.validate_photo_input("", www_dir, "max"), ("", None))

            # Safe URL prefixes allowed
            self.assertEqual(
                helpers.validate_photo_input("/local/pets/max.jpg", www_dir, "max"),
                ("/local/pets/max.jpg", None),
            )
            self.assertEqual(
                helpers.validate_photo_input("https://example.com/max.jpg", www_dir, "max"),
                ("https://example.com/max.jpg", None),
            )

            # Non-JPEG disguised as JPEG data URI rejected
            fake_svg = b"<svg xmlns='http://www.w3.org/2000/svg'/>"
            b64_fake = "data:image/jpeg;base64," + base64.b64encode(fake_svg).decode()
            with self.assertRaises(helpers.PhotoValidationError) as ctx:
                helpers.validate_photo_input(b64_fake, www_dir, "max")
            self.assertEqual(ctx.exception.translation_key, "invalid_photo_jpeg")

            # Oversized JPEG (> 2 MB) rejected
            huge_jpeg = b"\xff\xd8\xff" + b"\x00" * (2 * 1024 * 1024 + 10)
            b64_huge = "data:image/jpeg;base64," + base64.b64encode(huge_jpeg).decode()
            with self.assertRaises(helpers.PhotoValidationError) as ctx:
                helpers.validate_photo_input(b64_huge, www_dir, "max")
            self.assertEqual(ctx.exception.translation_key, "photo_too_large")

            # Path traversal in pet_id rejected
            with self.assertRaises(helpers.PhotoValidationError) as ctx:
                helpers.validate_photo_input(b64_ok, www_dir, "../escape")
            self.assertEqual(ctx.exception.translation_key, "invalid_photo_path")

            # Unsafe URL schemes & path traversal rejected
            for bad_url in (
                "javascript:alert(1)",
                "data:image/svg+xml;base64,PHN2Zz4=",
                "http://insecure.example.com/a.jpg",
                "file:///etc/passwd",
                "/local/../secrets.yaml",
                "https://example.com/a.jpg\r\nInjected: 1",
            ):
                with self.assertRaises(helpers.PhotoValidationError, msg=bad_url) as ctx:
                    helpers.validate_photo_input(bad_url, www_dir, "max")
                self.assertEqual(ctx.exception.translation_key, "invalid_photo_url")

    def test_cap_exposed_records_bounds_size_and_strips_track(self):
        records = [
            {"id": f"r{i}", "type": "walk", "distance_m": i, "track": [[43.0, 6.0]] * 100}
            for i in range(80)
        ]
        capped = helpers.cap_exposed_records(records, limit=50)
        self.assertEqual(len(capped), 50)
        self.assertEqual(capped[0]["id"], "r30")
        self.assertEqual(capped[-1]["id"], "r79")
        self.assertTrue(all("track" not in rec for rec in capped))

    def test_compute_pet_age(self):
        val, meta = helpers.compute_pet_age("2023-04-15", today=date(2026, 10, 20))
        self.assertEqual(val, 3.5)
        self.assertEqual(meta["years"], 3)
        self.assertEqual(meta["months"], 6)

        # Day of month before birth day subtracts one month
        val2, meta2 = helpers.compute_pet_age("2023-04-25", today=date(2026, 4, 10))
        self.assertEqual(meta2["years"], 2)
        self.assertEqual(meta2["months"], 11)
        self.assertEqual(val2, 2.9)

        # Future or invalid date returns None
        self.assertEqual(helpers.compute_pet_age("2030-01-01", today=date(2026, 1, 1)), (None, {}))
        self.assertEqual(helpers.compute_pet_age("invalid", today=date(2026, 1, 1)), (None, {}))

    def test_build_veterinary_summary_markdown(self):
        today = date(2026, 6, 15)
        entry_data = {
            "pet_id": "max",
            "name": "Max",
            "species": "dog",
            "breed": "Beagle",
            "birth_date": "2022-06-15",
        }
        records = [
            {"type": "weight", "value": 12.0, "created_at": "2026-06-01T08:00:00+00:00"},
            {
                "type": "weight",
                "value": 12.4,
                "created_at": "2026-06-14T08:00:00+00:00",
                "note": "Healthy",
            },
            {"type": "meal", "value": 150, "created_at": "2026-06-14T08:00:00+00:00"},
            {"type": "meal", "value": 150, "created_at": "2026-06-14T18:00:00+00:00"},
            {"type": "water", "value": 400, "created_at": "2026-06-14T12:00:00+00:00"},
            {
                "type": "health_event",
                "category": "vaccine",
                "title": "Rabies booster",
                "due_date": "2026-07-01",
                "repeat_days": 365,
                "created_at": "2026-06-01T10:00:00+00:00",
                "description": "Annual clinic visit",
            },
            {
                "type": "health_event",
                "category": "deworming",
                "title": "Dewormer",
                "due_date": "2026-05-01",
                "completed": True,
                "completed_at": "2026-05-02",
                "created_at": "2026-04-01T10:00:00+00:00",
            },
            {
                "type": "walk",
                "duration_seconds": 1800,
                "distance_m": 2100,
                "pee_count": 2,
                "poop_count": 1,
                "created_at": "2026-06-14T09:00:00+00:00",
            },
        ]
        md = helpers.build_veterinary_summary(entry_data, records, days=30, today=today)
        self.assertIn("# Veterinary Summary — Max", md)
        self.assertIn("Beagle", md)
        self.assertIn("4y 0m", md)
        self.assertIn("+0.40 kg", md)
        self.assertIn("Rabies booster", md)
        self.assertIn("Dewormer", md)
        self.assertIn("300 g/day", md)
        self.assertIn("400 ml/day", md)
        self.assertIn("2.10 km", md)
        self.assertIn("Annual clinic visit", md)


if __name__ == "__main__":
    unittest.main()
