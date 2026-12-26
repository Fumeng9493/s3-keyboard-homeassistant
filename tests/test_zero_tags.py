"""Exercise every standard device with no user-defined tags, using HA doubles."""
from enum import IntFlag
import copy
import json
import unittest

import test_editor
import test_plugin
from c5_keyboard_test import devices, icons, control


# Keyboard category, HA entity, state, attributes, operation, service, arguments.
# Distinct entity IDs isolate pending command state for categories sharing a domain.
CASES = [
    ("climate", "climate.bedroom", "cool",
     dict(hvac_modes=["off", "cool", "heat"], temperature=24, min_temp=16, max_temp=30,
          target_temp_step=1, supported_features=1),
     "temperature", "set_temperature", dict(temperature=25)),
    ("light", "light.desk", "on", dict(brightness=128, supported_color_modes=["brightness"]),
     "brightness", "turn_on", dict(brightness_pct=55)),
    ("media_player", "media_player.speaker", "playing", dict(volume_level=0.4, supported_features=4),
     "volume", "volume_set", dict(volume_level=0.45)),
    ("cover", "cover.blind", "open", dict(current_position=35, supported_features=4),
     "position", "set_cover_position", dict(position=40)),
    ("fan", "fan.desk", "on", dict(percentage=30, percentage_step=10, supported_features=1),
     "percentage", "set_percentage", dict(percentage=40)),
    ("switch", "switch.wall", "off", {}, "power", "turn_on", {}),
    ("socket", "switch.plug", "off", {}, "power", "turn_on", {}),
    ("tv", "media_player.tv", "on", dict(source="HDMI", source_list=["TV", "HDMI", "USB"],
                                        supported_features=2048),
     "source", "select_source", dict(source="TV")),
    ("lock", "lock.test", "unlocked", {}, "lock", "lock", {}),
    ("vacuum", "vacuum.cleaner", "cleaning", dict(supported_features=4),
     "pause", "pause", {}),
    ("humidity", "humidifier.room", "on", dict(humidity=55, min_humidity=30, max_humidity=80),
     "humidity", "set_humidity", dict(humidity=60)),
    ("temperature", "sensor.room", "22.5", dict(unit_of_measurement="°C"), "state", None, {}),
    ("temperature", "water_heater.bath", "eco", dict(temperature=45, min_temp=30, max_temp=65,
                                                       supported_features=1),
     "temperature", "set_temperature", dict(temperature=46)),
    ("switch", "input_boolean.demo", "off", {}, "power", "turn_on", {}),
    ("switch", "scene.demo", "unknown", {}, "execute", "turn_on", {}),
    ("switch", "script.demo", "off", {}, "execute", "turn_on", {}),
    ("switch", "button.demo", "unknown", {}, "execute", "press", {}),
    ("switch", "input_button.demo", "unknown", {}, "execute", "press", {}),
    ("switch", "automation.demo", "off", {}, "power", "turn_on", {}),
    ("switch", "binary_sensor.demo", "off", {}, "state", None, {}),
    *[("switch", domain + ".demo", "b", dict(options=["a", "b", "c"]),
       "option", "select_option", dict(option="c")) for domain in ("select", "input_select")],
    *[("temperature", domain + ".demo", "7", dict(min=0, max=10, step=1),
       "value", "set_value", dict(value=8)) for domain in ("number", "input_number")],
]


class StandardState(test_plugin.State):
    def __init__(self, entity, state, attrs):
        super().__init__(entity, **attrs)
        self.state = state

    def as_dict(self):
        return dict(super().as_dict(), state=self.state)


class EmptyStandardTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_plugin.HandlerTests.asyncSetUp
    manager = test_editor.EditorTests.manager
    commit = test_editor.EditorTests.commit
    slot = test_editor.EditorTests.slot
    turn = test_editor.EditorTests.turn

    def test_category_and_domain_coverage(self):
        self.assertEqual({r[0] for r in CASES}, set(icons.ICONS) - {"default"})
        self.assertEqual({r[1].split(".")[0] for r in CASES}, set(devices.DOMAINS))

    async def add_without_tags(self, icon, entity):
        manager = await self.manager()
        page = await manager.async_step_add()
        form = dict(slot="3", name="测试设备", icon=icon, kind="standard", entity=entity, _next=True)
        page = await manager.async_step_add(page["data_schema"](form))
        self.assertEqual(page["step_id"], "standard")
        self.assertEqual(test_editor.editor_data(page)["base"], [])
        editor = dict(items=[], base=[], order=[], names={})
        save = page["data_schema"](dict(_editor=editor, _save_stay=True))
        self.commit(await manager.async_step_standard(save))

    async def check_devices(self, *, upgrade):
        for icon, entity, state, attrs, key, service, args in CASES:
            with self.subTest(icon=icon, entity=entity):
                self.hass.services.async_call.reset_mock()
                self.states[entity] = StandardState(entity, state, attrs)
                self.entry.options = {}
                if upgrade:
                    self.entry.options = dict(self.entry.data, device_3=entity, icon_3=icon,
                        alias_3="测试设备", extra_3=dict(kind="custom", name="附加项",
                        category="custom", controls=[], editor=dict(base=[], order=[], names={})))
                else:
                    await self.add_without_tags(icon, entity)

                saved = copy.deepcopy(self.entry.options)
                manager = await self.manager()
                menu = await manager.async_step_slot_3()
                info = menu["description_placeholders"]
                self.assertNotEqual(info.get("preview_problem"), "设备不可用")
                preview = json.loads(info["preview"])
                self.assertTrue(preview)
                self.assertEqual({c["source_entity"] for c in preview}, {entity})
                data = test_editor.editor_data(await manager.async_step_configure())
                self.assertEqual(data["items"], [])
                self.assertEqual(data.get("base"), [])

                slot = await self.slot(3)
                self.assertTrue(slot["available"])
                self.assertEqual(slot["entity_id"], entity)
                control = {c["key"]: c for c in slot["controls"]}[key]
                self.assertIn((control["label"], control["value"]),
                              [(c["label"], c["value"]) for c in preview])
                self.assertEqual(self.entry.options, saved)
                self.hass.services.async_call.assert_not_called()
                if service is None:
                    self.assertEqual(control["kind"], "readonly")
                    self.assertFalse(control["supported"])
                    self.assertEqual(control["value"], state)
                    await self.turn(3, key, status=400)
                    self.hass.services.async_call.assert_not_called()
                else:
                    self.assertTrue(control["supported"])
                    await self.turn(3, key)
                    self.hass.services.async_call.assert_awaited_once()
                    self.assertEqual(self.hass.services.async_call.call_args.args,
                                     (entity.split(".")[0], service, dict(entity_id=entity, **args)))

    async def test_existing_empty_layout_recovers_without_resaving(self):
        await self.check_devices(upgrade=True)

    async def test_add_save_and_reopen_without_tags(self):
        await self.check_devices(upgrade=False)

    def test_ha_feature_masks_include_enums_not_invalid_values(self):
        class Fan(IntFlag):
            SPEED = 1
            OFF = 16
            ON = 32

        flags = Fan.ON | Fan.OFF | Fan.SPEED
        fan = StandardState("fan.demo", "on", dict(supported_features=flags, percentage=40))
        controls = {c["key"]:c for c in devices.public(fan.as_dict())}
        self.assertTrue(controls["power"]["can_down"] and controls["power"]["can_up"])
        self.assertTrue(controls["percentage"]["supported"])
        for invalid in (True, -1, "1", 1.0, None):
            self.assertEqual(control.flags({"supported_features":invalid}), 0)

    async def test_media_buttons_match_preview_and_stop_when_offline(self):
        media = "media_player.screen"
        self.states[media] = StandardState(media, "on", dict(supported_features=0))
        self.states["button.prev"] = StandardState("button.prev", "unknown", {})
        await self.add_without_tags("tv", media)
        self.entry.options.update(media_3={"previous":"button.prev"},labels_3={"power":"主电源"})
        slot = await self.slot(3)
        menu = await (await self.manager()).async_step_slot_3()
        preview = json.loads(menu["description_placeholders"]["preview"])
        self.assertEqual([c["label"] for c in slot["controls"]], [c["label"] for c in preview])
        self.assertIn("主电源", [c["label"] for c in preview])
        self.assertIn("选集", [c["label"] for c in preview])
        await self.turn(3,"track")
        self.hass.services.async_call.assert_awaited_once()
        self.states[media].state = "unavailable"
        await self.turn(3,"track",status=400)
        self.assertFalse((await self.slot(3))["available"])
        self.states[media].state = "on"
        self.states.pop("button.prev")
        self.assertNotIn("track", [c["key"] for c in (await self.slot(3))["controls"]])
        await self.turn(3,"track",status=400)
        self.hass.services.async_call.assert_awaited_once()

    async def test_independent_action_when_main_entity_disappears(self):
        self.states["button.home"] = StandardState("button.home", "unknown", {})
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_configure()
        data = dict(items=[test_editor.action("独立动作")],base=[],order=["x1"],names={})
        saved = page["data_schema"](dict(_editor=data, _save_stay=True))
        self.commit(await manager.async_step_standard(saved))
        self.states.pop("light.lamp")
        self.assertTrue((await self.slot(2))["available"])
        await self.turn(2, "x1")
        self.states.pop("button.home")
        self.assertFalse((await self.slot(2))["available"])
        await self.turn(2, "x1",status=400)
        self.hass.services.async_call.assert_awaited_once()
