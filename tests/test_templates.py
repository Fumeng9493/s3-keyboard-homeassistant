"""Verify the suggestions against the actual public keyboard control contract."""
import json
import unittest

import test_plugin  # Registers the same minimal HA fixture as the integration tests.
from c5_keyboard_test import composite, devices, icons, templates


class TemplateTests(unittest.TestCase):
    icons = set(icons.ICONS) - {"default"}

    def test_catalogs_fit_keyboard_fields(self):
        self.assertEqual(len(self.icons), 12)
        for icon in self.icons:
            with self.subTest(icon=icon):
                items = templates.catalog(icon)
                self.assertTrue(items)
                self.assertEqual(json.loads(json.dumps(items)), items)
                self.assertEqual(len(items), len({c["id"] for c in items}))
                self.assertEqual(len(items), len({c["label"] for c in items}))
                self.assertTrue(templates.domains(icon))
                self.assertTrue(set(templates.domains(icon)) <= set(devices.DOMAINS))
                for c in items:
                    self.assertRegex(c["id"], r"^[a-z][a-z0-9_]{0,22}$")
                    self.assertTrue(1 <= len(c["label"]) <= 10)
                    self.assertLessEqual(len(c["label"].encode()), 30)
                    self.assertLessEqual(len(c["up_label"]), 8)
                    self.assertLessEqual(len(c["down_label"]), 8)
                    self.assertIs(type(c["single"]), bool)
                    self.assertIsInstance(c["match_up"], list)
                    self.assertIsInstance(c["match_down"], list)
                    self.assertFalse(set(c["match_up"]) & set(c["match_down"]))
                    if c.get("readonly"):
                        self.assertFalse(c["features"] or c["match_up"] or c["match_down"] or c["single"])
                        if "feedback_attribute" in c:
                            self.assertTrue(composite.safe_attribute(c["feedback_attribute"]))
                    else:
                        self.assertTrue(c["up_label"])
                        self.assertEqual(c["single"], not c["down_label"])
                        if c["single"]:
                            self.assertFalse(c["match_down"])

    def test_available_features_are_real(self):
        attrs = dict(supported_features=65535, hvac_modes=["off", "cool", "heat"],
                     fan_modes=["low", "high"], preset_modes=["normal", "sleep"],
                     swing_modes=["off", "vertical"], swing_horizontal_modes=["off", "on"],
                     temperature=24, min_temp=16, max_temp=30, humidity=50,
                     available_modes=["normal", "boost"], operation_list=["eco", "heat"],
                     supported_color_modes=["color_temp"], brightness=120, color_temp_kelvin=3000,
                     min_color_temp_kelvin=2500, max_color_temp_kelvin=6500,
                     current_position=50, current_tilt_position=45, percentage=70,
                     oscillating=False, direction="forward", volume_level=.4, is_volume_muted=False,
                     source_list=["TV", "HDMI"], fan_speed_list=["low", "high"])
        for icon in self.icons:
            for item in templates.catalog(icon):
                for domain, key in item["features"].items():
                    with self.subTest(icon=icon, domain=domain, key=key):
                        self.assertIn(domain, templates.domains(icon))
                        state = dict(entity_id=domain + ".example", state="on", attributes=attrs)
                        options = {c["key"]: c for c in devices.public(state)}
                        self.assertTrue(options[key]["supported"])
                        self.assertEqual(item["single"], options[key]["kind"] == "action")

    def test_tv_channels_are_not_media_tracks(self):
        tv = {c["id"]: c for c in templates.catalog("tv")}
        self.assertTrue(set("power volume channel mute source playback seek nav_vertical "
                            "nav_horizontal track confirm back home menu app".split()) <= set(tv))
        self.assertFalse(tv["channel"]["features"])
        self.assertIn("频道+", tv["channel"]["match_up"])
        self.assertIn("频道-", tv["channel"]["match_down"])
        self.assertEqual(tv["track"]["features"], {"media_player": "track"})
        self.assertEqual(tv["nav_vertical"]["up_label"], "向上")
        self.assertEqual(tv["nav_horizontal"]["up_label"], "向右")
        for key in ("confirm", "back", "home", "menu", "app", "power_toggle", "mute_toggle", "play_toggle"):
            self.assertTrue(tv[key]["single"])
            self.assertFalse(tv[key]["features"])
        self.assertFalse(tv["power"]["single"])
        self.assertEqual(tv["volume"]["features"], {"media_player": "volume"})

    def test_lock_actions_cannot_be_suggested_from_an_entity_name(self):
        for c in templates.catalog("lock"):
            self.assertFalse(c["match_up"] or c["match_down"] or c["features"])

    def test_independent_suggestions_and_unknown_icons(self):
        template = templates.catalog("tv")[0]
        template["match_up"].clear()
        template["features"].clear()
        self.assertTrue(templates.catalog("tv")[0]["match_up"])
        self.assertEqual(templates.catalog("tv")[0]["features"], {"media_player": "power"})
        self.assertFalse(templates.catalog("default"))
        self.assertFalse(templates.domains("unsupported"))


if __name__ == "__main__":
    unittest.main()
