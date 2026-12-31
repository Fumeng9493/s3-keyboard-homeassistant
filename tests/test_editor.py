"""Exercise the sidebar's tag editor through real flow schemas and panel requests."""
import copy
import json
import unittest
from types import SimpleNamespace

import voluptuous as vol

import test_plugin
import test_settings
from test_plugin import Request, State


def editor_data(page):
    return json.loads(page["description_placeholders"]["editor"])["data"]


def action(label, entity="button.home"):
    return dict(label=label, mode="buttons", up=entity, single=True)


class EditorTests(unittest.IsolatedAsyncioTestCase):
    manager = test_settings.SettingsTests.manager

    async def asyncSetUp(self):
        await test_plugin.HandlerTests.asyncSetUp(self)
        for entity in ("button.home", "button.back", "remote.tv", "switch.power"):
            self.states[entity] = State(entity)

    def commit(self, page):
        self.assertTrue(page.get("saved"), page.get("errors"))
        update = self.hass.config_entries.async_update_entry
        update.assert_called_once()
        self.entry.options = copy.deepcopy(update.call_args.kwargs["options"])
        self.assertNotIn("_editor", json.dumps(self.entry.options))
        update.reset_mock()

    async def slot(self, number):
        response = await self.view.get(Request(self.user), "panel1")
        self.assertEqual(response.status, 200)
        return json.loads(response.body)["slots"][number-1]

    async def turn(self, slot, option, delta=1, status=200):
        request = Request(self.user, dict(slot=slot, option=option, delta=delta))
        result = await self.view.post(request, "panel1")
        self.assertEqual(result.status, status, result.text)
        return result

    async def add_combined(self, icon="tv"):
        manager = await self.manager()
        page = await manager.async_step_add()
        form = page["data_schema"](dict(slot="3", icon=icon, kind="combined", name="客厅"))
        return manager, await manager.async_step_add(form)

    async def test_mixed_remote_and_button_roundtrip_and_access(self):
        manager, page = await self.add_combined()
        row = dict(label="频道", mode="buttons", up="button.home", down="remote.tv",
                   down_remote_device="screen", feedback="switch.power")
        invalid = dict(_editor=dict(items=[row]), _save_stay=True)
        page = await manager.async_step_custom(page["data_schema"](invalid))
        self.assertEqual(page["errors"]["base"], "invalid_command")
        self.hass.config_entries.async_update_entry.assert_not_called()
        row.update(down_command="previous", up_command="obsolete", up_remote_device="obsolete")
        self.commit(await manager.async_step_custom(page["data_schema"](invalid)))
        reopened = await self.manager()
        await reopened.async_step_slot_3()
        saved, = editor_data(await reopened.async_step_configure())["items"]
        self.assertNotIn("up_command", saved)
        self.assertNotIn("up_remote_device", saved)
        self.assertEqual(saved["down_remote_device"], "screen")
        self.assertEqual(saved["feedback"], "switch.power")
        await self.turn(3, "c1", 1)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("button", "press", {"entity_id":"button.home"}))
        await self.turn(3, "c1", -1)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("remote","send_command",dict(entity_id="remote.tv",command="previous",device="screen")))
        self.permissions.check_entity = lambda e,p: e!="remote.tv" or p!="control"
        await self.turn(3, "c1", -1, 403)
        self.assertEqual(self.hass.services.async_call.await_count, 2)

    async def test_independent_remotes_on_standard_device(self):
        self.states["remote.other"] = State("remote.other")
        row = dict(label="投影", mode="buttons", up="remote.tv", up_command="up", up_remote_device="tv",
                   down="remote.other", down_command="close", down_remote_device="shade")
        self.commit(await self.edit_lamp(dict(base=[],items=[row])))
        for direction, remote, target, cmd in [(1,"remote.tv","tv","up"),(-1,"remote.other","shade","close")]:
            await self.turn(2, "x1", direction)
            self.assertEqual(self.hass.services.async_call.call_args.args,
                             ("remote","send_command",dict(entity_id=remote,device=target,command=cmd)))

    async def test_saved_remote_tags_keep_actions_and_ir_memory_on_resave(self):
        manager,page = await self.add_combined()
        rows = [dict(mode="remote",remote="remote.tv",remote_device="tv",label="音量",
                     up_command="louder",down_command="quieter"),
                dict(mode="remote",remote="remote.tv",label="主页",single=True,up_command="home")]
        self.commit(await manager.async_step_custom(page["data_schema"](
            dict(_editor=dict(items=rows), _save_stay=True))))
        old = copy.deepcopy(self.entry.options["custom_3"]["controls"])
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        data = editor_data(page)
        dual,single = data["items"]
        self.assertEqual((dual["up"],dual["down"]), ("remote.tv","remote.tv"))
        self.assertEqual(dual["down_remote_device"],"tv")
        self.assertTrue(single["single"])
        self.assertNotIn("down",single)
        self.commit(await manager.async_step_custom(page["data_schema"](dict(_editor=data,_save_stay=True))))
        self.assertEqual(self.entry.options["custom_3"]["controls"],old)
        await self.turn(3, "c2", 4)
        self.hass.services.async_call.assert_awaited_once()
        await self.turn(3, "c2", -1, 400)

    async def test_tv_preview_save_reopen_and_actual_commands(self):
        manager, page = await self.add_combined()
        self.assertEqual(page["step_id"], "custom")
        data = dict(primary="light.lamp", remote="remote.tv", remote_device="tv", items=[
            dict(label="频道", mode="remote", template="channel", remote="remote.tv",
                 up_command="next_ch", down_command="prev_ch", remote_device="tv"),
            dict(label="氛围灯", mode="entity", entity="light.lamp", feature="brightness"),
            action("电源", "switch.power")])
        form = dict(name="客厅", _editor=data)
        draft = copy.deepcopy(manager._draft)
        page = await manager.async_step_custom(page["data_schema"](dict(form, _preview=True)))
        preview = json.loads(page["description_placeholders"]["preview"])
        self.assertEqual([(c["key"], c["value"]) for c in preview],
                         [("c1", None), ("c2", 50), ("c3", None)])
        self.assertEqual(editor_data(page), data)
        self.assertEqual(manager._draft, draft)
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.hass.services.async_call.assert_not_called()
        page = await manager.async_step_custom(page["data_schema"](dict(form, _save_stay=True)))
        self.commit(page)
        self.assertNotIn("preview", page["description_placeholders"])
        reopened = await self.manager()
        await reopened.async_step_slot_3()
        saved = editor_data(await reopened.async_step_configure())
        self.assertEqual(saved, editor_data(page))
        self.assertEqual(saved["remote_device"], "tv")
        self.assertEqual(saved["items"][0]["template"], "channel")
        slot = await self.slot(3)
        self.assertEqual(slot["kind"], "media_player")
        self.assertTrue(all(c["custom_label"] for c in slot["controls"]))
        self.assertEqual(slot["controls"][2]["kind"], "action")
        self.assertFalse(slot["controls"][2]["can_down"])
        response = await self.turn(3, "c1", -1)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("remote", "send_command", dict(entity_id="remote.tv", command="prev_ch", device="tv")))
        self.assertNotIn("prev_ch", response.text)
        await self.turn(3, "c2")
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("light", "turn_on", dict(entity_id="light.lamp", brightness_pct=55)))
        await self.turn(3, "c3", -1, 400)
        await self.turn(3, "c3", 4)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("switch", "toggle", dict(entity_id="switch.power")))
        self.assertEqual(self.hass.services.async_call.await_count, 3)

    async def test_reorder_delete_and_move_imported_aliases(self):
        manager, page = await self.add_combined()
        items = [action("主页"), action("返回", "button.back"), action("电源", "switch.power")]
        self.commit(await manager.async_step_custom(page["data_schema"](
            dict(name="电视", _editor=dict(items=items), _save_stay=True))))
        self.entry.options["labels_3"] = {"c1": "主菜单", "c2": "后退"}
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        items = editor_data(page)["items"]
        self.assertEqual([c["label"] for c in items], ["主菜单", "后退", "电源"])
        data = dict(items=[items[2], items[1]])
        self.commit(await manager.async_step_custom(page["data_schema"](
            dict(name="电视", _editor=data, _save_stay=True))))
        controls = (await self.slot(3))["controls"]
        self.assertEqual([(c["key"], c["label"]) for c in controls], [("c1", "电源"), ("c2", "后退")])
        await self.turn(3, "c3", status=400)
        await self.turn(3, "c2")
        self.assertEqual(self.hass.services.async_call.call_args.args, ("button", "press", {"entity_id":"button.back"}))
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_identity()
        self.commit(await manager.async_step_identity(page["data_schema"](
            dict(slot="5", icon="tv", name="移位", _save_stay=True))))
        self.assertFalse((await self.slot(3))["configured"])
        self.assertEqual((await self.slot(5))["controls"], controls)
        manager = await self.manager()
        await manager.async_step_slot_5()
        page = await manager.async_step_remove()
        self.commit(await manager.async_step_remove(page["data_schema"](dict(confirm=True, _save_stay=True))))
        self.assertFalse((await self.slot(5))["configured"])
        await self.turn(5, "c1", status=400)
        self.hass.services.async_call.assert_awaited_once()

    async def test_combined_climate_four_selected_and_preview_extra_feedback(self):
        manager, page = await self.add_combined("climate")
        self.assertEqual(page["step_id"], "mapping")
        items = [dict(mode="readonly", label="设定值", feedback="climate.ac", feedback_attribute="temperature"),
                 action("主页"), action("返回", "button.back"), action("电源", "switch.power")]
        roles = ["power", "mode", "fan", "temperature"]
        form = dict(name="空调", state_entity="climate.ac", _editor=dict(base=roles, items=items))
        invalid = dict(form, _editor=dict(base=roles, items=items+[action("超限")]), _save_stay=True)
        page = await manager.async_step_mapping(page["data_schema"](invalid))
        self.assertEqual(page["errors"]["base"], "control_limit")
        self.assertEqual(editor_data(page), invalid["_editor"])
        page = await manager.async_step_mapping(page["data_schema"](dict(form, _preview=True)))
        preview = json.loads(page["description_placeholders"]["preview"])
        self.assertEqual([c["key"] for c in preview][-4:], ["x1", "x2", "x3", "x4"])
        self.assertEqual(preview[-4]["value"], 24)
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.hass.services.async_call.assert_not_called()
        self.commit(await manager.async_step_mapping(page["data_schema"](dict(form, _save_stay=True))))
        self.assertEqual(len((await self.slot(3))["controls"]), 8)
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["items"][0]["feedback"], "climate.ac")
        await self.turn(3, "x1", status=400)
        await self.turn(3, "x2")
        self.hass.services.async_call.assert_awaited_once()
        self.assertEqual(self.hass.services.async_call.call_args.args, ("button", "press", {"entity_id":"button.home"}))

    async def edit_lamp(self, data):
        manager = await self.manager()
        menu = await manager.async_step_slot_2()
        self.assertIn("configure", menu["menu_options"])
        page = await manager.async_step_configure()
        self.assertEqual(page["step_id"], "standard")
        values = page["data_schema"](dict(_editor=data, _save_stay=True))
        return await manager.async_step_standard(values)

    async def test_standard_add_back_save_and_edit_basic(self):
        manager = await self.manager()
        initial = copy.deepcopy(manager._draft)
        page = await manager.async_step_add()
        self.assertNotIn("editor", page.get("description_placeholders", {}))
        form = dict(slot="3", name="电源", kind="standard", icon="switch", entity="switch.power", _next=True)
        page = await manager.async_step_add(page["data_schema"](form))
        self.assertEqual(page["step_id"], "standard")
        info = json.loads(page["description_placeholders"]["editor"])
        self.assertEqual(info["entity"], "switch.power")
        self.assertEqual(info["icon"], "switch")
        self.assertEqual(manager._draft, initial)
        page = await manager.async_step_standard(page["data_schema"](dict(_nav="back")))
        self.assertEqual(page["step_id"], "add")
        self.assertEqual(manager._draft, initial)
        self.hass.config_entries.async_update_entry.assert_not_called()
        page = await manager.async_step_add(page["data_schema"](form))
        invalid = dict(base=["missing"], items=[action("场景")])
        page = await manager.async_step_standard(page["data_schema"](dict(_editor=invalid, _save_stay=True)))
        self.assertEqual(page["errors"]["base"], "invalid_base")
        self.assertEqual(editor_data(page), invalid)
        self.assertEqual(manager._draft, initial)
        data = dict(base=["power"], items=[action("场景")])
        page = await manager.async_step_standard(page["data_schema"](dict(_editor=data, _save_stay=True)))
        self.commit(page)
        self.assertEqual(self.entry.options["device_3"], "switch.power")
        self.assertEqual(editor_data(page)["items"][0]["label"], "场景")
        before = copy.deepcopy(self.entry.options["extra_3"])
        page = await manager.async_step_standard(page["data_schema"](dict(_nav="back")))
        self.assertEqual(page["step_id"], "edit_device")
        self.assertNotIn("editor", page.get("description_placeholders", {}))
        form.pop("_next")
        page = await manager.async_step_edit_device(page["data_schema"](dict(form, slot="4", name="移位", _save_stay=True)))
        self.commit(page)
        self.assertEqual(self.entry.options["extra_4"], before)
        self.assertNotIn("extra_3", self.entry.options)
        manager = await self.manager()
        await manager.async_step_slot_4()
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["items"][0]["label"], "场景")
        back = await manager.async_step_standard(page["data_schema"](dict(_nav="back")))
        self.assertEqual(back["step_id"], "device")

    async def test_device_name_required_for_new_and_existing_devices(self):
        for step in ("add", "edit_device", "identity"):
            manager = await self.manager()
            if step != "add":
                await manager.async_step_slot_2()
            method = getattr(manager, "async_step_" + step)
            page = await method()
            schema = page["data_schema"]
            values = dict(slot="3" if step=="add" else "2", icon="light")
            if step != "identity":
                values.update(entity="light.lamp" if step=="edit_device" else "switch.power", kind="standard")
            draft = copy.deepcopy(manager._draft)
            for invalid in (values, dict(values, name=""), dict(values, name="灯"*33)):
                with self.assertRaises(vol.Invalid):
                    schema(invalid)
            self.assertEqual(schema(dict(_nav="back")), dict(_nav="back"))
            for invalid in (values, dict(values, name=""), dict(values, name=" 　")):
                result = await method(invalid)
                self.assertTrue(result["errors"])
                self.assertEqual(manager._draft, draft)
            self.hass.config_entries.async_update_entry.assert_not_called()
        manager = await self.manager()
        page = await manager.async_step_add()
        bad = dict(slot="3", name="   ", kind="combined", icon="light")
        self.assertTrue((await manager.async_step_add(page["data_schema"](bad)))["errors"])
        self.hass.config_entries.async_update_entry.assert_not_called()

    async def test_name_only_in_basic_settings_for_legacy_device(self):
        self.entry.options["custom_3"] = dict(kind="climate", name="卧式空调", power_on="button.home")
        self.entry.options["icon_3"] = "climate"
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_edit_device()
        marker = next(k for k in page["data_schema"].schema if k.schema=="name")
        self.assertEqual(marker.description["suggested_value"], "卧式空调")
        args = dict(name="  新空调  ", icon="climate", kind="combined", slot="3", _save_stay=True)
        self.commit(await manager.async_step_edit_device(page["data_schema"](args)))
        self.assertEqual(self.entry.options["custom_3"]["name"], "新空调")
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        self.assertNotIn("name", page["data_schema"].schema)
        args = dict(name="旧页面", power_on="button.home", _editor=dict(base=["power"], items=[]), _save_stay=True)
        page = await manager.async_step_mapping(page["data_schema"](args))
        self.commit(page)
        self.assertNotIn("name", page["data_schema"].schema)
        self.assertEqual(self.entry.options["custom_3"]["name"], "新空调")
        self.assertEqual((await self.slot(3))["name"], "新空调")

    async def test_standard_add_empty_then_add_tag(self):
        manager = await self.manager()
        page = await manager.async_step_add()
        form = dict(slot="3", name="卧室开关", kind="standard", icon="switch", entity="switch.power", _next=True)
        page = await manager.async_step_add(page["data_schema"](form))
        self.assertEqual(editor_data(page), dict(base=[], items=[]))
        empty = dict(base=[], items=[], names={}, order=[])
        page = await manager.async_step_standard(page["data_schema"](dict(_editor=empty, _save_stay=True)))
        self.commit(page)
        self.assertEqual(self.entry.options["device_3"], "switch.power")
        self.assertTrue((await self.slot(3))["configured"])
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], ["power"])
        manager = await self.manager()
        menu = await manager.async_step_slot_3()
        preview, = json.loads(menu["description_placeholders"]["preview"])
        self.assertEqual((preview["key"], preview["source_entity"]), ("power", "switch.power"))
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page), dict(base=[], items=[], order=[]))
        self.assertEqual(json.loads(page["description_placeholders"]["editor"])["aliases"], {})
        data = dict(base=["power"], items=[])
        self.commit(await manager.async_step_standard(page["data_schema"](dict(_editor=data, _save_stay=True))))
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], ["power"])

    async def test_zero_tag_standard_lamp_uses_native_controls_and_empty_editor(self):
        self.commit(await self.edit_lamp(dict(base=["power"], names={"power":"总开关"},
                                             order=["power","x1"], items=[action("场景")])))
        self.commit(await self.edit_lamp(dict(base=[], items=[], names={}, order=[])))
        self.assertEqual(self.entry.options["labels_2"], {})
        self.assertEqual(self.entry.options["extra_2"]["editor"]["base"], [])
        expected = ["power", "brightness", "color_temperature"]
        self.assertEqual([c["key"] for c in (await self.slot(2))["controls"]], expected)
        manager = await self.manager()
        menu = await manager.async_step_slot_2()
        feedback = json.loads(menu["description_placeholders"]["preview"])
        self.assertEqual([c["value"] for c in feedback], [True, 50, 4000])
        self.assertEqual(editor_data(await manager.async_step_configure())["base"], [])
        await self.turn(2, "power",-1)
        self.assertEqual(self.hass.services.async_call.call_args.args, ("light","turn_off",{"entity_id":"light.lamp"}))
        await self.turn(2, "power",1)
        self.assertEqual(self.hass.services.async_call.call_args.args, ("light","turn_on",{"entity_id":"light.lamp"}))
        await self.turn(2, "brightness",1)
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["brightness_pct"], 55)
        await self.turn(2, "color_temperature",-1)
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["color_temp_kelvin"], 3900)
        await self.turn(2, "x1", status=400)
        self.assertEqual(self.hass.services.async_call.await_count,4)
        self.permissions.check_entity = lambda e,p: p!="control"
        await self.turn(2, "power",status=403)
        self.assertEqual(self.hass.services.async_call.await_count,4)

    async def test_saved_empty_light_upgrade_and_explicit_extra_only(self):
        # Reopen an untouched old layout directly, without saving it first.
        self.entry.options = dict(self.entry.data, extra_2=dict(
            kind="custom", name="附加项", category="custom", controls=[],editor={"base":[],"order":[]}))
        self.states["light.lamp"].attrs.update(supported_color_modes={"color_temp"})
        controls = (await self.slot(2))["controls"]
        self.assertTrue(all(c["supported"] for c in controls))
        await self.turn(2, "brightness")
        self.commit(await self.edit_lamp(dict(base=[], items=[action("场景")])))
        self.assertEqual([c["key"] for c in (await self.slot(2))["controls"]], ["x1"])
        await self.turn(2, "power", status=400)
        await self.turn(2, "x1")

    async def test_missing_light_does_not_report_empty_layout_as_online(self):
        self.commit(await self.edit_lamp(dict(base=[], items=[])))
        self.states.pop("light.lamp")
        manager = await self.manager()
        menu = await manager.async_step_slot_2()
        self.assertEqual(menu["description_placeholders"]["preview_problem"], "设备不可用")
        self.assertFalse((await self.slot(2))["available"])
        await self.turn(2, "power", status=400)
        self.hass.services.async_call.assert_not_called()

    async def test_direction_pair_upgrade_with_remote_and_custom_text(self):
        manager, page = await self.add_combined()
        row = dict(label="信号源", template="source", mode="buttons", up="button.home",
                   down="remote.tv", down_command="prev", down_remote_device="tv",
                   up_label="下一信号源", down_label="上一信号源")
        edited = dict(row,up_label="手动切换")
        explicit = dict(row,manual_order=True)
        data = dict(items=[row,edited,explicit])
        self.commit(await manager.async_step_custom(page["data_schema"](dict(_editor=data,_save_stay=True))))
        controls = (await self.slot(3))["controls"]
        self.assertEqual([item["up_label"] for item in controls],["上一信号源","手动切换","下一信号源"])
        self.assertEqual(controls[0]["down_label"],"下一信号源")
        await self.turn(3,"c1",1)
        self.assertEqual(self.hass.services.async_call.call_args.args,
                         ("remote","send_command",dict(entity_id="remote.tv",command="prev",device="tv")))
        await self.turn(3,"c1",-1)
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["entity_id"],"button.home")
        reopened = await self.manager()
        await reopened.async_step_slot_3()
        saved = editor_data(await reopened.async_step_configure())["items"]
        self.assertEqual(saved[0]["up_command"],"prev")
        self.assertEqual(saved[0]["down"],"button.home")
        self.assertEqual(saved[1]["up_label"],"手动切换")
        self.assertEqual(saved[2]["up_label"],"下一信号源")

    async def test_tag_label_limit_and_legacy_names(self):
        data = dict(base=["power"], order=["power", "x1"], names={"power":"客厅总开关"},
                    items=[action("卧室总开关")])
        for label in ("123456", "客厅电源开关", "客厅灯123"):
            for values in (dict(data, items=[action(label)]), dict(data, names={"power":label})):
                page = await self.edit_lamp(values)
                self.assertEqual(page["errors"]["base"], "invalid_label")
        self.commit(await self.edit_lamp(data))
        self.entry.options["labels_2"]["power"] = "客厅电源开关"
        self.entry.options["extra_2"]["controls"][0]["label"] = "卧室电源开关"
        await self.turn(2, "x1")
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_configure()
        spec = json.loads(page["description_placeholders"]["editor"])
        self.assertEqual(spec["legacy_labels"], {"power":"客厅电源开关", "x1":"卧室电源开关"})
        item = dict(action("卧室电源开关"), key="x1")
        saved = dict(data, names={"power":"客厅电源开关"}, items=[item], order=["x1","power"])
        for invalid in (dict(saved, items=[dict(item, label="书房电源开关")]),
                        dict(saved, items=[item, item], order=["x1","x2","power"])):
            self.assertEqual((await self.edit_lamp(invalid))["errors"]["base"], "invalid_label")
        self.commit(await self.edit_lamp(saved))
        self.assertEqual([c["label"] for c in (await self.slot(2))["controls"]], ["卧室电源开关","客厅电源开关"])

    async def test_combined_label_length(self):
        manager, page = await self.add_combined("climate")
        data = dict(base=["mode"], names={"mode":"空调运行模式"}, items=[], order=["mode"])
        args = dict(name="空调", state_entity="climate.ac", _editor=data, _save_stay=True)
        page = await manager.async_step_mapping(page["data_schema"](args))
        self.assertEqual(page["errors"]["base"], "invalid_label")
        data["names"]["mode"] = "空调新模式"
        self.commit(await manager.async_step_mapping(page["data_schema"](args)))

    async def test_standard_select_reorder_disable_and_remove_extra(self):
        data = dict(base=["brightness", "power"], items=[action("场景")])
        for base in (["brightness", "brightness"], ["missing"]):
            page = await self.edit_lamp(dict(data, base=base))
            self.assertEqual(page["errors"]["base"], "invalid_base")
            self.hass.config_entries.async_update_entry.assert_not_called()
        page = await self.edit_lamp(dict(data, items=[action("场景")]*7))
        self.assertEqual(page["errors"]["base"], "control_limit")
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.commit(await self.edit_lamp(data))
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_edit_device()
        self.assertNotIn("editor", page.get("description_placeholders", {}))
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["base"], data["base"])
        controls = (await self.slot(2))["controls"]
        self.assertEqual([c["key"] for c in controls], ["brightness", "power", "x1"])
        self.assertTrue(controls[-1]["custom_label"])
        await self.turn(2, "color_temperature", status=400)
        self.hass.services.async_call.assert_not_called()
        await self.turn(2, "brightness")
        self.assertEqual(self.hass.services.async_call.call_args.args[0:2], ("light", "turn_on"))
        await self.turn(2, "x1")
        self.assertEqual(self.hass.services.async_call.call_args.args[0:2], ("button", "press"))
        self.commit(await self.edit_lamp(dict(items=[])))
        self.assertNotIn("extra_2", self.entry.options)
        self.assertEqual([c["key"] for c in (await self.slot(2))["controls"]],
                         ["power", "brightness", "color_temperature"])
        await self.turn(2, "x1", status=400)
        self.assertEqual(self.hass.services.async_call.await_count, 2)

    async def test_standard_checks_persist_without_any_added_tags(self):
        self.commit(await self.edit_lamp(dict(base=["brightness"], items=[])))
        self.assertEqual([c["key"] for c in (await self.slot(2))["controls"]], ["brightness"])
        await self.turn(2, "power", status=400)
        await self.turn(2, "brightness")
        self.hass.services.async_call.assert_awaited_once()

    async def test_extra_permissions_include_feedback_and_action(self):
        item = dict(action("场景"), feedback="switch.power")
        self.commit(await self.edit_lamp(dict(base=["brightness"], items=[item])))
        for blocked in ("switch.power", "button.home", "light.lamp"):
            with self.subTest(blocked=blocked):
                self.permissions.check_entity = lambda e, p: (e, p) != (blocked, "read")
                slot = await self.slot(2)
                self.assertEqual(slot["reason"], "not_authorized")
                self.assertNotIn("controls", slot)
                await self.turn(2, "x1", status=403)
        self.permissions.check_entity = lambda e, p: (e, p) != ("button.home", "control")
        self.assertEqual((await self.slot(2))["controls"][-1]["label"], "场景")
        await self.turn(2, "x1", status=403)
        self.hass.services.async_call.assert_not_called()

    async def test_metadata_admin_only_readable_and_minimal(self):
        view = test_plugin.integration.KeyboardFeaturesView(self.hass)
        request = Request(self.user)
        request.query = dict(entity_id="climate.ac")
        self.assertEqual((await view.get(request, "panel1")).status, 403)
        self.user.is_admin = True
        self.assertEqual((await view.get(request, "missing")).status, 404)
        self.permissions.check_entity = lambda e, p: False
        self.assertEqual((await view.get(request, "panel1")).status, 403)
        self.permissions.check_entity = lambda e, p: p == "read"
        response = await view.get(request, "panel1")
        self.assertEqual(response.status, 200)
        controls = json.loads(response.body)["features"]
        self.assertIn("temperature", {c["key"] for c in controls if c["supported"]})
        allowed = {"key", "label", "kind", "supported", "can_up", "can_down", "step", "unit"}
        self.assertTrue(all(set(c) <= allowed for c in controls))
        request.query = dict(entity_id="not_an_entity")
        self.assertEqual((await view.get(request, "panel1")).status, 400)
        self.hass.services.async_call.assert_not_called()

    async def test_payload_limits_validation_and_back_without_save(self):
        manager, page = await self.add_combined()
        original = copy.deepcopy(manager._draft)
        for data in ([], {}, dict(items=[None]), dict(items=[action("首页")]*9),
                     dict(items=[action("首页")], extra="中"*11000)):
            with self.assertRaises(vol.Invalid):
                page["data_schema"](dict(name="电视", _editor=data))
        for items, error in [
            ([], "missing_tag"),
            ([action("😀"*8)], "invalid_label"),
            ([dict(label="音量", mode="entity", entity="light.lamp", feature="volume")], "invalid_feature"),
            ([dict(label="读数", mode="readonly")], "missing_feedback"),
            ([dict(label="播放", mode="remote", remote="remote.tv")], "invalid_command"),
        ]:
            with self.subTest(error=error):
                data = dict(items=items)
                form = page["data_schema"](dict(name="电视", _editor=data, _save_stay=True))
                page = await manager.async_step_custom(form)
                self.assertEqual(page["errors"]["base"], error)
                self.assertEqual(editor_data(page), data)
        back = page["data_schema"](dict(_nav="back", _editor=dict(items=[None])))
        self.assertEqual(back, {"_nav":"back"})
        page = await manager.async_step_custom(back)
        self.assertEqual(page["step_id"], "add")
        self.assertEqual(manager._draft, original)
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.hass.services.async_call.assert_not_called()

    async def test_remove_requires_explicit_confirmation_and_returns_to_list(self):
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_remove()
        for data in ({}, dict(confirm=False)):
            rejected = page["data_schema"](dict(data, _save_stay=True))
            page = await manager.async_step_remove(rejected)
            self.assertEqual(page["step_id"], "remove")
            self.assertEqual(page["errors"]["base"], "confirm_removal")
            self.assertNotIn("saved", page)
            self.hass.config_entries.async_update_entry.assert_not_called()
        page = await manager.async_step_remove(page["data_schema"](dict(confirm=True, _save_stay=True)))
        self.commit(page)
        self.assertEqual(page["step_id"], "devices")
        self.assertEqual(len(manager._nav_history), 1)
        self.assertNotIn("device_2", self.entry.options)
        self.assertTrue((await self.slot(1))["configured"])
        self.assertFalse((await self.slot(2))["configured"])
        self.assertIn("light.lamp", self.states)

    async def test_mixed_tags_keep_names_order_feedback_and_commands(self):
        manager, page = await self.add_combined("climate")
        data = dict(base=["temperature", "power"], items=[action("回家")],
                    order=["temperature", "x1", "power"], names=dict(power="启停", temperature="目标"))
        args = dict(name="空调", temperature_state="climate.ac", power_on="button.back", _editor=data)
        page = await manager.async_step_mapping(page["data_schema"](dict(args, _preview=True)))
        preview = json.loads(page["description_placeholders"]["preview"])
        self.assertEqual([c["label"] for c in preview], ["目标", "回家", "启停"])
        self.assertEqual(preview[0]["value"], 24)
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.commit(await manager.async_step_mapping(page["data_schema"](dict(args, _save_stay=True))))
        controls = (await self.slot(3))["controls"]
        self.assertEqual([(c["key"], c["label"]) for c in controls],
                         [("temperature", "目标"), ("x1", "回家"), ("power", "启停")])
        self.assertTrue(all(c["custom_label"] for c in controls))
        await self.turn(3, "power")
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["entity_id"], "button.back")
        await self.turn(3, "x1")
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["entity_id"], "button.home")
        manager = await self.manager()
        page = await manager.async_step_slot_3()
        self.assertEqual([c["label"] for c in json.loads(page["description_placeholders"]["preview"])],
                         ["目标", "回家", "启停"])
        page = await manager.async_step_configure()
        spec = json.loads(page["description_placeholders"]["editor"])
        self.assertEqual(spec["aliases"], data["names"])
        self.assertEqual(spec["data"]["order"], data["order"])
        only = dict(base=["temperature"], items=[], order=["temperature"], names={"temperature":"设定"})
        args["_editor"] = only
        self.commit(await manager.async_step_mapping(page["data_schema"](dict(args, _save_stay=True))))
        self.assertEqual(self.entry.options["labels_3"], only["names"])
        self.assertEqual([c["label"] for c in (await self.slot(3))["controls"]], ["设定"])
        await self.turn(3, "power", status=400)
        await self.turn(3, "x1", status=400)

    async def test_standard_tag_layout_validates_and_preserves_the_manual_order(self):
        data = dict(base=["brightness", "power"], items=[action("场景")],
                    order=["x1","brightness","power"], names=dict(power="台灯", brightness="调光"))
        for order in (["x1", "x2", "power"], ["x1", "x1", "power"], ["x1"], ["x1", None, "power"]):
            page = await self.edit_lamp(dict(data, order=order))
            self.assertEqual(page["errors"]["base"], "invalid_base")
        for names in ({"power":"台灯"}, dict(data["names"], x1="覆盖"), dict(data["names"], power="  ")):
            page = await self.edit_lamp(dict(data, names=names))
            self.assertIn(page["errors"]["base"], ("invalid_base", "invalid_label"))
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.commit(await self.edit_lamp(data))
        self.assertEqual([c["label"] for c in (await self.slot(2))["controls"]], ["场景", "调光", "台灯"])
        manager = await self.manager()
        page = await manager.async_step_slot_2()
        self.assertEqual([c["label"] for c in json.loads(page["description_placeholders"]["preview"])],
                         ["场景", "调光", "台灯"])
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["order"], data["order"])
        await self.turn(2, "brightness")
        self.assertEqual(self.hass.services.async_call.call_args.args[:2], ("light", "turn_on"))
        self.commit(await self.edit_lamp(dict(base=[], names={}, order=["x1"], items=[action("仅场景")])))
        self.assertEqual([c["label"] for c in (await self.slot(2))["controls"]], ["仅场景"])
        await self.turn(2, "brightness", status=400)

    async def test_previous_combined_layout_reopens_with_its_original_roles(self):
        self.entry.options["custom_3"] = dict(name="原来的灯", kind="light", power_on="button.home")
        self.entry.options["icon_3"] = "light"
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["base"], ["power", "brightness", "color_temperature"])
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], editor_data(page)["base"])
        data = dict(base=["brightness"], items=[])
        form = dict(name="灯", brightness_state="light.lamp", _editor=data, _save_stay=True)
        self.commit(await manager.async_step_mapping(page["data_schema"](form)))
        controls = (await self.slot(3))["controls"]
        self.assertEqual([(c["key"], c["value"]) for c in controls], [("brightness", 50)])
        await self.turn(3, "power", status=400)
        self.hass.services.async_call.assert_not_called()

    async def test_only_selected_cards_are_saved_shown_and_executable(self):
        manager, page = await self.add_combined("climate")
        for roles, error in [([], "missing_tag"), (["power", "power"], "invalid_base"), (["brightness"], "invalid_base")]:
            form = dict(name="空调", _editor=dict(base=roles, items=[]), _save_stay=True)
            page = await manager.async_step_mapping(page["data_schema"](form))
            self.assertEqual(page["errors"]["base"], error)
            self.hass.config_entries.async_update_entry.assert_not_called()
        empty = dict(base=["power"], names={"power":"开关"}, order=["power"], items=[])
        form = dict(name="空调", _editor=empty, _save_stay=True)
        page = await manager.async_step_mapping(page["data_schema"](form))
        self.assertTrue(page["errors"])
        self.hass.config_entries.async_update_entry.assert_not_called()
        data = dict(base=["power"], items=[action("场景")])
        form = dict(name="空调", power_on="button.home", mode_up="button.back", _editor=data, _save_stay=True)
        page = await manager.async_step_mapping(page["data_schema"](form))
        self.commit(page)
        self.assertEqual(self.entry.options["custom_3"]["cards"], ["power"])
        self.assertNotIn("mode_up", self.entry.options["custom_3"])
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], ["power", "x1"])
        await self.turn(3, "mode", status=400)
        self.hass.services.async_call.assert_not_called()
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        self.assertEqual(editor_data(page)["base"], ["power"])
        form["_editor"]["base"] = []
        self.commit(await manager.async_step_mapping(page["data_schema"](form)))
        self.assertNotIn("power_on", self.entry.options["custom_3"])
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], ["x1"])
        await self.turn(3, "power", status=400)
        self.hass.services.async_call.assert_not_called()
        await self.turn(3, "x1")
        self.hass.services.async_call.assert_awaited_once()

    async def test_each_combined_device_accepts_tags_without_a_primary_entity(self):
        categories = {
            "climate": "climate", "light": "light", "media_player": "media_player",
            "cover": "cover", "fan": "fan", "switch": "switch", "socket": "switch",
            "tv": "media_player", "lock": "lock", "vacuum": "vacuum",
            "humidity": "humidifier", "temperature": "custom",
        }
        for icon, category in categories.items():
            with self.subTest(icon=icon):
                self.entry.options = {}
                manager, page = await self.add_combined(icon)
                info = json.loads(page["description_placeholders"]["editor"])
                self.assertEqual(info["icon"], icon)
                self.assertTrue(info["catalog"])
                self.assertTrue(info["primary_domains"])
                self.assertEqual(info["data"]["items"], [])
                self.assertEqual(info["data"].get("base", []), [])
                items = [action("自定义") for _ in range(8)]
                self.assertNotIn("name", page["data_schema"].schema)
                data = page["data_schema"](dict(_editor=dict(info["data"], items=items), _save_stay=True))
                handler = manager.async_step_mapping if icon in ("climate", "light") else manager.async_step_custom
                self.commit(await handler(data))
                self.assertEqual(self.entry.options["custom_3"]["name"], "客厅")
                slot = await self.slot(3)
                self.assertEqual(slot["kind"], category)
                self.assertTrue(slot["available"])
                self.assertEqual(len(slot["controls"]), 8)
                last = slot["controls"][-1]
                self.assertTrue(last["custom_label"])
                await self.turn(3, last["key"])
                self.assertEqual(self.hass.services.async_call.call_args.args[0:2], ("button", "press"))

                before = copy.deepcopy(self.entry.options["custom_3"])
                manager = await self.manager()
                await manager.async_step_slot_3()
                page = await manager.async_step_edit_device()
                form = dict(slot="3", name="改名", kind="combined", icon=icon, _save_stay=True)
                result = await manager.async_step_edit_device(page["data_schema"](form))
                self.commit(result)
                self.assertEqual(result["step_id"], "edit_device")
                self.assertEqual(self.entry.options["custom_3"], dict(before, name="改名"))
                self.assertEqual((await self.slot(3))["controls"], slot["controls"])

    async def test_change_standard_source_restores_only_new_entity_controls(self):
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_edit_device()
        for name in ("开关", "新开关"):
            form = dict(slot="2", name=name, icon="switch", kind="standard", entity="switch.power", _save_stay=True)
            page = await manager.async_step_edit_device(page["data_schema"](form))
            self.commit(page)
            self.assertEqual(page["step_id"], "edit_device")
            self.assertEqual(page["description_placeholders"]["original_entity"], "switch.power")
            self.assertEqual(self.entry.options["alias_2"], name)
            self.assertEqual([c["key"] for c in (await self.slot(2))["controls"]], ["power"])
            self.assertEqual(self.entry.options["extra_2"]["editor"]["base"], [])

    async def test_edit_new_combined_type_requires_controls_before_replacing_source(self):
        for icon in ("climate", "tv"):
            manager = await self.manager()
            await manager.async_step_slot_2()
            page = await manager.async_step_edit_device()
            form = dict(slot="2", name="新设备", icon=icon, kind="combined", _save_stay=True)
            page = await manager.async_step_edit_device(page["data_schema"](form))
            self.assertEqual(page["step_id"], "mapping" if icon=="climate" else "custom")
            self.assertFalse(page.get("saved"))
            self.assertEqual(manager._draft["device_2"], "light.lamp")
            self.hass.config_entries.async_update_entry.assert_not_called()
            handler = manager.async_step_mapping if icon=="climate" else manager.async_step_custom
            back = await handler(dict(_nav="back"))
            self.assertEqual(back["step_id"], "edit_device")
            self.assertEqual(manager._draft["device_2"], "light.lamp")

    async def test_change_combined_tv_to_fan_requires_new_controls(self):
        manager, page = await self.add_combined("tv")
        self.commit(await manager.async_step_custom(page["data_schema"](
            dict(_editor=dict(items=[action("主页")]), _save_stay=True))))
        before = copy.deepcopy(self.entry.options)
        manager = await self.manager()
        for cancel in (True, False):
            await manager.async_step_slot_3()
            page = await manager.async_step_edit_device()
            form = dict(slot="3", icon="fan", name="风扇", kind="combined", _save_stay=True)
            page = await manager.async_step_edit_device(page["data_schema"](form))
            self.assertEqual(page["step_id"], "custom")
            self.assertEqual(editor_data(page)["items"], [])
            self.assertEqual(manager._draft, before)
            self.hass.config_entries.async_update_entry.assert_not_called()
            if cancel:
                await manager.async_step_custom(page["data_schema"](dict(_nav="devices")))
                self.assertEqual(manager._draft, before)
        self.commit(await manager.async_step_custom(page["data_schema"](
            dict(_editor=dict(items=[action("风速", "button.back")]), _save_stay=True))))
        slot = await self.slot(3)
        self.assertEqual((slot["icon"], slot["kind"]), ("fan", "fan"))
        self.assertEqual([c["label"] for c in slot["controls"]], ["风速"])
        await self.turn(3, "c1")
        self.assertEqual(self.hass.services.async_call.call_args.args[2]["entity_id"], "button.back")

    async def test_move_standard_to_combined_and_back_clears_stale_source(self):
        manager = await self.manager()
        await manager.async_step_slot_2()
        page = await manager.async_step_edit_device()
        form = dict(slot="3", icon="tv", name="电视", kind="combined", _scope="tv-id", _save_stay=True)
        page = await manager.async_step_edit_device(page["data_schema"](form))
        self.assertEqual(page["description_placeholders"]["device_scope"], "tv-id")
        self.assertEqual(manager._draft["device_2"], "light.lamp")
        page = await manager.async_step_custom(page["data_schema"](
            dict(_editor=dict(items=[action("主页")]), _save_stay=True)))
        self.commit(page)
        self.assertNotIn("device_2", self.entry.options)
        page = await manager.async_step_custom(page["data_schema"](dict(_nav="back")))
        self.assertEqual(page["step_id"], "edit_device")
        self.assertEqual(page["description_placeholders"]["original_entity"], "")
        fields = {m.schema: m.description or {} for m in page["data_schema"].schema}
        self.assertFalse(fields["entity"].get("suggested_value"))
        self.assertEqual(fields["slot"]["suggested_value"], "3")
        form = dict(slot="3", icon="switch", name="电源", kind="standard",
                    entity="switch.power", _scope="switch-id", _save_stay=True)
        self.commit(await manager.async_step_edit_device(page["data_schema"](form)))
        self.assertNotIn("custom_3", self.entry.options)
        self.assertEqual(self.entry.options["scope_3"], "switch-id")
        self.assertEqual([c["key"] for c in (await self.slot(3))["controls"]], ["power"])

    async def test_scope_follows_climate_preview_save_back_reopen_and_explicit_all(self):
        manager = await self.manager()
        page = await manager.async_step_add()
        form = dict(slot="3", icon="climate", name="卧室空调", kind="combined", _scope="bedroom")
        page = await manager.async_step_add(page["data_schema"](form))
        self.assertEqual(page["description_placeholders"]["device_scope"], "bedroom")
        page = await manager.async_step_mapping(page["data_schema"](dict(_nav="back")))
        self.assertEqual(page["description_placeholders"]["device_scope"], "bedroom")
        page = await manager.async_step_add(page["data_schema"](form))
        controls = dict(power_on="button.home", _editor=dict(base=["power"], items=[]))
        page = await manager.async_step_mapping(page["data_schema"](
            dict(controls, _scope="ir-remote", _preview=True)))
        self.assertIn("preview", page["description_placeholders"])
        self.assertEqual(page["description_placeholders"]["device_scope"], "ir-remote")
        self.assertNotIn("scope_3", manager._draft)
        self.hass.config_entries.async_update_entry.assert_not_called()
        page = await manager.async_step_mapping(page["data_schema"](dict(controls, _save_stay=True)))
        self.commit(page)
        self.assertEqual(self.entry.options["scope_3"], "ir-remote")
        self.assertNotIn("_scope", self.entry.options["custom_3"])
        page = await manager.async_step_mapping(page["data_schema"](dict(_nav="back")))
        self.assertEqual(page["description_placeholders"]["device_scope"], "ir-remote")
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_configure()
        self.assertEqual(page["description_placeholders"]["device_scope"], "ir-remote")
        self.commit(await manager.async_step_mapping(page["data_schema"](
            dict(controls, _scope="", _save_stay=True))))
        manager = await self.manager()
        await manager.async_step_slot_3()
        page = await manager.async_step_edit_device()
        self.assertEqual(page["description_placeholders"]["device_scope"], "")
        self.assertNotIn("scope_entities", page["description_placeholders"])

    async def test_standard_scope_moves_with_slot_and_is_deleted_in_selected_profile(self):
        serial = "keyboard-a"
        panel = self.hass.data["c5_keyboard"]["entries"]["panel1"]
        panel["secure_links"] = SimpleNamespace(links={serial: {}})
        manager = await self.manager()
        await manager.async_step_keyboard_1()
        page = await manager.async_step_add()
        form = dict(slot="3", name="电源", icon="switch", kind="standard",
                    entity="switch.power", _next=True, _scope="power-id")
        page = await manager.async_step_add(page["data_schema"](form))
        self.assertEqual(page["description_placeholders"]["device_scope"], "power-id")
        self.commit(await manager.async_step_standard(page["data_schema"](
            dict(_editor=dict(base=[], items=[]), _save_stay=True))))
        await manager.async_step_slot_3()
        page = await manager.async_step_edit_device()
        self.assertEqual(page["description_placeholders"]["device_scope"], "power-id")
        form = dict(slot="4", name="电源", icon="switch", kind="standard",
                    entity="switch.power", _save_stay=True)
        self.commit(await manager.async_step_edit_device(page["data_schema"](form)))
        profile = self.entry.options["keyboard_profiles"][serial]
        self.assertNotIn("scope_3", profile)
        self.assertEqual(profile["scope_4"], "power-id")
        self.assertNotIn("scope_4", self.entry.options)
        await manager.async_step_slot_4()
        page = await manager.async_step_remove()
        self.commit(await manager.async_step_remove(page["data_schema"](dict(confirm=True, _save_stay=True))))
        self.assertNotIn("scope_4", self.entry.options["keyboard_profiles"][serial])

    async def test_keyboard_profile_move_extra_compact_response_and_delete(self):
        serial = "demo-keyboard"
        panel = self.hass.data["c5_keyboard"]["entries"]["panel1"]
        panel["secure_links"] = SimpleNamespace(links={serial: {}})
        manager = await self.manager()
        await manager.async_step_keyboard_1()
        await manager.async_step_slot_2()
        page = await manager.async_step_configure()
        data = dict(base=["brightness"], items=[action("返回", "button.back")])
        self.commit(await manager.async_step_standard(page["data_schema"](dict(_editor=data, _save_stay=True))))
        await manager.async_step_slot_2()
        page = await manager.async_step_identity()
        self.commit(await manager.async_step_identity(page["data_schema"](
            dict(slot="4", icon="light", name="书房", _save_stay=True))))
        self.assertNotIn("extra_2", self.entry.options["keyboard_profiles"][serial])
        self.assertFalse((await self.slot(4))["configured"])
        await self.turn(4, "x1", status=400)
        request = Request(self.user)
        request.query = {"slot": "4", "compact": "1"}
        request.keyboard_serial = serial
        slots = json.loads((await self.view.get(request, "panel1")).body)["slots"]
        self.assertEqual(len(slots), 1)
        self.assertEqual([c["key"] for c in slots[0]["controls"]], ["brightness", "x1"])
        single = slots[0]["controls"][1]
        self.assertTrue(single["custom_label"])
        self.assertTrue(single["can_up"])
        self.assertFalse(single["can_down"])
        self.assertEqual(single["label"], "返回")
        self.assertNotIn("button.back", json.dumps(slots))
        post = Request(self.user, dict(slot=4, option="x1", delta=1))
        post.keyboard_serial = serial
        self.assertEqual((await self.view.post(post, "panel1")).status, 200)
        self.hass.services.async_call.assert_awaited_once()
        await manager.async_step_slot_4()
        page = await manager.async_step_remove()
        page = await manager.async_step_remove(page["data_schema"](dict(confirm=True, _save_stay=True)))
        self.commit(page)
        self.assertEqual(page["step_id"], "devices")
        self.assertEqual(page["description_placeholders"]["selected_serial"], serial)
        self.assertNotIn("slot_4", page["description_placeholders"])
        self.assertNotIn("extra_4", self.entry.options["keyboard_profiles"][serial])
        self.assertEqual((await self.slot(2))["entity_id"], "light.lamp")


if __name__ == "__main__":
    unittest.main()
