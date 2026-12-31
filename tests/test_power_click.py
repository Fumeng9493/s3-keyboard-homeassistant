"""End-to-end power behaviour in the compact panel used by the keyboard."""
import json
import unittest

import test_plugin
from test_plugin import Request, HAError, integration
from c5_keyboard_test import custom
from test_composite_feedback import Entity


class PowerClickTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_plugin.HandlerTests.asyncSetUp

    def bind(self, *rows, extra=False, category="media_player"):
        key = "extra_1" if extra else "custom_1"
        mapping = custom.validate(dict(kind="custom", category=category, name="测试",
                                      controls=list(rows)), key_prefix="x" if extra else "c")
        self.entry.data = {key: mapping}
        if extra:
            self.entry.data["device_1"] = "light.lamp"
        for name in ("button.start", "button.stop", "button.toggle", "remote.hub"):
            self.states[name] = Entity(name, "on" if name.startswith("remote.") else "unknown")

    def row(self, key="c1"):
        req = Request(self.user)
        req.query = {"slot": "1", "compact": "1"}
        slots = integration.response_payload(self.hass, self.entry, self.user, req)["slots"]
        return next(x for x in slots[0]["controls"] if x["key"] == key)

    async def send(self, key, status=200, **payload):
        req = Request(self.user, dict(slot=1, option=key, **payload))
        req.query = {"slot": "1", "compact": "1"}
        res = await self.view.post(req, "panel1")
        self.assertEqual(res.status, status, res.text)
        return json.loads(res.body)

    async def click(self, key="c1", status=200):
        # Match the firmware: action uses its available direction, toggle
        # inverts a known state or tries the on direction first.
        row = self.row(key)
        self.assertTrue(row["supported"])
        self.assertIn(row["kind"], ("toggle", "action"))
        current = row.get("requested_value") if row.get("pending") else row.get("value")
        if current is None:
            current = row.get("display_value")
        up = row.get("can_up", True)
        if row["kind"] == "toggle" and type(current) is bool:
            up = not current
        return await self.send(key, status, delta=1 if up else -1)

    def calls(self):
        return [c.args[2].get("command", c.args[2]["entity_id"])
                for c in self.hass.services.async_call.await_args_list]

    @staticmethod
    def pair(label="电源", **kwargs):
        return dict(dict(mode="buttons", label=label, up="button.start", down="button.stop"), **kwargs)

    async def test_no_feedback_on_off_survives_restart(self):
        self.bind(self.pair())
        self.assertIsNone(self.row()["display_value"])
        await self.click()
        row = self.row()
        self.assertEqual((row["kind"], row["value"], row["display_value"], row["state_source"]),
                         ("toggle", None, True, "remote"))
        await integration.async_unload_entry(self.hass, self.entry)
        await integration.async_setup_entry(self.hass, self.entry)
        await self.click()
        await self.click()
        self.assertEqual(self.calls(), ["button.start", "button.stop", "button.start"])

    async def test_extra_label_uses_real_feedback_and_falls_back_only_when_needed(self):
        self.bind(self.pair("开关", feedback="switch.report"), extra=True)
        state = self.states["switch.report"] = Entity("switch.report", "on")
        self.assertEqual(self.row("x1")["kind"], "toggle")
        await self.click("x1")
        self.assertTrue(self.row("x1")["pending"])
        state.value = "off"
        self.assertEqual(self.row("x1")["state_source"], "reported")
        state.value = "unavailable"
        self.assertEqual(self.row("x1")["state_source"], "remote")
        await self.click("x1")
        self.assertIs(self.row("x1")["display_value"], True)
        state.value = "off"  # external remote wins over memory
        self.assertIs(self.row("x1")["display_value"], False)
        await self.click("x1")
        self.assertEqual(self.calls(), ["button.stop", "button.start", "button.start"])

    async def test_feedback_unreadable_and_fresh_on_command_failure(self):
        self.bind(self.pair("投影仪", template="power", feedback="sensor.report"))
        self.states["sensor.report"] = Entity("sensor.report", "1", unit_of_measurement="W")
        self.assertIsNone(self.row()["value"])
        self.hass.services.async_call.side_effect = HAError("failed")
        await self.click(status=409)
        self.assertIsNone(self.row()["display_value"])
        self.hass.services.async_call.side_effect = None
        await self.click()
        self.permissions.check_entity = lambda e, p: p != "control"
        await self.click(status=403)
        self.assertIs(self.row()["display_value"], True)
        self.permissions.check_entity = lambda e, p: True
        await self.click()
        self.assertEqual(self.calls(), ["button.start", "button.start", "button.stop"])

    async def test_renamed_remote_pair_and_control_isolation(self):
        self.bind(dict(label="投影仪", template="power", mode="remote", remote="remote.hub",
                       up_command="start", down_command="stop", remote_device="projector"),
                  dict(label="电视", template="power", mode="buttons", up="remote.hub",
                       down="remote.hub", up_command="start", down_command="stop",
                       up_remote_device="tv", down_remote_device="tv"), extra=True)
        for key in ("x1", "x2", "x1", "x2"):
            await self.click(key)
        self.assertEqual(self.calls(), ["start", "start", "stop", "stop"])

    async def test_switch_pair_uses_both_services_and_switch_feedback(self):
        self.bind(self.pair(up="switch.main", down="switch.main"))
        state = self.states["switch.main"] = Entity("switch.main", "on")
        await self.click()
        state.value = "off"
        await self.click()
        self.assertEqual([c.args[1] for c in self.hass.services.async_call.await_args_list],
                         ["turn_off", "turn_on"])

    async def test_one_command_remains_single_even_if_bound_to_both_sides(self):
        self.bind(dict(label="电源", mode="buttons", single=True, up="button.toggle"),
                  dict(label="开关", mode="buttons", down="button.stop"),
                  dict(label="电源", mode="remote", remote="remote.hub",
                       up_command="power", down_command="power"))
        for key in ("c1", "c2", "c3"):
            self.assertEqual(self.row(key)["kind"], "action")
            await self.click(key)
            await self.click(key)
            self.assertIsNone(self.row(key)["display_value"])
        self.assertEqual(self.calls(), ["button.toggle"] * 2 + ["button.stop"] * 2 + ["power"] * 2)

    async def test_legacy_composite_light_and_climate(self):
        self.bind(self.pair())
        for kind in ("light", "climate"):
            self.entry.data["custom_1"] = dict(name="设备", kind=kind, power_on="remote.hub",
                                              power_off="remote.hub", power_on_command="start",
                                              power_off_command="stop")
            await self.click("power")
            await self.click("power")
            self.entry.data["custom_1"]["power_off_command"] = "start"
            self.assertEqual(self.row("power")["kind"], "action")
            await self.click("power")
            self.assertIsNone(self.row("power")["display_value"])
        self.assertEqual(self.calls(), ["start", "stop", "start"] * 2)

    async def test_boolean_and_delta_clients_send_exactly_one_action(self):
        self.bind(self.pair())
        await self.send("c1", value=False)
        await self.send("c1", delta=3)
        for invalid in (dict(delta=0), dict(value=1), dict(delta=1, value=False), {},
                        dict(delta=None), dict(delta=True)):
            await self.send("c1", 400, **invalid)
        self.assertEqual(self.calls(), ["button.stop", "button.start"])

    async def test_native_power_and_non_power_controls(self):
        self.bind(dict(label="开关", mode="entity", entity="light.lamp", feature="power",
                       feedback="switch.unavailable"),
                  dict(label="电源", mode="entity", entity="light.lamp", feature="brightness"),
                  self.pair("电源", template="volume"), self.pair("风速"), self.pair("温度"),
                  dict(label="电源", mode="readonly", feedback="light.lamp"), extra=True)
        self.assertEqual([self.row("x"+str(i))["kind"] for i in range(1,7)],
                         ["toggle", "number", "relative", "relative", "relative", "readonly"])
        self.assertIs(self.row("x1")["display_value"], True)
        await self.click("x1")
        self.assertEqual(self.hass.services.async_call.await_args.args[1], "turn_off")
        await self.send("x3", delta=3)
        self.assertEqual(self.calls(), ["light.lamp"] + ["button.start"] * 3)

    async def test_offline_direction_cannot_trigger_the_opposite_action(self):
        self.bind(self.pair())
        await self.click()
        self.states["button.stop"].value = "unavailable"
        self.assertEqual(self.row()["kind"], "toggle")
        self.assertFalse(self.row()["can_down"])
        await self.send("c1", 400, value=False)
        await self.send("c1", 400, delta=-1)
        self.assertEqual(self.calls(), ["button.start"])
        self.states["button.stop"].value = "unknown"
        await self.click()
        self.assertEqual(self.calls(), ["button.start", "button.stop"])

    async def test_explicit_memory_opt_out_and_calibrated_initial_value(self):
        self.bind(self.pair(), category="climate")
        self.entry.data["remote_1"] = dict(enabled=False)
        await self.click()
        self.assertEqual(self.row()["state_source"], "unknown")
        self.entry.data["remote_1"] = dict(enabled=True, initial_power="on")
        await self.click()
        self.assertEqual(self.calls(), ["button.start", "button.stop"])

