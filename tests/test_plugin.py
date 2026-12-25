"""Exercise integration handlers with HA interfaces mocked; no real HA install."""
import asyncio,json,sys,types,importlib.util,unittest
from pathlib import Path
from unittest.mock import AsyncMock
from aiohttp import web
base=Path(__file__).resolve().parents[1]/'custom_components/c5_keyboard'
def module(name):
 m=types.ModuleType(name);sys.modules[name]=m;return m
for name in ('homeassistant','homeassistant.components','homeassistant.components.http','homeassistant.auth','homeassistant.auth.permissions','homeassistant.auth.permissions.const','homeassistant.core','homeassistant.exceptions','homeassistant.helpers','homeassistant.helpers.selector','homeassistant.helpers.storage','homeassistant.config_entries'):module(name)
class View:
 def json(self,value,status_code=200):return web.json_response(value,status=status_code)
 def json_message(self,message,status_code=200):return self.json({'message':message},status_code)
class Store:
 def __init__(self,hass,version,key):
  self.hass=hass;self.key=key
  if not hasattr(hass,'_disk'):hass._disk={}
 async def async_load(self):return self.hass._disk.get(self.key)
 def async_delay_save(self,callback,delay):self.callback=callback
 async def async_save(self,value):self.hass._disk[self.key]=json.loads(json.dumps(value))
sys.modules['homeassistant.helpers.storage'].Store=Store
sys.modules['homeassistant.components.http'].HomeAssistantView=View
sys.modules['homeassistant.auth.permissions.const'].POLICY_READ='read';sys.modules['homeassistant.auth.permissions.const'].POLICY_CONTROL='control'
sys.modules['homeassistant.core'].Context=lambda **kw:kw;sys.modules['homeassistant.core'].callback=lambda f:f
class HAError(Exception):pass
sys.modules['homeassistant.exceptions'].HomeAssistantError=HAError
class Flow:
 def __init_subclass__(cls,**kw):pass
 def _async_current_entries(self):return []
 def async_abort(self,reason):return dict(type='abort',reason=reason)
 def async_create_entry(self,**kw):return dict(type='create_entry',**kw)
 def async_show_form(self,**kw):return dict(type='form',**kw)
 def async_show_menu(self,**kw):return dict(type='menu',**kw)
sys.modules['homeassistant.config_entries'].ConfigFlow=Flow;sys.modules['homeassistant.config_entries'].OptionsFlow=Flow
sys.modules['homeassistant.helpers.selector'].SelectSelectorConfig=lambda **kw:kw
sys.modules['homeassistant.helpers.selector'].SelectSelector=lambda config:str
sys.modules['homeassistant.helpers.selector'].EntitySelectorConfig=lambda **kw:kw
sys.modules['homeassistant.helpers.selector'].EntitySelector=lambda config:str
spec=importlib.util.spec_from_file_location('c5_keyboard_test',base/'__init__.py',submodule_search_locations=[str(base)])
integration=importlib.util.module_from_spec(spec);sys.modules[spec.name]=integration;spec.loader.exec_module(integration)
flow=__import__('c5_keyboard_test.config_flow',fromlist=['*'])
class State:
 def __init__(self,entity,**attrs):self.entity=entity;self.attrs=attrs
 def as_dict(self):return dict(entity_id=self.entity,state='cool' if self.entity.startswith('climate') else 'on',attributes=self.attrs)
class Body:
 def __init__(self,body):self.body=body
 async def iter_chunked(self,n):
  for offset in range(0,len(self.body),n):yield self.body[offset:offset+n]
from c5_keyboard_test.secure_channel import DecodedRequest
class Request(DecodedRequest):
 query={}
 def __init__(self,user,body=None):dict.__init__(self,hass_user=user);self.content=Body(json.dumps(body).encode() if not isinstance(body,bytes) else body)
class HandlerTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.permissions=types.SimpleNamespace(check_entity=lambda entity,policy:True);self.user=types.SimpleNamespace(id='u1',permissions=self.permissions)
  self.entry=types.SimpleNamespace(entry_id='panel1',disabled_by=None,title='Test',options={},data={'name':'面板','device_1':'climate.ac','device_2':'light.lamp'},async_on_unload=lambda cb:None,add_update_listener=lambda cb:None)
  self.states={'climate.ac':State('climate.ac',friendly_name='空调',hvac_modes=['off','cool','heat'],fan_modes=['auto','low'],fan_mode='auto',temperature=24,supported_features=9,min_temp=16,max_temp=30),
   'light.lamp':State('light.lamp',friendly_name='灯',brightness=128,supported_color_modes=['color_temp'],color_temp_kelvin=4000,min_color_temp_kelvin=2700,max_color_temp_kelvin=6500)}
  self.hass=types.SimpleNamespace(data={},http=types.SimpleNamespace(register_view=lambda v:None),states=types.SimpleNamespace(get=self.states.get),services=types.SimpleNamespace(async_call=AsyncMock()),config_entries=types.SimpleNamespace(async_reload=AsyncMock(),async_entries=lambda domain:[self.entry]))
  await integration.async_setup_entry(self.hass,self.entry);self.view=integration.KeyboardPanelView(self.hass)
 def value(self,response):return json.loads(response.body)
 async def test_six_slots(self):
  data=self.value(await self.view.get(Request(self.user),'panel1'));self.assertEqual(len(data['slots']),6)
  self.assertEqual([x['key'] for x in data['slots'][0]['controls']],['power','mode','fan','temperature'])
  self.assertEqual([x['key'] for x in data['slots'][1]['controls']],['power','brightness','color_temperature'])
  self.assertFalse(data['slots'][5]['configured'])
 async def test_service_payload(self):
  r=await self.view.post(Request(self.user,{'slot':2,'option':'brightness','delta':1}),'panel1');self.assertEqual(r.status,200)
  args=self.hass.services.async_call.call_args;self.assertEqual(args.args,('light','turn_on',{'entity_id':'light.lamp','brightness_pct':55}));self.assertEqual(args.kwargs['context'],{'user_id':'u1'})
  self.assertTrue(self.value(r)['accepted']);self.assertEqual(self.value(r)['panel']['slots'][1]['controls'][1]['value'],50)
 async def test_deny(self):
  self.permissions.check_entity=lambda e,p:p!='control';r=await self.view.post(Request(self.user,{'slot':1,'option':'power','value':False}),'panel1');self.assertEqual(r.status,403);self.hass.services.async_call.assert_not_called()
 async def test_hide(self):
  self.permissions.check_entity=lambda e,p:e!='climate.ac';r=await self.view.get(Request(self.user),'panel1');slot=self.value(r)['slots'][0];self.assertNotIn('name',slot);self.assertNotIn('entity_id',slot)
  self.assertEqual(self.value(await integration.KeyboardPanelsView(self.hass).get(Request(self.user))),[])
 async def test_bad_requests(self):
  for body in ({'slot':True,'option':'power','value':True},{'slot':7,'option':'power','value':True},{'slot':3,'option':'power','value':True},{'slot':1,'option':'shell','value':'x'},{'slot':1,'option':'power','value':True,'delta':1},[],b'not json'):
   self.assertEqual((await self.view.post(Request(self.user,body),'panel1')).status,400)
  self.assertEqual((await self.view.post(Request(self.user,b'x'*2049),'panel1')).status,413)
  self.hass.services.async_call.assert_not_called()
 async def test_error_and_unload(self):
  self.hass.services.async_call.side_effect=HAError('secret should not appear')
  r=await self.view.post(Request(self.user,{'slot':1,'option':'power','value':False}),'panel1');self.assertEqual(r.status,409);self.assertNotIn('secret',r.text)
  await integration.async_unload_entry(self.hass,self.entry);self.assertEqual((await self.view.get(Request(self.user),'panel1')).status,404)
 async def test_flow(self):
  f=flow.KeyboardConfigFlow();result=await f.async_step_user({'name':'键盘','device_1':'climate.ac'});self.assertEqual(result['type'],'create_entry')
  result=await f.async_step_user({'name':'键盘','device_1':'climate.ac','device_2':'climate.ac'});self.assertEqual(result['errors']['base'],'invalid_devices')
  options=flow.KeyboardOptionsFlow();options.config_entry=self.entry;options.hass=self.hass;result=await options.async_step_init({'name':'新面板','device_1':'light.lamp'});self.assertEqual(result['data'],{'name':'新面板','device_1':'light.lamp'})
 async def test_discovery(self):
  self.assertEqual(self.value(await integration.KeyboardPanelsView(self.hass).get(Request(self.user))),[{'name':'面板','panel_id':'panel1'}])
 async def test_delayed_entity_accumulates(self):
  for _ in range(3):
   r=await self.view.post(Request(self.user,{'slot':1,'option':'temperature','delta':1}),'panel1');self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args[2]['temperature'],27)
  control=self.value(r)['panel']['slots'][0]['controls'][3]
  self.assertEqual(control['value'],24);self.assertEqual(control['requested_value'],27);self.assertTrue(control['pending'])

class CompositeTests(HandlerTests):
 async def asyncSetUp(self):
  await super().asyncSetUp()
  self.entry.data={'name':'红外面板','custom_1':{'kind':'climate','name':'卧室红外空调','power_on':'button.on','power_off':'button.off','fan_up':'button.fan_up','fan_down':'button.fan_down','temperature_up':'button.temp_up','temperature_down':'button.temp_down','mode_select':'select.mode'}}
  for entity in ('button.on','button.off','button.fan_up','button.fan_down','button.temp_up','button.temp_down'):self.states[entity]=State(entity)
  self.states['select.mode']=State('select.mode',options=['cool','heat','dry'])
 async def test_relative_fan_does_not_fake_state(self):
  r=await self.view.post(Request(self.user,{'slot':1,'option':'fan','delta':-3}),'panel1')
  self.assertEqual(r.status,200);self.assertEqual(self.hass.services.async_call.await_count,3)
  self.assertEqual(self.hass.services.async_call.call_args.args,('button','press',{'entity_id':'button.fan_down'}))
  self.assertIsNone(self.value(r)['panel']['slots'][0]['controls'][2]['value'])
 async def test_power_and_unknown_state(self):
  r=await self.view.post(Request(self.user,{'slot':1,'option':'power','value':False}),'panel1');self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args,('button','press',{'entity_id':'button.off'}))
  self.assertIsNone(self.value(r)['panel']['slots'][0]['controls'][0]['value'])
 async def test_numeric_range_and_step(self):
  config=self.entry.data['custom_1'];config['temperature_value']='number.target'
  class Numeric(State):
   def as_dict(self):return dict(entity_id=self.entity,state='24',attributes=self.attrs)
  self.states['number.target']=Numeric('number.target',min=16,max=30,step=.5)
  r=await self.view.post(Request(self.user,{'slot':1,'option':'temperature','delta':2}),'panel1');self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args,('number','set_value',{'entity_id':'number.target','value':25}))
  r=await self.view.post(Request(self.user,{'slot':1,'option':'temperature','value':31}),'panel1');self.assertEqual(r.status,400)
 async def test_no_absolute_value_for_button_only(self):
  r=await self.view.post(Request(self.user,{'slot':1,'option':'temperature','value':26}),'panel1');self.assertEqual(r.status,400);self.hass.services.async_call.assert_not_called()
 async def test_action_permissions_checked_before_first_pulse(self):
  self.permissions.check_entity=lambda entity,policy:policy!='control'
  r=await self.view.post(Request(self.user,{'slot':1,'option':'fan','delta':4}),'panel1');self.assertEqual(r.status,403);self.hass.services.async_call.assert_not_called()
 async def test_one_direction_and_unavailable(self):
  del self.entry.data['custom_1']['fan_down']
  r=await self.view.post(Request(self.user,{'slot':1,'option':'fan','delta':-1}),'panel1');self.assertEqual(r.status,400)
  del self.states['button.fan_up']
  r=await self.view.post(Request(self.user,{'slot':1,'option':'fan','delta':1}),'panel1');self.assertEqual(r.status,400)
 async def test_mapping_flow(self):
  f=flow.KeyboardConfigFlow();r=await f.async_step_user({'name':'键盘','kind_1':'climate'})
  self.assertEqual(r['step_id'],'mapping');self.assertEqual(r['description_placeholders']['slot'],'1')
  r=await f.async_step_mapping({'name':'空调','fan_down':'button.fan_down'});self.assertEqual(r['type'],'create_entry')
  self.assertEqual(r['data']['custom_1']['fan_down'],'button.fan_down')
 async def test_custom_light_script_switch_and_number(self):
  self.entry.data['custom_1']={'kind':'light','name':'灯','power_on':'script.lights_on','power_off':'switch.lights','brightness_up':'input_button.more'}
  for entity in ('script.lights_on','switch.lights','input_button.more'):self.states[entity]=State(entity)
  r=await self.view.post(Request(self.user,{'slot':1,'option':'power','delta':1}),'panel1');self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args,('script','turn_on',{'entity_id':'script.lights_on'}))
  r=await self.view.post(Request(self.user,{'slot':1,'option':'power','delta':-1}),'panel1');self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args,('switch','turn_off',{'entity_id':'switch.lights'}))
 async def test_invalid_mapping_domains(self):
  composite=__import__('c5_keyboard_test.composite',fromlist=['*'])
  for data in ({'kind':'climate','name':'x','power_on':'sensor.temp'},{'kind':'climate','name':'x','power_on':'button.x','pulse_interval':float('nan')},{'kind':'light','name':'x','power_state':'switch.x'}):
   with self.assertRaises(ValueError):composite.validate_mapping(data)
 async def test_read_permission_hides_composite(self):
  self.permissions.check_entity=lambda e,p:False
  r=await self.view.get(Request(self.user),'panel1');slot=self.value(r)['slots'][0]
  self.assertNotIn('name',slot);self.assertNotIn('controls',slot)
 async def test_switch_back_to_standard_clears_composite(self):
  f=flow.KeyboardOptionsFlow();f.config_entry=self.entry;f.hass=self.hass
  r=await f.async_step_init({'name':'new','kind_1':'standard','device_1':'climate.ac'})
  self.assertEqual(r['type'],'create_entry');self.assertNotIn('custom_1',r['data'])
# Existing HandlerTests run unchanged as standard-entity regression tests.
for name in list(HandlerTests.__dict__):
 if name.startswith('test_'):setattr(CompositeTests,name,None)
class UniversalTests(HandlerTests):
 async def asyncSetUp(self):
  await super().asyncSetUp()
  self.custom=__import__('c5_keyboard_test.custom',fromlist=['*']);self.devices=__import__('c5_keyboard_test.devices',fromlist=['*'])
 def state(self,entity,status='on',**attrs):
  return types.SimpleNamespace(as_dict=lambda:dict(entity_id=entity,state=status,attributes=attrs))
 def configure(self,controls):
  self.entry.data={'name':'通用面板','custom_1':self.custom.validate(dict(kind='custom',name='卧室空调',category='climate',controls=controls,pulse_interval=0))}
 async def test_numeric_target_contract(self):
  self.states['climate.ac'].attrs['target_temp_step']=.5
  full=self.value(await self.view.get(Request(self.user),'panel1'))
  for slot,key,expected in [(2,'brightness',(0,100,5,50)),(2,'color_temperature',(2700,6500,100,4000)),(1,'temperature',(16,30,.5,24))]:
   request=Request(self.user);request.query={'slot':str(slot),'compact':'1'}
   compact=self.value(await self.view.get(request,'panel1'))
   for item in (compact['slots'][0],full['slots'][slot-1]):
    c=next(x for x in item['controls'] if x['key']==key)
    self.assertTrue(c['absolute'])
    self.assertEqual(tuple(c[k] for k in ('minimum','maximum','step','value')),expected)
    self.assertNotIn('absolute',item['controls'][0])
  r=await self.view.post(Request(self.user,dict(slot=1,option='temperature',value=26.5)),'panel1')
  self.assertEqual(r.status,200)
  self.assertEqual(self.hass.services.async_call.call_args.args[2]['temperature'],26.5)
  r=await self.view.post(Request(self.user,dict(slot=2,option='brightness',value=105)),'panel1')
  self.assertEqual(r.status,400);self.assertEqual(self.hass.services.async_call.await_count,1)
 async def test_absolute_requires_a_reliable_standard_target(self):
  self.states['climate.ac'].attrs.pop('max_temp')
  self.states['light.lamp'].attrs.pop('brightness')
  self.entry.data.update(device_3='media_player.tv',media_3={'next':'button.next'},device_4='number.s')
  self.states['media_player.tv']=self.state('media_player.tv',volume_level=.13,supported_features=4)
  self.states['number.s']=self.state('number.s','4',min=0,max=10,step=3)
  items=self.value(await self.view.get(Request(self.user),'panel1'))['slots']
  for index,key in [(0,'temperature'),(1,'brightness'),(2,'track'),(3,'value')]:
   c=next(x for x in items[index]['controls'] if x['key']==key)
   self.assertNotIn('absolute',c)
  self.assertTrue(next(x for x in items[2]['controls'] if x['key']=='volume')['absolute'])
  self.configure([dict(label='温度',mode='buttons',up='button.temp_up',down='button.temp_down')])
  for entity in ('button.temp_up','button.temp_down'):self.states[entity]=self.state(entity,'unknown')
  c=self.value(await self.view.get(Request(self.user),'panel1'))['slots'][0]['controls'][0]
  self.assertEqual(c['kind'],'number');self.assertNotIn('absolute',c)
 async def test_reversal_and_independent_confirmation(self):
  async def light():
   panel=self.value(await self.view.get(Request(self.user),'panel1'))
   return {c['key']:c for c in panel['slots'][1]['controls']}
  for key,value in [('color_temperature',4100),('brightness',65),('brightness',60)]:
   request=Request(self.user,dict(slot=2,option=key,value=value))
   self.assertEqual((await self.view.post(request,'panel1')).status,200)
  self.states['light.lamp'].attrs['brightness']=166  # 65%, an intermediate report
  self.assertEqual((await light())['brightness']['requested_value'],60)
  self.states['light.lamp'].attrs['brightness']=153
  controls=await light()
  self.assertNotIn('pending',controls['brightness'])
  self.assertTrue(controls['color_temperature']['pending'])
  self.states['light.lamp'].attrs.update(brightness=128,color_temp_kelvin=4100)
  controls=await light()
  self.assertNotIn('pending',controls['brightness'])
  self.assertNotIn('pending',controls['color_temperature'])
  await self.view.post(Request(self.user,dict(slot=2,option='brightness',delta=1)),'panel1')
  self.assertEqual(self.hass.services.async_call.call_args.args[2]['brightness_pct'],55)
 async def test_custom_button_temperatures(self):
  self.configure([dict(label='温度',mode='buttons',up='button.temp_up',down='button.temp_down',up_label='升温',down_label='降温')])
  for e in ('button.temp_up','button.temp_down'):self.states[e]=self.state(e,'unknown')
  for delta,entity in ((2,'button.temp_up'),(-3,'button.temp_down')):
   self.hass.services.async_call.reset_mock()
   r=await self.view.post(Request(self.user,dict(slot=1,option='c1',delta=delta)),'panel1')
   self.assertEqual(r.status,200);self.assertEqual(self.hass.services.async_call.await_count,abs(delta));self.assertEqual(self.hass.services.async_call.call_args.args[2]['entity_id'],entity)
   self.assertIsNone(self.value(r)['panel']['slots'][0]['controls'][0]['value'])
  self.assertEqual((await self.view.post(Request(self.user,dict(slot=1,option='c1',value=26)),'panel1')).status,400)
 async def test_eight_controls_and_reported_feedback(self):
  self.configure([dict(label='控制'+str(i),mode='buttons',up='script.more',feedback='sensor.target') for i in range(8)])
  self.states['script.more']=self.state('script.more','off');self.states['sensor.target']=self.state('sensor.target','24',unit_of_measurement='°C')
  data=self.value(await self.view.get(Request(self.user),'panel1'))['slots'][0]
  self.assertEqual([c['key'] for c in data['controls']],['c'+str(i) for i in range(1,9)])
  self.assertEqual(data['controls'][7]['value'],24);self.assertEqual(data['controls'][7]['unit'],'°C')
 async def test_custom_entity_pending(self):
  self.configure([dict(label='设置温度',mode='entity',entity='climate.ac',feature='temperature')])
  for _ in range(3):r=await self.view.post(Request(self.user,dict(slot=1,option='c1',delta=1)),'panel1')
  self.assertEqual(r.status,200);self.assertEqual(self.hass.services.async_call.call_args.args[2]['temperature'],27)
  c=self.value(r)['panel']['slots'][0]['controls'][0];self.assertEqual(c['value'],24);self.assertEqual(c['requested_value'],27)
  for temp in (27,25):
   self.states['climate.ac'].attrs['temperature']=temp
   c=self.value(await self.view.get(Request(self.user),'panel1'))['slots'][0]['controls'][0]
   self.assertNotIn('pending',c)
   self.assertEqual(c['value'],temp)
 async def test_custom_readonly(self):
  self.configure([dict(label='室温',mode='readonly',feedback='sensor.room')]);self.states['sensor.room']=self.state('sensor.room','22')
  r=await self.view.post(Request(self.user,dict(slot=1,option='c1',delta=1)),'panel1');self.assertEqual(r.status,400);self.hass.services.async_call.assert_not_called()
  c=self.value(await self.view.get(Request(self.user),'panel1'))['slots'][0];self.assertTrue(c['available']);self.assertFalse(c['controls'][0]['supported'])
 async def test_custom_permission_and_wrong_key(self):
  self.configure([dict(label='操作',mode='buttons',up='button.up')]);self.states['button.up']=self.state('button.up','unknown')
  self.permissions.check_entity=lambda e,p:p!='control'
  self.assertEqual((await self.view.post(Request(self.user,dict(slot=1,option='c1',delta=1)),'panel1')).status,403)
  self.permissions.check_entity=lambda e,p:False
  data=self.value(await self.view.get(Request(self.user),'panel1'))['slots'][0];self.assertNotIn('controls',data);self.assertNotIn('name',data)
  self.hass.services.async_call.assert_not_called()
 async def test_expanded_standard_services(self):
  cases=[('fan.fan',dict(percentage=40,percentage_step=5,supported_features=1), 'percentage',1,'set_percentage','percentage',45),
   ('cover.curtain',dict(current_position=50,supported_features=15),'position',-1,'set_cover_position','position',45),
   ('media_player.tv',dict(volume_level=.13,supported_features=4),'volume',1,'volume_set','volume_level',.18),
   ('humidifier.h',dict(humidity=50,min_humidity=30,max_humidity=80),'humidity',1,'set_humidity','humidity',55),
   ('water_heater.h',dict(temperature=40,min_temp=30,max_temp=75),'temperature',1,'set_temperature','temperature',41),
   ('number.n',dict(min=0,max=10,step=.5),'value',1,'set_value','value',4.5)]
  for entity,attrs,key,delta,service,param,value in cases:
   snapshot=self.state(entity,'4' if entity.startswith('number') else 'on',**attrs).as_dict();requests,target=self.devices.plan(snapshot,key,dict(delta=delta));self.assertEqual(requests[0][1],service);self.assertAlmostEqual(requests[0][2][param],value)
 async def test_capabilities_and_asymmetric_actions(self):
  snapshot=self.state('media_player.tv',supported_features=128).as_dict()
  items=self.devices.public(snapshot);self.assertFalse(next(c for c in items if c['key']=='volume')['supported'])
  with self.assertRaises(ValueError):self.devices.plan(snapshot,'power',dict(delta=-1))
  self.assertEqual(self.devices.plan(snapshot,'power',dict(delta=1))[0][0][1],'turn_on')
 async def test_stateless_scene_and_unknown(self):
  for domain,service in (('scene','turn_on'),('script','turn_on'),('button','press')):
   req,value=self.devices.plan(self.state(domain+'.x','unknown').as_dict(),'execute',dict(delta=1));self.assertEqual(req[0][1],service);self.assertIsNone(value)
 async def test_cover_stop_vacuum_and_lock(self):
  for entity,key,delta,features,service in [('cover.c','stop',1,8,'stop_cover'),('vacuum.v','clean',-1,16,'return_to_base'),('lock.l','lock',-1,0,'unlock')]:
   req,_=self.devices.plan(self.state(entity,supported_features=features).as_dict(),key,dict(delta=delta));self.assertEqual(req[0][1],service)
 async def test_compact_slot_and_large_choices(self):
  self.states['climate.ac'].attrs['hvac_modes']=['mode'+str(i) for i in range(5000)]
  request=Request(self.user);request.query={'slot':'1','compact':'1'}
  response=await self.view.get(request,'panel1');data=self.value(response)
  self.assertEqual(len(data['slots']),1);self.assertLess(len(response.body),16384);self.assertNotIn('choices',data['slots'][0]['controls'][1])
  request=Request(self.user,dict(slot=1,option='temperature',delta=1));request.query={'slot':'2','compact':'1'}
  r=await self.view.post(request,'panel1');self.assertEqual(self.value(r)['panel']['slots'][0]['slot'],2)
 async def test_names_persist_and_admin_only(self):
  view=integration.KeyboardNamesView(self.hass)
  r=await view.post(Request(self.user,dict(slot=1,name='卧室')),'panel1');self.assertEqual(r.status,403)
  self.user.is_admin=True
  def update(entry,**kw):entry.options=kw['options']
  self.hass.config_entries.async_update_entry=update
  r=await view.post(Request(self.user,dict(slot=1,name='卧室')),'panel1');self.assertEqual(r.status,200);self.assertEqual(self.value(r)['panel']['slots'][0]['name'],'卧室')
  self.assertEqual((await view.post(Request(self.user,dict(slot=1,name='x'*33)),'panel1')).status,400)
 async def test_custom_flow_buttons_and_entity_feature(self):
  f=flow.KeyboardConfigFlow();f.hass=self.hass
  r=await f.async_step_user(dict(name='控制器',kind_1='custom'));self.assertEqual(r['step_id'],'custom')
  r=await f.async_step_custom(dict(name='卧室',category='climate',count=2,pulse_interval=.15));self.assertEqual(r['step_id'],'control')
  r=await f.async_step_control(dict(label='温度',mode='buttons',up='button.up',down='button.down'));self.assertEqual(r['description_placeholders']['index'],'2')
  r=await f.async_step_control(dict(label='模式',mode='entity',entity='climate.ac'));self.assertEqual(r['step_id'],'feature')
  r=await f.async_step_feature(dict(feature='mode'));self.assertEqual(r['type'],'create_entry');self.assertEqual(r['data']['custom_1']['controls'][1]['feature'],'mode')
 async def test_custom_validation(self):
  base=dict(kind='custom',category='climate',name='卧室',controls=[dict(label='温度',mode='buttons',up='button.up')])
  for change in [dict(controls=base['controls']*9),dict(pulse_interval=float('nan')),dict(controls=[dict(label='x',mode='buttons',up='sensor.not_action')]),dict(controls=[dict(label='x',mode='entity',entity='climate.x',feature='injected;bad')])]:
   with self.assertRaises(ValueError):self.custom.validate(dict(base,**change))
 async def test_custom_options_preserved(self):
  self.configure([dict(label='温度',mode='buttons',up='button.up')])
  f=flow.KeyboardOptionsFlow();f.config_entry=self.entry;f.hass=self.hass
  r=await f.async_step_init();self.assertEqual(r['step_id'],'devices');self.assertEqual(r['type'],'menu')
  r=await f.async_step_init(dict(name='新名称',kind_1='custom',alias_1='卧室'));self.assertEqual(r['step_id'],'custom')
  r=await f.async_step_custom(dict(name='空调',category='climate',count=1,pulse_interval=.1));self.assertEqual(r['step_id'],'control')
  r=await f.async_step_control(dict(label='降温',mode='buttons',down='button.down'));self.assertEqual(r['data']['custom_1']['controls'][0]['down'],'button.down')
 async def test_no_secret_in_payload(self):
  data=self.value(await self.view.get(Request(self.user),'panel1'));self.assertNotIn('token',str(data));self.assertNotIn('_service',str(data))
for name in list(HandlerTests.__dict__):
 if name.startswith('test_'):setattr(UniversalTests,name,None)
class DeviceManagerTests(HandlerTests):
 async def manager(self,current=None):
  f=flow.KeyboardOptionsFlow();f.config_entry=types.SimpleNamespace(entry_id='panel1',options={},data=current or {'name':'我的家'});f.hass=self.hass
  await f.async_step_init();return f
 async def test_single_configuration(self):
  f=flow.KeyboardConfigFlow()
  result=await f.async_step_user()
  self.assertEqual(result['step_id'],'devices')
  self.assertIn('add',result['menu_options'])
  self.assertNotIn('panel_name',result['menu_options'])
  f._async_current_entries=lambda:[self.entry]
  self.assertEqual((await f.async_step_user())['reason'],'single_instance_allowed')
 async def test_legacy_extra_entry_is_inactive(self):
  other=types.SimpleNamespace(entry_id='panel2',disabled_by=None)
  self.hass.config_entries.async_entries=lambda domain:[self.entry,other]
  await integration.async_setup_entry(self.hass,other)
  self.assertEqual(list(self.hass.data['c5_keyboard']['entries']),['panel1'])
  self.assertEqual((await self.view.get(Request(self.user),'panel2')).status,404)
  f=flow.KeyboardOptionsFlow();f.hass=self.hass;f.config_entry=other
  self.assertEqual((await f.async_step_init())['reason'],'inactive_entry')
 async def test_keyboard_profiles_keep_six_keys_separate(self):
  a,b='DialtaroKeyX1-000000000001','DialtaroKeyX1-000000000002'
  self.hass.data['c5_keyboard']['entries']['panel1']['secure_links']=types.SimpleNamespace(links={a:{},b:{}})
  f=await self.manager()
  self.assertEqual((await f.async_step_keyboard_1())['description_placeholders']['selected_serial'],a)
  await f.async_step_add(dict(slot='3',name='测试设备',kind='standard',entity='climate.ac'))
  f.config_entry.options=(await f.async_step_finish())['data']
  await f.async_step_keyboard_2()
  self.assertEqual(f._slots(),[])
  await f.async_step_add(dict(slot='3',name='测试设备',kind='standard',entity='light.lamp'))
  f.config_entry.options=(await f.async_step_finish())['data']
  await f.async_step_keyboard_1()
  self.assertEqual(f._draft['device_3'],'climate.ac')
  self.assertEqual(f.config_entry.options['keyboard_profiles'][b]['device_3'],'light.lamp')
  self.assertNotIn('device_3',f.config_entry.options)
 async def test_add_directly_to_key_three(self):
  f=await self.manager();r=await f.async_step_add();self.assertEqual(r['step_id'],'add')
  self.assertEqual(set(m.schema for m in r['data_schema'].schema),{'slot','name','kind','entity','icon','_nav'})
  r=await f.async_step_add(dict(slot='3',name='卧室空调',kind='standard',entity='climate.ac'))
  self.assertEqual(r['type'],'menu');self.assertIn('slot_3',r['menu_options']);self.assertNotIn('slot_1',r['menu_options'])
  r=await f.async_step_finish();self.assertEqual(r['data'],dict(name='我的家',alias_3='卧室空调',device_3='climate.ac',icon_3='default'))
 async def test_add_two_devices_without_overwriting_first(self):
  f=await self.manager()
  await f.async_step_add(dict(slot='3',name='测试设备',kind='standard',entity='climate.ac'))
  r=await f.async_step_add(dict(slot='6',name='测试设备',kind='standard',entity='light.lamp'))
  self.assertTrue({'slot_3','slot_6'}<=set(r['menu_options']))
  r=await f.async_step_finish();self.assertEqual(r['data']['device_3'],'climate.ac');self.assertEqual(r['data']['device_6'],'light.lamp')
 async def test_duplicate_slot_and_entity_rejected(self):
  f=await self.manager({'name':'home','device_3':'climate.ac'});original=dict(f._draft)
  for data in (dict(slot='3',name='测试设备',kind='standard',entity='light.lamp'),dict(slot='4',name='测试设备',kind='standard',entity='climate.ac'),dict(slot=True,name='测试设备',kind='standard',entity='light.lamp'),dict(slot='0',name='测试设备',kind='standard',entity='light.lamp')):
   r=await f.async_step_add(data);self.assertEqual(r['errors']['base'],'invalid_device');self.assertEqual(f._draft,original)
 async def test_custom_device_commits_to_list_only(self):
  f=await self.manager();r=await f.async_step_add(dict(slot='3',name='卧室',kind='custom'))
  self.assertEqual(r['step_id'],'custom')
  await f.async_step_custom(dict(name='红外空调',category='climate',count=1,pulse_interval=.15))
  r=await f.async_step_control(dict(label='温度',mode='buttons',up='button.up',down='button.down'))
  self.assertEqual(r['type'],'menu');self.assertIn('slot_3',r['menu_options'])
  saved=await f.async_step_finish();self.assertEqual(saved['data']['custom_3']['controls'][0]['down'],'button.down')
 async def test_move_custom_device_keeps_all_controls(self):
  mapping=dict(kind='custom',name='红外空调',category='climate',controls=[dict(key='c1',label='温度',mode='buttons',up='button.up',down='button.down')])
  current=dict(name='home',custom_3=mapping,device_6='light.lamp');f=await self.manager(current)
  r=await f.async_step_slot_3();self.assertIn('edit_device',r['menu_options']);self.assertIn('configure',r['menu_options'])
  await f.async_step_identity(dict(slot='2',name='书房空调'))
  saved=(await f.async_step_finish())['data'];self.assertNotIn('custom_3',saved);self.assertEqual(saved['custom_2'],dict(mapping,name='书房空调'));self.assertEqual(saved['alias_2'],'书房空调');self.assertEqual(saved['device_6'],'light.lamp')
  self.assertIn('custom_3',current);self.assertNotIn('custom_2',current)
 async def test_cannot_move_to_occupied_key(self):
  f=await self.manager(dict(name='home',device_3='climate.ac',device_6='light.lamp'))
  await f.async_step_slot_3();r=await f.async_step_identity(dict(slot='6',name='bad'))
  self.assertEqual(r['errors']['base'],'invalid_device');self.assertEqual(f._draft['device_6'],'light.lamp')
 async def test_remove_requires_confirmation_and_preserves_ha_entity(self):
  f=await self.manager(dict(name='home',device_3='climate.ac',alias_3='卧室'))
  await f.async_step_slot_3();await f.async_step_remove(dict(confirm=False));self.assertIn('device_3',f._draft)
  await f.async_step_remove(dict(confirm=True));self.assertNotIn('device_3',f._draft);self.assertNotIn('alias_3',f._draft)
  self.assertIn('climate.ac',self.states);self.hass.services.async_call.assert_not_called()
 async def test_six_devices_hide_add_and_do_not_crash(self):
  f=await self.manager(dict(name='full',**{'device_'+str(i):'switch.x'+str(i) for i in range(1,7)}))
  r=await f.async_step_devices();self.assertNotIn('add',r['menu_options']);self.assertEqual(sum(k.startswith('slot_') for k in r['menu_options']),6)
  r=await f.async_step_add();self.assertEqual(r['step_id'],'devices')
 async def test_replace_source_after_move_cleans_old_key(self):
  f=await self.manager(dict(name='home',device_3='climate.ac',alias_3='旧名'))
  await f.async_step_slot_3();r=await f.async_step_edit_device(dict(slot='2',name='测试设备',kind='standard',entity='light.lamp'))
  self.assertEqual(r['type'],'menu');self.assertNotIn('device_3',f._draft);self.assertNotIn('alias_3',f._draft);self.assertEqual(f._draft['device_2'],'light.lamp')
 async def test_legacy_mapping_edit_preserves_other_slots(self):
  mapping=dict(kind='climate',name='IR',temperature_up='button.up',temperature_down='button.down')
  f=await self.manager(dict(name='home',custom_3=mapping,device_6='light.lamp'))
  await f.async_step_slot_3();r=await f.async_step_configure();self.assertEqual(r['step_id'],'mapping')
  r=await f.async_step_mapping(dict(name='IR2',temperature_up='button.up',temperature_down='button.down'))
  self.assertEqual(r['type'],'menu');self.assertEqual(f._draft['custom_3']['name'],'IR2');self.assertEqual(f._draft['device_6'],'light.lamp')
 async def test_initial_draft_cancellation_never_mutates_entry(self):
  current=dict(name='home',device_3='climate.ac');f=await self.manager(current)
  await f.async_step_add(dict(slot='6',name='测试设备',kind='standard',entity='light.lamp'))
  self.assertEqual(f.config_entry.data,current);self.assertNotIn('device_6',current)
 async def test_legacy_name_and_devices_preserved(self):
  f=await self.manager(dict(name='home',device_3='climate.ac'))
  r=await f.async_step_finish()
  self.assertEqual(r['data'],dict(name='home',device_3='climate.ac'))
 async def test_unconfigured_menu_cannot_open_phantom_device(self):
  f=await self.manager();r=await f.async_step_slot_3();self.assertEqual(r['step_id'],'devices');self.assertNotIn('slot_3',r['menu_options'])
for name in list(HandlerTests.__dict__):
 if name.startswith('test_'):setattr(DeviceManagerTests,name,None)
class RemoteAndNavigationTests(HandlerTests):
 async def asyncSetUp(self):
  await super().asyncSetUp()
  self.entry.data={'name':'IR','custom_1':dict(kind='climate',name='卧室空调',power_on='button.on',power_off='button.off',temperature_up='button.up',temperature_down='button.down',fan_up='button.fan_up',fan_down='button.fan_down',mode_up='button.mode_up',mode_down='button.mode_down',pulse_interval=0)}
  for entity in ('button.on','button.off','button.up','button.down','button.fan_up','button.fan_down','button.mode_up','button.mode_down'):self.states[entity]=State(entity)
 def controls(self,response):return {c['key']:c for c in self.value(response)['slots'][0]['controls']}
 async def get(self):return self.controls(await self.view.get(Request(self.user),'panel1'))
 async def post(self,option,delta):return await self.view.post(Request(self.user,dict(slot=1,option=option,delta=delta)),'panel1')
 async def manager(self):
  f=flow.KeyboardOptionsFlow();f.config_entry=self.entry;f.hass=self.hass;await f.async_step_init();return f
 async def test_menu_titles_never_require_formatjs_values(self):
  import re
  for filename in ('strings.json','translations/zh-Hans.json','translations/en.json'):
   data=json.loads((base/filename).read_text(encoding='utf8'))
   for section in ('config','options'):
    for step in data[section]['step'].values():self.assertFalse(re.search(r'{[^}]+}',step.get('title','')))
 async def test_compact_configuration_text(self):
  import re
  localized=[]
  for filename in ('strings.json','frontend/strings.json','translations/zh-Hans.json','translations/en.json'):
   words=json.loads((base/filename).read_text(encoding='utf8'))
   localized.append(words)
   for section in ('config','options'):
    for name,step in words[section]['step'].items():
     if name in ('device','remove'):
      self.assertEqual(step['description'],'{device}')
     else:self.assertNotIn('description',step)
    self.assertTrue(words[section]['step']['remove']['data']['confirm'])
    self.assertTrue(words[section]['step']['mapping']['data']['power_on'])
  self.assertEqual(localized[0],localized[1])
  self.assertEqual(localized[0],localized[2])
  path=re.search(r'/c5-keyboard-assets/([\w.-]+\.js)',(base/'panel.py').read_text(encoding='utf8')).group(1)
  js=(base/'frontend'/path).read_text(encoding='utf8')
  self.assertNotIn('w.description)',js)
  self.assertNotIn('"hint"',js)
  self.assertIn('description_placeholders?.device',js)
 async def test_top_back_entry_and_invalid_form_back(self):
  f=await self.manager();r=await f.async_step_slot_1();self.assertEqual(next(iter(r['menu_options'])),'devices')
  r=await f.async_step_identity();self.assertIn('_nav',[m.schema for m in r['data_schema'].schema])
  nav=r['data_schema']({'_nav':'back'});r=await f.async_step_identity(nav);self.assertEqual(r['step_id'],'device');self.assertEqual(f._draft,self.entry.data)
 async def test_back_through_custom_controls_preserves_draft(self):
  f=await self.manager();await f.async_step_add(dict(slot='3',kind='custom',name='自定义'))
  await f.async_step_custom(dict(name='空调',category='climate',count=2,pulse_interval=0))
  await f.async_step_control(dict(label='开关',mode='buttons',up='button.on',down='button.off'))
  self.assertEqual(len(f._custom['controls']),1)
  r=await f.async_step_control({'_nav':'back'});self.assertEqual(r['step_id'],'control');self.assertEqual(len(f._custom['controls']),0)
  await f.async_step_control(dict(label='电源',mode='buttons',up='button.on',down='button.off'))
  r=await f.async_step_control(dict(label='温度',mode='buttons',up='button.up',down='button.down'))
  self.assertEqual(r['step_id'],'devices');self.assertEqual(len(f._draft['custom_3']['controls']),2);self.assertEqual(f._draft['custom_1'],self.entry.data['custom_1'])
 async def test_remote_power_survives_return_and_reload(self):
  self.assertEqual((await self.post('power',1)).status,200)
  c=(await self.get())['power'];self.assertIsNone(c['value']);self.assertTrue(c['display_value']);self.assertEqual(c['state_source'],'remote')
  await integration.async_unload_entry(self.hass,self.entry);await integration.async_setup_entry(self.hass,self.entry)
  self.assertTrue((await self.get())['power']['display_value'])
  await self.post('power',-1);self.assertFalse((await self.get())['power']['display_value'])
 async def test_same_number_after_restart_and_external_changes(self):
  class Setpoint(State):
   value='28'
   def as_dict(self):return dict(entity_id=self.entity,state=self.value,attributes=self.attrs)
  mapping=dict(kind='climate',name='IR',temperature_state='number.target',temperature_value='number.target',mode_select='select.mode',mode_state='select.mode')
  self.entry.data['custom_1']=mapping
  self.states['select.mode']=State('select.mode',options=['on','off'])
  temp=self.states['number.target']=Setpoint('number.target',min='16',max='30',step='1',target_temperature=26,current_temperature=19)
  await integration.async_unload_entry(self.hass,self.entry);await integration.async_setup_entry(self.hass,self.entry)
  request=Request(self.user);request.query={'compact':'1','slot':'1'}
  def compact():
   return next(c for c in integration.response_payload(self.hass,self.entry,self.user,request)['slots'][0]['controls'] if c['key']=='temperature')
  c=compact()
  self.assertEqual((c['value'],c['display_value'],c['state_source'],c['unit'],c['absolute']),(28,28,'reported','°C',True))
  self.assertEqual(self.value(await self.post('temperature',1))['requested_value'],29)
  self.assertEqual(compact()['display_value'],29)
  temp.value='27'
  self.assertEqual(compact()['display_value'],27)
  self.assertFalse(compact().get('pending'))
  temp.value='unknown'
  self.assertIsNone(compact()['display_value'])
  self.assertFalse(compact().get('absolute'))
  temp.value='28.0';del mapping['temperature_state']
  mapping['state_entity']='climate.ir'
  self.states['climate.ir']=State('climate.ir',temperature=26)
  self.assertEqual(compact()['display_value'],28)
  temp.value='unavailable';self.assertEqual(compact()['display_value'],26)

 async def test_distinct_fan_sources(self):
  from c5_keyboard_test.composite import validate_mapping
  mapping=self.entry.data['custom_1']
  mapping.update(mode_state='climate.ir',fan_state='climate.ir')
  self.states['climate.ir']=State('climate.ir',fan_mode='low')
  c=await self.get()
  self.assertEqual((c['mode']['display_value'],c['fan']['display_value']),('制冷','低速'))
  class Reading(State):
   def as_dict(self):return dict(entity_id=self.entity,state='3',attributes=self.attrs)
  for source,expected in [('number.speed','3档'),('input_number.speed','3档'),('sensor.speed','3档'),('fan.ac','60%')]:
   mapping['fan_state']=source;validate_mapping(mapping)
   self.states[source]=Reading(source,percentage=60)
   self.assertEqual((await self.get())['fan']['display_value'],expected)
  mapping.update(mode_state='select.mode',fan_state='select.mode',state_entity='climate.ir')
  self.states['select.mode']=State('select.mode',options=['on','off'])
  self.assertEqual((await self.get())['fan']['display_value'],'低速')

 async def test_temperature_from_ir_setpoint_after_restart(self):
  config=self.entry.data['custom_1']
  config.update(temperature_state='sensor.ir_setpoint')
  class Reading(State):
   value='28 ℃'
   def as_dict(self):return dict(entity_id=self.entity,state=self.value,attributes=self.attrs)
  sensor=self.states['sensor.ir_setpoint']=Reading('sensor.ir_setpoint',current_temperature=19)
  await integration.async_unload_entry(self.hass,self.entry);await integration.async_setup_entry(self.hass,self.entry)
  request=Request(self.user);request.query={'compact':'1','slot':'1'}
  temp=next(c for c in integration.response_payload(self.hass,self.entry,self.user,request)['slots'][0]['controls'] if c['key']=='temperature')
  self.assertEqual((temp['value'],temp['display_value'],temp['state_source']),(28,28,'reported'))
  response=await self.post('temperature',1)
  self.assertEqual(self.value(response)['requested_value'],29)
  sensor.value='27.5°C'
  c=(await self.get())['temperature']
  self.assertEqual(c['display_value'],27.5);self.assertFalse(c.get('pending'))
  sensor.value='unknown';sensor.attrs.update(target_temperature='29.0')
  self.assertEqual((await self.get())['temperature']['display_value'],29)
  config['temperature_state']='climate.ac'
  self.states['climate.ac']=State('climate.ac',temperature=28,current_temperature=20)
  self.assertEqual((await self.get())['temperature']['display_value'],28)
 async def test_missing_explicit_feedback_never_seeds_or_blocks_buttons(self):
  self.entry.data['custom_1']['temperature_state']='sensor.ir_setpoint'
  for val in (None,'unavailable','unknown','26–30','28%'):
   if val is not None:
    class Reading(State):
     def as_dict(self):return dict(entity_id=self.entity,state=val,attributes={'current_temperature':26})
    self.states['sensor.ir_setpoint']=Reading('sensor.ir_setpoint')
   for delta in (1,-1):
    before=self.hass.services.async_call.await_count
    self.assertEqual((await self.post('temperature',delta)).status,200)
    self.assertEqual(self.hass.services.async_call.await_count,before+1)
    c=(await self.get())['temperature']
    self.assertIsNone(c['display_value']);self.assertEqual(c['state_source'],'unknown')
 async def test_all_device_pairs_and_terminal_save(self):
  self.hass.config_entries.async_update_entry=lambda entry,**kw:setattr(entry,'options',kw['options'])
  for icon in flow.ICONS.keys()-{'default'}:
   f=await self.manager()
   r=await f.async_step_add()
   r=await f.async_step_add(r['data_schema'](dict(slot='2',kind='combined',icon=icon,name='test')))
   if icon in ('climate','light'):
    self.assertEqual(r['step_id'],'mapping')
    r=await f.async_step_mapping(r['data_schema'](dict(name='test',power_on='button.on',_save_stay=True)))
   else:
    self.assertEqual(r['step_id'],'custom')
    data=r['data_schema'](dict(name='test',count=1))
    self.assertEqual(data['category'],flow.CATEGORIES.get(icon,icon))
    r=await f.async_step_custom(data)
    self.assertEqual(r['step_id'],'control')
    r=await f.async_step_control(r['data_schema'](dict(label='test',mode='buttons',up='button.on',_save_stay=True)))
   self.assertTrue(r.get('saved'),icon);self.assertEqual(self.entry.options['icon_2'],icon)
   self.assertIn('custom_1',self.entry.options)
   self.entry.options={}
 async def test_temperature_accumulates_and_stays_labeled_remote(self):
  await self.post('temperature',1);await self.post('temperature',1)
  c=(await self.get())['temperature'];self.assertEqual(c['display_value'],28);self.assertIsNone(c['value']);self.assertEqual(c['state_source'],'remote');self.assertEqual(c['role'],'temperature')
 async def test_temperature_boundary_does_not_send_extra_press(self):
  await self.post('temperature',4);count=self.hass.services.async_call.await_count
  r=await self.post('temperature',1);self.assertEqual(r.status,200);self.assertEqual(self.hass.services.async_call.await_count,count);self.assertEqual((await self.get())['temperature']['display_value'],30)
 async def test_custom_step_and_calibration(self):
  f=await self.manager();await f.async_step_slot_1()
  config=dict(enabled=True,initial_power='on',temperature_min=16,temperature_max=30,temperature_step=.5,initial_temperature=22,mode_choices='cool,heat',initial_mode='cool',fan_choices='auto,low,high',initial_fan='auto',calibrate=True)
  r=await f.async_step_remote(config);self.assertEqual(r['step_id'],'device')
  self.entry.options=(await f.async_step_finish())['data'];await self.post('temperature',2)
  self.assertEqual((await self.get())['temperature']['display_value'],23)
 async def test_mode_fan_model_values_and_reload(self):
  await self.post('mode',-1);await self.post('fan',3)
  c=await self.get();self.assertEqual(c['mode']['display_value'],'制热');self.assertEqual(c['fan']['display_value'],'高速')
  await integration.async_unload_entry(self.hass,self.entry);await integration.async_setup_entry(self.hass,self.entry)
  c=await self.get();self.assertEqual(c['fan']['display_value'],'高速')
 async def test_actual_climate_feedback_has_priority(self):
  self.entry.data['custom_1']['state_entity']='climate.ac'
  c=await self.get();self.assertTrue(c['power']['display_value']);self.assertEqual(c['temperature']['display_value'],24);self.assertEqual(c['fan']['display_value'],'自动');self.assertEqual(c['temperature']['state_source'],'reported')
 async def test_feedback_attributes_and_boolean_state(self):
  custom=__import__('c5_keyboard_test.custom',fromlist=['*'])
  self.entry.data['custom_1']=custom.validate(dict(kind='custom',category='climate',name='空调',controls=[dict(label='温度',mode='buttons',role='temperature',up='button.up',down='button.down',feedback='climate.ac',feedback_attribute='temperature'),dict(label='开关',mode='buttons',role='power',up='button.on',down='button.off',feedback='switch.power')]))
  self.states['switch.power']=State('switch.power')
  c=await self.get();self.assertEqual(c['c1']['display_value'],24);self.assertEqual(c['c1']['unit'],'°C');self.assertTrue(c['c2']['display_value']);self.assertEqual(c['c2']['state_source'],'reported')
 async def test_remote_partial_failure_records_only_successful_pulses(self):
  called=0
  async def service(*a,**kw):
   nonlocal called
   called+=1
   if called==3:raise HAError('failure')
  self.hass.services.async_call.side_effect=service
  r=await self.post('temperature',3);self.assertEqual(r.status,409);self.assertEqual((await self.get())['temperature']['display_value'],28)
 async def test_denied_action_never_changes_remote_setting(self):
  self.permissions.check_entity=lambda e,p:p!='control'
  r=await self.post('temperature',1);self.assertEqual(r.status,403);self.assertEqual((await self.get())['temperature']['display_value'],26);self.hass.services.async_call.assert_not_called()
 async def test_move_and_rename_keep_remote_memory(self):
  await self.post('temperature',1)
  f=await self.manager();await f.async_step_slot_1();await f.async_step_identity(dict(slot='3',name='新名称'))
  self.entry.options=(await f.async_step_finish())['data']
  data=self.value(await self.view.get(Request(self.user),'panel1'));slot=data['slots'][2];c=next(x for x in slot['controls'] if x['key']=='temperature');self.assertEqual(c['display_value'],27);self.assertEqual(slot['name'],'新名称')
 async def test_disable_remote_memory_shows_unknown(self):
  self.entry.data['remote_1']={'enabled':False};await self.post('temperature',1)
  c=(await self.get())['temperature'];self.assertIsNone(c['display_value']);self.assertEqual(c['state_source'],'unknown')
 async def test_calibration_resets_old_memory(self):
  await self.post('temperature',3);f=await self.manager();await f.async_step_slot_1()
  await f.async_step_remote(dict(enabled=True,initial_power='unknown',temperature_min=16,temperature_max=30,temperature_step=1,initial_temperature=23,mode_choices='cool,heat',initial_mode='cool',fan_choices='auto,low,high',initial_fan='auto',calibrate=True))
  self.entry.options=(await f.async_step_finish())['data'];self.assertEqual((await self.get())['temperature']['display_value'],23)
 async def test_initial_fields_do_not_replace_existing_memory_without_calibration(self):
  await self.post('temperature',1);f=await self.manager();await f.async_step_slot_1()
  await f.async_step_remote(dict(enabled=True,initial_power='unknown',temperature_min=16,temperature_max=30,temperature_step=1,initial_temperature=23,mode_choices='cool,heat,dry,fan_only,auto',initial_mode='cool',fan_choices='auto,low,medium,high',initial_fan='auto',calibrate=False))
  self.entry.options=(await f.async_step_finish())['data'];self.assertEqual((await self.get())['temperature']['display_value'],27)
 async def test_native_units_are_not_relabelled(self):
  self.hass.config=types.SimpleNamespace(units=types.SimpleNamespace(temperature_unit='°F'))
  self.entry.data['custom_1']['state_entity']='climate.ac'
  self.assertEqual((await self.get())['temperature']['unit'],'°F')
 async def test_model_validation_and_bounded_storage(self):
  remote=__import__('c5_keyboard_test.remote_state',fromlist=['*'])
  for values in (dict(temperature_min=31),dict(temperature_step=0),dict(initial_mode='invalid'),dict(fan_choices='')):
   with self.assertRaises(ValueError):remote.validate(values)
  cache=remote.RemoteState(None)
  for i in range(300):cache.remember(f'{i:064x}',i)
  self.assertEqual(len(cache.data),256)
for name in list(HandlerTests.__dict__):
 if name.startswith('test_'):setattr(RemoteAndNavigationTests,name,None)

async def test_save_identity_persists_and_stays(self):
 f=await self.manager();await f.async_step_slot_1();r=await f.async_step_identity()
 self.hass.config_entries.async_update_entry=lambda entry,**kw:setattr(entry,'options',kw['options'])
 r=await f.async_step_identity(r['data_schema'](dict(slot='3',name='我的空调',_save_stay=True)))
 self.assertEqual(r['step_id'],'identity');self.assertTrue(r['saved']);self.assertEqual(self.entry.options['alias_3'],'我的空调');self.assertNotIn('custom_1',self.entry.options)
 r=await f.async_step_identity(r['data_schema'](dict(slot='3',name='新名字',_save_stay=True)))
 self.assertEqual(r['step_id'],'identity');self.assertEqual(self.entry.options['alias_3'],'新名字')
 r=await f.async_step_identity({'_nav':'back'});self.assertEqual(r['step_id'],'device');self.assertEqual(f._selected_slot,3)

async def test_save_mapping_repeat_and_back(self):
 f=await self.manager();await f.async_step_slot_1();r=await f.async_step_configure()
 self.hass.config_entries.async_update_entry=lambda entry,**kw:setattr(entry,'options',kw['options'])
 values=dict(self.entry.data['custom_1']);values.pop('kind')
 values['name']='书房空调';values['_save_stay']=True
 r=await f.async_step_mapping(r['data_schema'](values));self.assertEqual(r['step_id'],'mapping');self.assertEqual(self.entry.options['custom_1']['name'],'书房空调')
 values['name']='卧室空调';r=await f.async_step_mapping(r['data_schema'](values));self.assertEqual(r['step_id'],'mapping');self.assertEqual(self.entry.options['custom_1']['name'],'卧室空调')
 r=await f.async_step_mapping({'_nav':'back'});self.assertEqual(r['step_id'],'device')

async def test_invalid_save_does_not_write(self):
 f=await self.manager();await f.async_step_slot_1();await f.async_step_identity()
 from unittest.mock import Mock
 update=self.hass.config_entries.async_update_entry=Mock()
 r=await f.async_step_identity(dict(slot='99',name='bad',_save_stay=True));self.assertEqual(r['step_id'],'identity');self.assertTrue(r['errors']);update.assert_not_called()

async def test_save_added_standard_device_stays_editable(self):
 f=await self.manager();r=await f.async_step_add()
 self.hass.config_entries.async_update_entry=lambda entry,**kw:setattr(entry,'options',kw['options'])
 r=await f.async_step_add(r['data_schema'](dict(slot='3',name='灯',kind='standard',entity='light.lamp',_save_stay=True)))
 self.assertEqual(r['step_id'],'edit_device');self.assertEqual(self.entry.options['device_3'],'light.lamp')
 r=await f.async_step_edit_device(r['data_schema'](dict(slot='3',name='新灯',kind='standard',entity='light.lamp',_save_stay=True)));self.assertFalse(r.get('errors'));self.assertEqual(self.entry.options['alias_3'],'新灯')

async def test_chinese_labels_leave_service_values_unchanged(self):
 await self.post('mode',-1);await self.post('fan',3)
 c=await self.get();self.assertEqual(c['mode']['display_value'],'制热');self.assertEqual(c['fan']['display_value'],'高速')
 # Simulated remote memory remains internal English values, never Chinese.
 remote=self.hass.data['c5_keyboard']['entries']['panel1']['remote']
 self.assertIn('heat',remote.data.values());self.assertIn('high',remote.data.values())

async def test_save_cleared_mapping_stays_cleared(self):
 f=await self.manager()
 self.entry.data['custom_1'].update(temperature_up='button.up',temperature_down='button.down')
 await f.async_step_slot_1();r=await f.async_step_configure()
 self.hass.config_entries.async_update_entry=lambda entry,**kw:setattr(entry,'options',kw['options'])
 values=dict(self.entry.data['custom_1']);values.pop('kind');values.pop('temperature_up');values.pop('temperature_down');values['_save_stay']=True
 for _ in range(2):
  r=await f.async_step_mapping(r['data_schema'](values))
  self.assertTrue(r.get('saved'));self.assertNotIn('temperature_up',self.entry.options['custom_1']);self.assertNotIn('temperature_down',self.entry.options['custom_1'])
  for marker in r['data_schema'].schema:
   if marker.schema in ('temperature_up','temperature_down'):self.assertFalse((marker.description or {}).get('suggested_value'))
 await f.async_step_mapping({'_nav':'back'});r=await f.async_step_configure()
 for marker in r['data_schema'].schema:
  if marker.schema in ('temperature_up','temperature_down'):self.assertFalse((marker.description or {}).get('suggested_value'))

async def test_explicit_temperature_feedback_precedes_setter(self):
 config=self.entry.data['custom_1'];config.update(temperature_value='number.setter',temperature_state='number.feedback')
 class Numeric(State):
  def __init__(self,entity,value):super().__init__(entity,min=16,max=30,step=1,unit_of_measurement='°C');self.v=value
  def as_dict(self):return dict(entity_id=self.entity,state=self.v,attributes=self.attrs)
 self.states['number.setter']=Numeric('number.setter','24');self.states['number.feedback']=Numeric('number.feedback','27')
 c=(await self.get())['temperature'];self.assertEqual(c['value'],27);self.assertEqual(c['display_value'],27);self.assertEqual(c['state_source'],'reported')
 self.states['number.feedback'].v='28';self.assertEqual((await self.get())['temperature']['display_value'],28)
 self.states['number.feedback'].v='unavailable';self.assertEqual((await self.get())['temperature']['display_value'],24)
 del config['temperature_value'];self.states['number.feedback'].v='25'
 c=(await self.get())['temperature'];self.assertEqual(c['display_value'],25);self.assertEqual(c['minimum'],16);self.assertEqual(c['maximum'],30)

async def test_reported_custom_power_stays_toggle(self):
 custom=__import__('c5_keyboard_test.custom',fromlist=['*'])
 self.entry.data['custom_1']=custom.validate(dict(kind='custom',category='climate',name='空调',controls=[dict(label='开关',mode='buttons',role='power',up='button.on',down='button.off',feedback='switch.power')]))
 self.states['switch.power']=State('switch.power')
 c=(await self.get())['c1'];self.assertTrue(c['display_value']);self.assertEqual(c['kind'],'toggle')

for _name,_method in list(globals().items()):
 if _name.startswith('test_save_') or _name in ('test_invalid_save_does_not_write','test_chinese_labels_leave_service_values_unchanged','test_explicit_temperature_feedback_precedes_setter','test_reported_custom_power_stays_toggle'):setattr(RemoteAndNavigationTests,_name,_method)


async def test_icon_move_save(self):
 f=await self.manager({'name':'Test','device_1':'climate.ac','icon_1':'fan'})
 await f.async_step_slot_1();await f.async_step_edit_device(dict(slot='3',name='测试设备',kind='standard',entity='climate.ac',icon='socket'))
 data=(await f.async_step_finish())['data'];self.assertEqual(data['icon_3'],'socket');self.assertNotIn('icon_1',data)
async def test_icon_invalid_and_default(self):
 self.entry.data['icon_1']='bad-value';data=integration.panel_payload(self.hass,self.entry,self.user);self.assertEqual(data['slots'][0]['icon'],'default');self.assertEqual(data['slots'][1]['icon'],'default')
 self.entry.data['icon_1']='cover';request=Request(self.user);request.query={'compact':'1','slot':'1'};self.assertEqual(integration.response_payload(self.hass,self.entry,self.user,request)['slots'][0]['icon'],'cover')
DeviceManagerTests.test_icon_move_save=test_icon_move_save
HandlerTests.test_icon_invalid_and_default=test_icon_invalid_and_default

if __name__=='__main__':unittest.main(verbosity=2)

