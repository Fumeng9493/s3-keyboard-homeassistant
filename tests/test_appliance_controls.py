"""Exercise the same control definitions as standalone and appended rows."""
from types import SimpleNamespace
import unittest

import test_plugin
from c5_keyboard_test import custom, remote_state


class ApplianceControlsTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_plugin.HandlerTests.asyncSetUp

    def put(self, entity, state, **attrs):
        self.states[entity] = SimpleNamespace(
            as_dict=lambda: dict(entity_id=entity, state=state, attributes=attrs)
        )

    def mapping(self, item, prefix="c"):
        config = dict(kind="custom", category="media_player", name="电视", controls=[item])
        return custom.validate(config, key_prefix=prefix)

    def test_renamed_channel_keeps_channel_feedback_and_never_reports_playback(self):
        cfg = self.mapping(dict(label="有线台", mode="buttons", template="channel",
                                up="button.next", feedback="media_player.tv"))
        for attrs, expected in (({"media_channel":23},23), ({"channel_number":8},8), ({},None)):
            self.put("media_player.tv", "playing", **attrs)
            self.assertEqual(custom.controls(self.hass, cfg)[0]["value"], expected)

    def test_extra_volume_steps_use_feedback_but_still_control_original_tv(self):
        self.put("media_player.tv", "playing", supported_features=4, volume_level=.20)
        self.put("sensor.loud", "47", unit_of_measurement="%")
        cfg = self.mapping(dict(label="声音", mode="entity", entity="media_player.tv",
                                feature="volume", feedback="sensor.loud", step=3), "x")
        row, = custom.controls(self.hass, cfg)
        self.assertEqual((row["key"], row["value"], row["step"], row["unit"]), ("x1", 47, 3, "%"))
        calls, value = custom.plan(self.hass, cfg, "x1", {"delta": 2})
        self.assertEqual(value, 53)
        self.assertEqual(calls, [("media_player", "volume_set", {"entity_id": "media_player.tv", "volume_level": .53})])
        self.assertEqual(custom.plan(self.hass, cfg, "x1", {"delta": 1}, pending=98)[1], 100)
        self.assertEqual(custom.plan(self.hass, cfg, "x1", {"delta": -20})[1], 0)
        with self.assertRaises(ValueError):
            custom.plan(self.hass, cfg, "c1", {"delta": 1})
        self.assertEqual(custom.entities(cfg), {"media_player.tv", "sensor.loud"})
        self.permissions.check_entity = lambda entity, policy: entity != "sensor.loud"
        result = custom.slot_payload(self.hass, cfg, 2, self.user, "read")
        self.assertEqual(result["reason"], "not_authorized")
        self.assertNotIn("controls", result)

    def test_missing_feedback_never_shows_tv_state_or_original_volume(self):
        self.put("media_player.tv", "playing", supported_features=4, volume_level=.20)
        for extra in ({}, {"feedback_attribute": "volume_level"}):
            cfg = self.mapping(dict(label="耳机", mode="entity", entity="media_player.tv",
                                    feature="volume", feedback="media_player.amp", **extra))
            self.put("media_player.amp", "on", volume_level=.22)
            self.assertEqual(custom.controls(self.hass, cfg)[0]["value"], 22)
            for state, attrs in (("playing", {}), ("unavailable", {"volume_level": .75})):
                self.put("media_player.amp", state, **attrs)
                row, = custom.controls(self.hass, cfg)
                self.assertIsNone(row["value"])
                self.assertFalse(row["supported"])
                with self.assertRaises(ValueError):
                    custom.plan(self.hass, cfg, "c1", {"delta": 1})

    def test_remote_single_power_and_directional_channel(self):
        self.put("remote.tv", "on")
        self.put("media_player.tv", "playing")
        fields = dict(mode="remote", remote="remote.tv", remote_device="living", feedback="media_player.tv")
        cfg = self.mapping(dict(fields, label="电源", single=True, up_command="power", down_command="old"))
        self.assertNotIn("down_command", cfg["controls"][0])
        row, = custom.controls(self.hass, cfg)
        self.assertEqual((row["kind"], row["can_up"], row["can_down"], row["value"]), ("action", True, False, True))
        self.assertFalse(remote_state.role_for(cfg, row))
        self.assertEqual(custom.plan(self.hass, cfg, "c1", {"delta": 3}),
                         ([("remote", "send_command", {"entity_id": "remote.tv", "command": "power", "device": "living"})], None))
        for body in ({"value": True}, {"delta": -1}, {"delta": 0}, {"delta": True}):
            with self.assertRaises(ValueError):
                custom.plan(self.hass, cfg, "c1", body)
        cfg = self.mapping(dict(fields, label="频道", up_command="ch+", down_command="ch-"))
        self.assertIsNone(custom.controls(self.hass, cfg)[0]["value"])
        self.put("media_player.tv", "playing", media_channel="23")
        self.assertEqual(custom.controls(self.hass, cfg)[0]["value"], 23)
        self.put("media_player.tv", "playing", channel_number=31)
        self.assertEqual(custom.controls(self.hass, cfg)[0]["value"], 31)
        calls, _ = custom.plan(self.hass, cfg, "c1", {"delta": -2})
        self.assertEqual([data["command"] for _, _, data in calls], ["ch-", "ch-"])

    def test_single_button_and_switch(self):
        for target, service in (("button.ok", "press"), ("switch.socket", "toggle")):
            self.put(target, "on")
            cfg = self.mapping(dict(label="确认", mode="buttons", single=True, up=target, down="button.old"))
            self.assertEqual(custom.entities(cfg), {target})
            self.assertEqual(custom.plan(self.hass, cfg, "c1", {"delta": 4}),
                             ([(target.split(".")[0], service, {"entity_id": target})], None))
            with self.assertRaises(ValueError):
                custom.plan(self.hass, cfg, "c1", {"delta": -1})

    def test_readonly_channel_attribute_is_permission_checked(self):
        self.put("media_player.tv", "playing", media_channel="CCTV1")
        cfg = self.mapping(dict(label="当前节目", mode="readonly", feedback="media_player.tv",
                                feedback_attribute="media_channel"), "x")
        row, = custom.controls(self.hass, cfg)
        self.assertEqual((row["value"], row["kind"], row["supported"]), ("CCTV1", "readonly", False))
        self.assertTrue(custom.slot_payload(self.hass, cfg, 1, self.user, "read")["available"])
        with self.assertRaises(ValueError):
            custom.plan(self.hass, cfg, "x1", {"delta": 1})
        self.permissions.check_entity = lambda entity, policy: False
        self.assertFalse(custom.slot_payload(self.hass, cfg, 1, self.user, "read")["available"])

    def test_numeric_protocols_keep_units_and_clamping(self):
        self.put("cover.shade", "open", supported_features=4, current_position=30)
        self.put("fan.bedroom", "on", supported_features=1, percentage=20)
        self.put("number.level", "4", min=0, max=10, step=.5)
        for target, key, step, param, expected in (
            ("light.lamp", "brightness", 7, "brightness_pct", 57),
            ("cover.shade", "position", 8, "position", 38),
            ("fan.bedroom", "percentage", 15, "percentage", 35),
            ("number.level", "value", 1.5, "value", 5.5),
        ):
            with self.subTest(target=target):
                cfg = self.mapping(dict(label="自定", mode="entity", entity=target, feature=key, step=step))
                calls, value = custom.plan(self.hass, cfg, "c1", {"delta": 1})
                self.assertEqual(calls[0][2], {"entity_id": target, param: expected})
                self.assertEqual(value, expected)

    def test_choice_feedback_uses_selected_source(self):
        self.put("media_player.tv", "playing", source="TV", source_list=["TV", "HDMI", "USB"], supported_features=2048)
        self.put("sensor.input", "HDMI")
        cfg = self.mapping(dict(label="切换输入", mode="entity", entity="media_player.tv",
                                feature="source", feedback="sensor.input"))
        calls, value = custom.plan(self.hass, cfg, "c1", {"delta": 1})
        self.assertEqual(value, "TV")
        self.assertEqual(calls[0][2], {"entity_id": "media_player.tv", "source": "TV"})
        self.assertEqual(custom.plan(self.hass, cfg, "c1", {"delta": -1})[1], "USB")
        self.put("sensor.input", "unknown")
        with self.assertRaises(ValueError):
            custom.plan(self.hass, cfg, "c1", {"delta": 1})

    def test_invalid_fields(self):
        row = dict(label="音量", mode="entity", entity="media_player.tv", feature="volume")
        for value in (True, 0, -1, float("nan"), float("inf"), "3", .5):
            with self.assertRaises(ValueError):
                self.mapping(dict(row, step=value))
        for invalid in (
            dict(row, feature="power", step=1),
            dict(row, single=True),
            dict(row, feedback_attribute="volume_level"),
            dict(row, feedback="sensor.volume", feedback_attribute="access_token"),
            dict(label="电源", mode="buttons", single=True, down="button.power"),
            dict(label="电源", mode="remote", single=True, remote="remote.tv", down_command="power"),
        ):
            with self.assertRaises(ValueError):
                self.mapping(invalid)
        with self.assertRaises(ValueError):
            self.mapping(row, "power")
