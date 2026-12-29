"""Fast repository-level regression checks; runtime HA tests are separate."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "pet_manager"


def _flatten_keys(obj: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, value in obj.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            keys |= _flatten_keys(value, full)
        else:
            keys.add(full)
    return keys


class PetManagerRepositoryTests(unittest.TestCase):
    def test_manifest_version_domain_and_standards(self):
        manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["domain"], "pet_manager")
        self.assertEqual(manifest["version"], "0.14.2")
        self.assertIn("frontend", manifest.get("after_dependencies", []))
        self.assertIn("custom_components.pet_manager", manifest.get("loggers", []))

    def test_hacs_json_has_no_deprecated_render_readme(self):
        hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
        self.assertNotIn("render_readme", hacs)

    def test_integration_modules_compile(self):
        expected_modules = {
            "__init__.py",
            "binary_sensor.py",
            "button.py",
            "calendar.py",
            "config_flow.py",
            "const.py",
            "device_tracker.py",
            "diagnostics.py",
            "helpers.py",
            "image.py",
            "models.py",
            "repairs.py",
            "sensor.py",
        }
        actual_modules = {path.name for path in COMPONENT.glob("*.py")}
        self.assertTrue(expected_modules.issubset(actual_modules))
        for path in COMPONENT.glob("*.py"):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    def test_all_platforms_declare_parallel_updates_and_runtime_data(self):
        for platform in (
            "sensor.py",
            "binary_sensor.py",
            "button.py",
            "calendar.py",
            "device_tracker.py",
            "image.py",
        ):
            source = (COMPONENT / platform).read_text(encoding="utf-8")
            self.assertIn("PARALLEL_UPDATES = 0", source, platform)
            self.assertIn("AddConfigEntryEntitiesCallback", source, platform)
            self.assertNotIn("hass.data[DOMAIN]", source, platform)

    def test_services_and_async_setup_standards(self):
        source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        for service in (
            "update_profile",
            "delete_profile",
            "edit_event",
            "delete_event",
            "get_events",
            "get_walk_track",
            "get_map",
            "set_collar",
            "export_summary",
        ):
            self.assertIn(f'"{service}"', source)
            self.assertIn(f"async def {service}", source)
        self.assertIn("add_extra_js_url", source)
        self.assertIn("async_register_static_paths", source)
        self.assertNotIn("register_static_path(", source)
        self.assertIn("async_add_executor_job(card_path.is_file)", source)
        self.assertIn("ServiceValidationError", source)
        self.assertNotIn("vol.Invalid(", source)
        self.assertIn("async_register_admin_service", source)
        self.assertIn("async def async_remove_entry", source)

        helpers_source = (COMPONENT / "helpers.py").read_text(encoding="utf-8")
        self.assertNotIn(".resolve(", helpers_source)

    def test_care_reminders_are_scheduled_and_locked(self):
        source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("_async_check_care_reminders", source)
        self.assertIn("_async_check_pet_care_reminders", source)
        self.assertIn("hour=8, minute=0, second=0", source)
        self.assertIn('"persistent_notification"', source)
        self.assertIn("async with pet.lock:", source)

    def test_dashboard_card_and_vendor_leaflet_exist(self):
        self.assertTrue((COMPONENT / "www" / "pet-manager-card.js").is_file())
        self.assertTrue((COMPONENT / "www" / "vendor" / "leaflet.js").is_file())
        self.assertTrue((COMPONENT / "www" / "vendor" / "leaflet.css").is_file())
        card_source = (COMPONENT / "www" / "pet-manager-card.js").read_text(encoding="utf-8")
        self.assertIn('pet_id: "my_pet"', card_source)
        self.assertIn("get_walk_track", card_source)
        self.assertIn("export_summary", card_source)
        self.assertIn("get_events", card_source)

    def test_translations_and_icons_parity(self):
        strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
        en = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
        fr = json.loads((COMPONENT / "translations" / "fr.json").read_text(encoding="utf-8"))
        icons = json.loads((COMPONENT / "icons.json").read_text(encoding="utf-8"))

        self.assertEqual(_flatten_keys(strings), _flatten_keys(en))
        self.assertEqual(_flatten_keys(strings), _flatten_keys(fr))
        self.assertEqual(strings, en)

        services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
        self.assertEqual(set(services.keys()), set(strings["services"].keys()))
        self.assertEqual(set(services.keys()), set(icons["services"].keys()))

    def test_no_personal_artifacts_remain(self):
        self.assertFalse((ROOT / "1797117130365.png").exists())
        self.assertFalse((ROOT / "dashboard-promenades-django.yaml").exists())
        self.assertTrue((ROOT / "examples" / "dashboard-walks.yaml").is_file())

        forbidden = ("home.django-home.fr", "1797117130365.png", "dashboard-promenades-django.yaml")
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".ico", ".pyc"}:
                continue
            if path.name == "test_repository.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for token in forbidden:
                self.assertNotIn(token, text, f"Found {token} in {path}")

        card = (COMPONENT / "www" / "pet-manager-card.js").read_text(encoding="utf-8")
        self.assertNotIn('"django"', card)

    def test_android_security_and_parity(self):
        manifest = (ROOT / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertNotIn("usesCleartextTraffic", manifest)

        java = (
            ROOT / "android" / "src" / "fr" / "djangohome" / "petmanager" / "MainActivity.java"
        ).read_text(encoding="utf-8")
        self.assertNotIn("home.django-home.fr", java)
        self.assertIn("AndroidKeyStore", java)
        self.assertIn("AES/GCM/NoPadding", java)
        self.assertIn("get_events?return_response", java)
        self.assertIn("complete_care", java)
        self.assertIn("repeat_days", java)
        self.assertIn("offline_queue", java)
        self.assertIn("distance_m", java)

    def test_service_descriptions_include_all_actions(self):
        services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
        for service in (
            "update_profile",
            "delete_profile",
            "edit_event",
            "delete_event",
            "get_events",
            "get_walk_track",
            "get_map",
            "set_collar",
            "export_summary",
            "complete_care",
        ):
            self.assertIn(service, services)


if __name__ == "__main__":
    unittest.main()
