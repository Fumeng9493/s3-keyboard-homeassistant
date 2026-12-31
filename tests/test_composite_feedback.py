"""Regression tests for composite state and named remote actions, without hardware."""
import unittest

import test_plugin
from test_plugin import Request
from c5_keyboard_test import composite, custom, response_payload


class Entity:
    def __init__(self, entity_id, value, **attributes):
        self.entity_id = entity_id
        self.value = value
        self.attrs = attributes

    def as_dict(self):
        return dict(entity_id=self.entity_id, state=self.value, attributes=self.attrs)


class CompositeFeedbackTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_plugin.HandlerTests.asyncSetUp

    def setup_panel(self, **fields):
        config = {'name': '卧室', 'kind': 'climate', **fields}
        self.mapping = composite.validate_mapping(config)
        self.entry.data = {'custom_1': self.mapping}

    def put(self, entity, value, **attrs):
        self.states[entity] = Entity(entity, value, **attrs)
        return self.states[entity]

    def controls(self):
        request = Request(self.user)
        request.query = {'slot': '1', 'compact': '1'}
        data = response_payload(self.hass, self.entry, self.user, request)
        return {item['key']: item for item in data['slots'][0].get('controls', [])}

    async def post(self, key, delta):
        response = await self.view.post(Request(self.user, {'slot': 1, 'option': key, 'delta': delta}), 'panel1')
        self.assertEqual(response.status, 200, response.text)
        return self.hass.services.async_call.call_args.args

    async def test_remote_attributes_and_live_changes(self):
        self.setup_panel(state_entity='remote.xiaomi', temperature_up='button.up', power_on='button.power')
        self.put('button.up', 'unknown')
        self.put('button.power', 'unknown')
        remote = self.put('remote.xiaomi', 'on', **{
            'air-conditioner.on': False, 'air-conditioner.mode': 'heat', 'fan-control.fan-level': 3,
            'air-conditioner.target-temperature': '28 ℃', 'current_temperature': 20})
        c = self.controls()
        self.assertEqual([c[k]['display_value'] for k in ('power', 'mode', 'fan', 'temperature')],
                         [False, '制热', '3档', 28])
        self.assertTrue(all(item['state_source'] == 'reported' for item in c.values()))
        self.assertEqual(await self.post('temperature', 1), ('button', 'press', {'entity_id': 'button.up'}))
        self.assertEqual(self.controls()['temperature']['display_value'], 29)
        remote.attrs['air-conditioner.target-temperature'] = '27,5 °C'
        self.assertEqual(self.controls()['temperature']['display_value'], 27.5)
        remote.attrs.clear()
        for item in self.controls().values():
            self.assertEqual((item['display_value'], item['state_source']), (None, 'unknown'))

    async def test_explicit_feedback_from_shared_sensor(self):
        self.setup_panel(temperature_state='sensor.ir', temperature_attribute='setTemp',
                         mode_state='sensor.ir', mode_attribute='mode',
                         fan_state='sensor.ir', fan_attribute='ir.fan-level',
                         power_state='sensor.ir', power_attribute='power',
                         temperature_value='number.target', state_entity='climate.ac')
        sensor = self.put('sensor.ir', '18', setTemp='28度', mode='cool', power='关机', **{'ir.fan-level': 'high'})
        self.put('number.target', '25', min='16', max='30', step='0.5')
        c = self.controls()
        self.assertEqual([c[k]['display_value'] for k in ('power', 'mode', 'fan', 'temperature')],
                         [False, '制冷', '高速', 28])
        self.assertEqual((await self.post('temperature', 1))[2]['value'], 28.5)
        sensor.value = 'unavailable'
        self.assertEqual(self.controls()['temperature']['display_value'], 25)
        self.assertTrue(self.controls()['power']['display_value'])

    async def test_feedback_diagnostics_follow_the_actual_source(self):
        data = dict(kind='climate', name='空调', state_entity='climate.ac')
        self.assertEqual(composite.validate_mapping(data, preview=True), data)
        with self.assertRaises(ValueError):
            composite.validate_mapping(data)
        self.setup_panel(temperature_state='sensor.setpoint', temperature_value='number.target')
        sensor = self.put('sensor.setpoint', '28')
        self.put('number.target', '26', min=16, max=30)
        for item in composite.controls(self.hass, self.mapping):
            self.assertNotIn('source_entity', item)
        def sources():
            return {c['key']: c['source_entity'] for c in
                    composite.controls(self.hass, self.mapping, diagnostics=True)}
        self.assertEqual(sources()['temperature'], 'sensor.setpoint')
        self.assertEqual(sources()['power'], '')
        sensor.value = 'unknown'
        self.assertEqual(sources()['temperature'], 'number.target')

    async def test_missing_explicit_feedback_never_uses_stored_estimates(self):
        self.setup_panel(power_on='button.on', power_state='sensor.power',
                         mode_up='button.mode', mode_state='select.mode',
                         fan_up='button.fan', fan_state='sensor.fan')
        for name in ('on', 'mode', 'fan'):
            self.put('button.' + name, 'unknown')
        self.put('sensor.power', '1', unit_of_measurement='W')
        self.put('sensor.fan', 'unknown')
        for key in ('power', 'mode', 'fan'):
            await self.post(key, 1)
            self.assertEqual(self.controls()[key]['state_source'], 'unknown')
        self.assertIsNone(self.controls()['temperature']['display_value'])

    async def test_ir_temperature_select_preserves_exact_options(self):
        self.setup_panel(temperature_value='select.temperature')
        self.put('select.temperature', '27 °C', options=['28℃', '自动', '26℃', '27 °C', '29.5 °C'])
        self.assertEqual(self.controls()['temperature']['value'], 27)
        self.assertEqual(await self.post('temperature', 1), ('select', 'select_option', {
            'entity_id': 'select.temperature', 'option': '28℃'}))
        self.assertEqual((await self.post('temperature', 1))[2]['option'], '29.5 °C')
        self.assertEqual((await self.post('temperature', -2))[2]['option'], '27 °C')

    async def test_two_light_feedback_sources_and_switch(self):
        self.setup_panel(kind='light', power_on='switch.main', power_off='switch.main',
                         brightness_up='button.plus', brightness_state='sensor.percent',
                         color_temperature_state='light.lamp')
        self.put('switch.main', 'off')
        self.put('sensor.percent', '75', unit_of_measurement='%')
        self.put('button.plus', 'unknown')
        c = self.controls()
        self.assertFalse(c['power']['display_value'])
        self.assertEqual((c['brightness']['value'], c['brightness']['unit']), (75, '%'))
        self.assertEqual((c['color_temperature']['value'], c['color_temperature']['unit']), (4000, 'K'))
        self.setup_panel(kind='light', state_entity='light.lamp', brightness_up='button.plus')
        c = self.controls()
        self.assertEqual((c['power']['value'], c['brightness']['value']), (True, 50))
        self.states['light.lamp'].attrs.pop('color_temp_kelvin')
        self.states['light.lamp'].attrs['color_temp'] = 250
        self.assertEqual(self.controls()['color_temperature']['value'], 4000)

    async def test_unavailable_select_falls_back_to_valid_direction_only(self):
        self.setup_panel(fan_select='select.speed', fan_up='button.plus', fan_down='button.minus')
        self.put('select.speed', 'unavailable', options=['low', 'high'])
        self.put('button.plus', 'unknown')
        self.put('button.minus', 'unavailable')
        c = self.controls()['fan']
        self.assertEqual((c['can_up'], c['can_down']), (True, False))
        self.assertEqual((await self.post('fan', 1))[2], {'entity_id': 'button.plus'})

    async def test_cannot_change_mode_with_fan_selector(self):
        self.setup_panel(mode_select='select.mode', fan_select='select.mode', fan_state='select.mode')
        self.put('select.mode', 'cool', options=['cool', 'heat'])
        c = self.controls()
        self.assertEqual(c['mode']['display_value'], '制冷')
        self.assertFalse(c['fan']['supported'])
        self.assertIsNone(c['fan']['display_value'])
        with self.assertRaises(ValueError):
            composite.plan(self.hass, self.mapping, 'fan', {'delta': 1})

    async def test_mode_choice_uses_feedback_but_calls_original_service_option(self):
        self.setup_panel(mode_select='select.mode', mode_state='sensor.mode')
        self.put('select.mode', 'cool', options=['cool', 'heat', 'dry'])
        self.put('sensor.mode', '制热')
        self.assertEqual((await self.post('mode', 1))[2]['option'], 'cool')

    async def test_named_remote_actions_do_not_imply_device_power(self):
        self.setup_panel(power_on='remote.mi', power_on_command='power_on',
                         temperature_down='remote.mi', temperature_down_command='temp_down',
                         remote_device='空调', state_entity='remote.mi', pulse_interval=0)
        self.put('remote.mi', 'on')
        self.assertIsNone(self.controls()['power']['display_value'])
        self.assertEqual(await self.post('temperature', -2), ('remote', 'send_command', {
            'entity_id': 'remote.mi', 'command': 'temp_down', 'device': '空调'}))
        self.assertEqual(self.hass.services.async_call.await_count, 2)
        self.assertEqual((await self.post('power', 1))[2]['command'], 'power_on')
        self.permissions.check_entity = lambda entity, policy: entity != 'remote.mi'
        self.assertFalse(self.controls())
        with self.assertRaises(ValueError):
            self.setup_panel(mode_up='remote.mi')

    async def test_no_reverse_pulses_from_out_of_range_feedback(self):
        self.setup_panel(temperature_state='sensor.setpoint', temperature_up='button.up', temperature_down='button.down')
        self.put('sensor.setpoint', '31')
        self.put('button.up', 'unknown')
        self.put('button.down', 'unknown')
        self.assertEqual((await self.post('temperature', 1))[2], {'entity_id': 'button.up'})
        self.assertEqual(self.hass.services.async_call.await_count, 1)

    async def test_temperature_rejects_room_or_invalid_measurements(self):
        self.setup_panel(temperature_state='sensor.room_temp', temperature_up='button.up')
        self.put('sensor.room_temp', '26', current_temperature=27, temperature=29)
        self.assertIsNone(self.controls()['temperature']['display_value'])
        self.mapping['temperature_state'] = 'sensor.ir'
        self.put('sensor.ir', '26', unit_of_measurement='%')
        self.assertIsNone(self.controls()['temperature']['display_value'])
        for name in ('current_temperature', 'access_token', 'private.temperature', 'secret.power', 'auth[0].temperature'):
            with self.assertRaises(ValueError):
                self.setup_panel(temperature_state='sensor.ir', temperature_up='button.up', temperature_attribute=name)
        for value in (['on'], {'status': 'on'}, float('nan'), 'x'*100):
            self.assertFalse(composite.safe_value(value))
        self.assertTrue(composite.safe_attribute('current_temperature'))
        self.assertFalse(composite.safe_attribute('mode', 'fan'))

    async def test_remote_commands_without_feedback_still_use_ir_memory(self):
        self.entry.data = {'custom_1': custom.validate(dict(kind='custom', category='climate', name='卧室',
                            controls=[dict(key='c1', mode='remote', label='温度', role='temperature',
                                           remote='remote.ir', up_command='warm')]))}
        self.put('remote.ir', 'on')
        self.assertEqual((await self.post('c1', 1))[2]['command'], 'warm')
        c = self.controls()['c1']
        self.assertEqual((c['state_source'], c['display_value']), ('remote', 27))
