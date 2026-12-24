"""Compose standard HA actions without guessing IR device state or services."""
import math,re
TRIGGER=['button','input_button','script','scene']
FIELDS={
 'power_on':TRIGGER+['switch','input_boolean'], 'power_off':TRIGGER+['switch','input_boolean'],
 'power_state':['switch','input_boolean','binary_sensor','sensor'],
 'state_entity':['climate'], 'mode_state':['sensor','select','input_select','climate'],
 'fan_state':['sensor','select','input_select','climate','number','input_number','fan'],
 'mode_select':['select','input_select'],'mode_up':TRIGGER,'mode_down':TRIGGER,
 'fan_select':['select','input_select'],'fan_up':TRIGGER,'fan_down':TRIGGER,
 'temperature_value':['number','input_number'],'temperature_state':['sensor','number','input_number','select','input_select','climate'],
 'temperature_up':TRIGGER,'temperature_down':TRIGGER,
 'brightness_value':['number','input_number'],'brightness_up':TRIGGER,'brightness_down':TRIGGER,
 'color_temperature_value':['number','input_number'],'color_temperature_up':TRIGGER,'color_temperature_down':TRIGGER}
def validate_mapping(config):
 if not isinstance(config,dict) or config.get('kind') not in ('climate','light'):raise ValueError('kind')
 if not isinstance(config.get('name'),str) or not 1<=len(config['name'].strip())<=48:raise ValueError('name')
 interval=config.get('pulse_interval',.15)
 if isinstance(interval,bool) or not isinstance(interval,(int,float)) or not math.isfinite(interval) or not 0<=interval<=.5:raise ValueError('interval')
 for key,domains in FIELDS.items():
  entity=config.get(key)
  if entity and (not isinstance(entity,str) or not re.fullmatch(r'('+ '|'.join(domains)+r')\.[a-z0-9_]+',entity)):raise ValueError('entity')
 if not any(config.get(k) for k in FIELDS if k not in ('power_state','temperature_state','state_entity','mode_state','fan_state')):raise ValueError('empty')
 return {k:v for k,v in config.items() if k in ('name','kind','pulse_interval') or (k in FIELDS and v)}
def entities(config):return {config[k] for k in FIELDS if config.get(k)}
def state(hass,config,key):
 obj=hass.states.get(config.get(key,''))
 if not obj:return None
 result=obj.as_dict()
 if result.get('entity_id','').startswith('climate.'):
  units=getattr(getattr(hass,'config',None),'units',None)
  if units is not None:result=dict(result,attributes=dict(result.get('attributes',{}),temperature_unit=units.temperature_unit))
 return result
def usable(s):return s is not None and s.get('state')!='unavailable'
def number(s):
 try:
  v=float(s['state']);return v if math.isfinite(v) else None
 except (ValueError,TypeError,KeyError):return None
def target_temperature(source):
 # Some IR integrations expose their setpoint as "28 °C" or an attribute.
 # Never substitute the measured room temperature or a mode/ordinal.
 if not usable(source):return None
 attrs=source.get('attributes',{})
 domain=source.get('entity_id','').partition('.')[0]
 targets=[attrs.get('target_temperature'),attrs.get('target_temp'),attrs.get('set_temperature')]
 if domain in ('number','input_number'):
  # The writable entity's state is its setpoint. Never revive a cached attribute.
  values=[source.get('state')]
 elif domain=='climate':values=[attrs.get('temperature'),*targets]
 else:values=[*targets,source.get('state')]
 for raw in values:
  if isinstance(raw,str):
   match=re.fullmatch(r'\s*([+-]?\d+(?:[.,]\d+)?)\s*(?:°\s*[CF]?|℃|℉|度|摄氏度|[CF])?\s*',raw,re.I)
   if not match:continue
   raw=float(match.group(1).replace(',','.'))
  if type(raw) in (int,float) and math.isfinite(raw) and -100<=raw<=200:return raw
 return None

def read_choice(source,key):
 if not usable(source):return None
 domain=source.get('entity_id','').partition('.')[0]
 attrs=source.get('attributes',{})
 value=source.get('state')
 if domain=='climate':
  if key=='fan':value=attrs.get('fan_mode')
  elif value=='off':return None
 elif domain=='fan':
  speed=attrs.get('percentage')
  value=f'{speed}%' if speed is not None else attrs.get('preset_mode')
 return value if value not in ('unknown','unavailable','',None) else None

def numeric_attribute(value):
 if isinstance(value,str):
  try:value=float(value)
  except ValueError:return None
 return value if type(value) in (int,float) and math.isfinite(value) else None

def controls(hass,config):
 result=[]
 def add(key,label,value,supported,**extra):result.append(dict(key=key,label=label,value=value,supported=bool(supported),**extra))
 overall=state(hass,config,'state_entity');oa=overall.get('attributes',{}) if usable(overall) else {}
 power=state(hass,config,'power_state') or overall;p=power.get('state') if power else None
 if power is overall and usable(overall) and p not in ('unknown','unavailable','off'):p='on'
 add('power','开关',p=='on' if p in ('on','off') else None,usable(state(hass,config,'power_on')) or usable(state(hass,config,'power_off')))
 if config['kind']=='climate':
  for key,label in [('mode','模式'),('fan','风速')]:
   s=state(hass,config,key+'_select');choices=s.get('attributes',{}).get('options',[]) if s else []
   feedback=state(hass,config,key+'_state')
   if key=='fan' and not str(config.get('fan_state','')).startswith('climate.') and config.get('fan_state') in (config.get('mode_select'),config.get('mode_state')):
    feedback=None
   reported=next((v for src in (feedback,s,overall) if (v:=read_choice(src,key)) is not None),None)
   add(key,label,reported,
       (usable(s) and bool(choices)) or any(usable(state(hass,config,key+'_'+d)) for d in ('up','down')),choices=choices)
  keys=[('temperature','温度','°C')]
 else:keys=[('brightness','亮度','%'),('color_temperature','色温','K')]
 for key,label,unit in keys:
  s=state(hass,config,key+'_value');feedback=state(hass,config,'temperature_state') if key=='temperature' else None
  a=s.get('attributes',{}) if s else feedback.get('attributes',{}) if feedback else {}
  v=number(s)
  if key=='temperature':
   v=next((value for source in (feedback,s,overall) if (value:=target_temperature(source)) is not None),None)
  add(key,label,v,usable(s) or any(usable(state(hass,config,key+'_'+d)) for d in ('up','down')),
      minimum=a.get('min',oa.get('min_temp')),maximum=a.get('max',oa.get('max_temp')),step=a.get('step',oa.get('target_temp_step',1)),unit=a.get('unit_of_measurement') or (feedback.get('attributes',{}).get('unit_of_measurement') if feedback else None) or (oa.get('temperature_unit') if key=='temperature' else None) or ('原值' if s and key!='temperature' else unit))
  if key=='temperature':
   for attr in ('minimum','maximum','step'):
    result[-1][attr]=numeric_attribute(result[-1][attr])
 for c in result:
  key=c['key'];numeric=config.get(key+'_value');choice=config.get(key+'_select')
  c['kind']='toggle' if key=='power' else 'number' if numeric else 'choice' if choice else 'relative'
  c['can_up']=bool(numeric or choice or config.get('power_on' if key=='power' else key+'_up'))
  c['can_down']=bool(numeric or choice or config.get('power_off' if key=='power' else key+'_down'))
  c['up_label']='开启' if key=='power' else '升温' if key=='temperature' else '增加'
  c['down_label']='关闭' if key=='power' else '降温' if key=='temperature' else '减少'
 return result
def slot_payload(hass,config,slot,user,policy_read):
 if not all(user.permissions.check_entity(e,policy_read) for e in entities(config)):
  return dict(slot=slot,configured=True,available=False,reason='not_authorized')
 options=controls(hass,config)
 return dict(slot=slot,configured=True,available=any(c['supported'] for c in options),kind=config['kind'],
             name=config['name'],state='unknown',controls=options,composite=True,state_feedback='reported_only')
def trigger(entity,on=True):
 domain=entity.split('.')[0]
 if domain in ('button','input_button'):service='press'
 elif domain in ('script','scene'):service='turn_on'
 elif domain in ('switch','input_boolean'):service='turn_on' if on else 'turn_off'
 else:raise ValueError('unsupported action')
 return domain,service,{'entity_id':entity}
def plan(hass,config,option,body,pending=None):
 """Return a complete validated plan before performing the first action."""
 if ('value' in body)==('delta' in body):raise ValueError('value/delta')
 delta=body.get('delta')
 if 'delta' in body and (type(delta) is not int or not -20<=delta<=20 or not delta):raise ValueError('delta')
 options=controls(hass,config);control=next((c for c in options if c['key']==option),None)
 if not control or not control['supported']:raise ValueError('unsupported')
 if pending is not None:control['value']=pending
 if option=='power':
  value=body.get('value') if 'value' in body else delta>0
  if type(value) is not bool:raise ValueError('power')
  entity=config.get('power_on' if value else 'power_off')
  if not entity:raise ValueError('direction unsupported')
  requests=[trigger(entity,value)]
 elif config.get(option+'_select'):
  entity=config[option+'_select'];choices=control['choices'];value=body.get('value')
  if delta is not None:
   current=control['value']
   if current not in choices:current=read_choice(state(hass,config,option+'_select'),option)
   value=choices[((choices.index(current) if current in choices else (-1 if delta>0 else 0))+delta)%len(choices)]
  if value not in choices:raise ValueError('option')
  requests=[(entity.split('.')[0],'select_option',{'entity_id':entity,'option':value})]
 elif config.get(option+'_value'):
  entity=config[option+'_value'];low,high,step=control['minimum'],control['maximum'],control['step']
  if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (low,high,step)) or low>high or step<=0:raise ValueError('range')
  value=body.get('value')
  if delta is not None:
   if control['value'] is None:raise ValueError('unknown current value')
   value=max(low,min(high,control['value']+delta*step))
  if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:raise ValueError('value')
  if abs((value-low)/step-round((value-low)/step))>1e-5:raise ValueError('step')
  requests=[(entity.split('.')[0],'set_value',{'entity_id':entity,'value':value})]
 else:
  if delta is None:raise ValueError('relative action only')
  entity=config.get(option+('_up' if delta>0 else '_down'))
  if not entity:raise ValueError('direction unsupported')
  value=None;requests=[trigger(entity)]*abs(delta)
 for domain,service,data in requests:
  target=hass.states.get(data['entity_id'])
  if target is None or target.as_dict().get('state')=='unavailable':raise ValueError('entity unavailable')
 return requests,value
