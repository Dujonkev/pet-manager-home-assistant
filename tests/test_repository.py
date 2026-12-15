"""Fast repository-level regression checks; runtime HA tests are separate."""
import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "pet_manager"


class PetManagerRepositoryTests(unittest.TestCase):
    def test_manifest_version_and_domain(self):
        manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["domain"], "pet_manager")
        self.assertEqual(manifest["version"], "0.6.0")

    def test_integration_module_compiles(self):
        for path in COMPONENT.glob("*.py"):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    def test_profile_and_event_management_services_exist(self):
        source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        for service in ("update_profile", "delete_profile", "edit_event", "delete_event"):
            self.assertIn(f'"{service}"', source)
            self.assertIn(f"async def {service}", source)

    def test_care_reminders_are_scheduled(self):
        source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("_async_check_care_reminders", source)
        self.assertIn("hour=8, minute=0, second=0", source)
        self.assertIn('"persistent_notification", "create"', source)

    def test_dashboard_card_and_event_sensor_exist(self):
        card = COMPONENT / "www" / "pet-manager-card.js"
        self.assertTrue(card.is_file())
        sensor = (COMPONENT / "sensor.py").read_text(encoding="utf-8")
        self.assertIn("class PetEventsSensor", sensor)

    def test_shared_s30d_and_fountain_entities_are_configured(self):
        config = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
        sensor = (COMPONENT / "sensor.py").read_text(encoding="utf-8")
        # Aucune entité personnelle codée en dur : chaque utilisateur choisit les siennes.
        for entity in ("sensor.s30d_food_remaining", "number.s30d_manual_feed_portions", '"django"'):
            self.assertNotIn(entity, config)
            self.assertNotIn(entity, sensor)
        for entity in ("CONF_SHARED_FEEDER_REMAINING", "CONF_SHARED_FEEDER_BOWL_1", "CONF_SHARED_FEEDER_BOWL_2", "CONF_SHARED_FOUNTAIN_LEVEL"):
            self.assertIn(entity, sensor)
        self.assertIn("CONF_CARE_NOTIFY_SERVICE", config)

    def test_static_card_uses_current_async_http_registration(self):
        source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("async_register_static_paths", source)
        self.assertNotIn("register_static_path(", source)

    def test_service_descriptions_include_management_actions(self):
        import yaml
        services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
        for service in ("update_profile", "delete_profile", "edit_event", "delete_event"):
            self.assertIn(service, services)


if __name__ == "__main__":
    unittest.main()
