"""Exercise the options flow and standard controls with HA state and service doubles."""
import copy
import json
import unittest
from unittest.mock import Mock

import test_plugin
from test_plugin import Request, State, flow
from c5_keyboard_test import custom, devices, response_payload


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_plugin.HandlerTests.asyncSetUp

    def state(self, entity, state, **attrs):
        return dict(entity_id=entity, state=state, attributes=attrs)

    async def manager(self):
        self.hass.config_entries.async_update_entry = Mock()
        manager = flow.KeyboardOptionsFlow()
        manager.config_entry = self.entry
        manager.hass = self.hass
        await manager.async_step_init()
        return manager

    async def test_preview_then_save_and_reopen(self):
        original = copy.deepcopy(self.entry.data)
        self.states["remote.ir"] = State("remote.ir", **{
            "ac.target-temperature": 28, "current_temperature": 20, "ac.mode": "cool", "ac.fan-level": 2})
        manager = await self.manager()
        await manager.async_step_add()
        page = await manager.async_step_add(dict(slot="3", name="书房", kind="combined", icon="climate"))
        data = dict(name="书房", state_entity="remote.ir", temperature_attribute="ac.target-temperature")
        payload = page["data_schema"](dict(data, _preview=True))
        self.assertTrue(payload["_preview"])
        page = await manager.async_step_mapping(payload)
        values = {c["key"]: c for c in json.loads(page["description_placeholders"]["preview"])}
        self.assertEqual(values["temperature"]["value"], 28)
        self.assertEqual(values["temperature"]["source_entity"], "remote.ir")
        self.assertIsNone(values["power"]["value"])
        self.hass.services.async_call.assert_not_called()
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.assertEqual(manager._draft, original)
        data.update(temperature_up="remote.ir", temperature_up_command="warmer", remote_device="ac")
        page = await manager.async_step_mapping(page["data_schema"](dict(data, _save_stay=True)))
        self.assertTrue(page["saved"])
        self.entry.options = self.hass.config_entries.async_update_entry.call_args.kwargs["options"]
        self.assertNotIn("_preview", self.entry.options["custom_3"])
        self.assertEqual(self.entry.options["custom_3"]["temperature_up_command"], "warmer")
        page = await (await self.manager()).async_step_slot_3()
        self.assertIn("remote.ir", page["description_placeholders"]["preview"])
        response = await self.view.post(Request(self.user, dict(slot=3, option="temperature", delta=1)), "panel1")
        self.assertEqual(response.status, 200)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("remote", "send_command", dict(entity_id="remote.ir", command="warmer", device="ac")))
        self.assertNotIn("warmer", response.text)
        self.assertNotIn("source_entity", response.text)

    async def test_empty_command_cannot_save_or_send(self):
        manager = await self.manager()
        page = await manager.async_step_add(dict(slot="3", name="灯", kind="combined", icon="light"))
        page = await manager.async_step_mapping(page["data_schema"](dict(name="灯", power_on="remote.ir", _save_stay=True)))
        self.assertEqual(page["errors"]["base"], "invalid_command")
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.hass.services.async_call.assert_not_called()

    async def test_standard_climate_supports_ha_attributes_and_flags(self):
        s = self.state("climate.home", "cool", supported_features=1+8+16+32+128+256,
                       target_temperature="26.5 °C", target_temp_step=.5, current_temperature=23,
                       min_temp=16, max_temp=30, fan_modes=["low", "high"], fan_mode="low",
                       swing_modes=["off", "both"], swing_mode="off", preset_modes=["home", "away"], preset_mode="home")
        controls = {c["key"]: c for c in devices.public(s)}
        self.assertEqual(controls["room_temperature"]["value"], 23)
        self.assertEqual(controls["temperature"]["value"], 26.5)
        for key, service, target in [("temperature", "set_temperature", 27), ("swing", "set_swing_mode", "both"),
                                     ("preset", "set_preset_mode", "away"), ("fan", "set_fan_mode", "high"),
                                     ("power", "turn_on", True)]:
            calls, value = devices.plan(s, key, dict(delta=1))
            self.assertEqual((calls[0][1], value), (service, target))
        s["attributes"].pop("target_temperature")
        with self.assertRaises(ValueError):
            devices.plan(s, "temperature", dict(delta=1))

    async def test_feedback_changes_retire_old_target_and_preserve_new_baseline(self):
        state = self.states["climate.ac"]
        await self.view.post(Request(self.user, dict(slot=1, option="temperature", delta=1)), "panel1")
        state.attrs["temperature"] = 28
        await self.view.post(Request(self.user, dict(slot=1, option="temperature", delta=1)), "panel1")
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["temperature"], 29)
        state.attrs["temperature"] = 27
        response = response_payload(self.hass, self.entry, self.user, Request(self.user))
        item = next(c for c in response["slots"][0]["controls"] if c["key"] == "temperature")
        self.assertFalse(item.get("pending"))
        self.assertEqual(item["display_value"], 27)

    async def test_custom_remote_with_independent_feedback_permissions(self):
        mapping = custom.validate(dict(kind="custom", category="media_player", name="电视", controls=[
            dict(label="音量", mode="remote", remote="remote.tv", up_command="vol_up", down_command="vol_down",
                 feedback="media_player.tv", feedback_attribute="volume_level")]))
        self.entry.data = {"custom_1": mapping}
        self.states.update({"remote.tv": State("remote.tv"), "media_player.tv": State("media_player.tv", volume_level=.25)})
        self.assertEqual(custom.controls(self.hass, mapping)[0]["value"], .25)
        self.permissions.check_entity = lambda e, p: e != "remote.tv" or p != "control"
        response = await self.view.post(Request(self.user, dict(slot=1, option="c1", delta=-1)), "panel1")
        self.assertEqual(response.status, 403)
        self.hass.services.async_call.assert_not_called()
        self.permissions.check_entity = lambda e, p: e != "media_player.tv"
        self.assertNotIn("controls", response_payload(self.hass, self.entry, self.user, Request(self.user))["slots"][0])

    async def test_remote_feedback_does_not_expose_online_state_or_timestamps(self):
        for domain in ("remote", "button", "script"):
            entity = domain + ".tv"
            self.states[entity] = State(entity)
            mapping = custom.validate(dict(kind="custom", name="电视", controls=[
                dict(label="状态", mode="readonly", feedback=entity)]))
            self.assertIsNone(custom.controls(self.hass, mapping)[0]["value"])
        with self.assertRaises(ValueError):
            custom.validate(dict(kind="custom", name="电视", controls=[
                dict(label="状态", mode="readonly", feedback="remote.tv", feedback_attribute="access_token")]))

    async def test_multifunction_feedback_does_not_use_main_state(self):
        self.states["media_player.tv"] = State("media_player.tv", volume_level=.25)
        self.states["cover.study"] = State("cover.study", current_position=43)
        self.states["fan.main"] = State("fan.main", percentage=35)
        mapping = custom.validate(dict(kind="custom", name="读数", controls=[
            dict(label=title, mode="readonly", feedback=entity) for title, entity in [
                ("音量", "media_player.tv"), ("开合度", "cover.study"),
                ("风速", "fan.main"), ("温度", "climate.ac"), ("亮度", "light.lamp")]]))
        self.assertEqual([c["value"] for c in custom.controls(self.hass, mapping)], [25, 43, 35, 24, 50])

    async def test_light_setter_scale_matches_ha_brightness(self):
        from c5_keyboard_test import composite
        mapping = composite.validate_mapping(dict(kind="light", name="台灯",
            brightness_value="number.level", brightness_state="light.lamp"))
        self.states["number.level"] = State("number.level", min=0, max=255, step=1)
        calls, value = composite.plan(self.hass, mapping, "brightness", dict(delta=1))
        self.assertEqual(value, 129)
        self.assertEqual(calls[0][2]["value"], 129)
        self.states["number.level"].attrs["max"] = 100
        self.assertEqual(composite.plan(self.hass, mapping, "brightness", dict(delta=1))[1], 51)

    async def test_other_appliance_capabilities(self):
        for domain, attrs, key, action in [
            ("fan", dict(supported_features=4, direction="forward"), "direction", "set_direction"),
            ("cover", dict(supported_features=128, current_tilt_position=25), "tilt", "set_cover_tilt_position"),
            ("water_heater", dict(supported_features=8), "power", "turn_on"),
            ("media_player", dict(supported_features=1024), "volume", "volume_up")]:
            s = self.state(domain+".example", "on", **attrs)
            self.assertEqual(devices.plan(s, key, dict(delta=1))[0][0][1], action)
            s["attributes"]["supported_features"] = 0
            with self.assertRaises(ValueError):
                devices.plan(s, key, dict(delta=1))
        s = self.state("humidifier.study", "on", humidity=55, current_humidity=47)
        values = {c["key"]: c["value"] for c in devices.public(s)}
        self.assertEqual((values["humidity"], values["measured_humidity"]), (55, 47))


if __name__ == "__main__":
    unittest.main()
