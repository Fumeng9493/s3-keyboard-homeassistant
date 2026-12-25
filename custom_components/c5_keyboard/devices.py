"""Capability-driven standard HA controls; protocols remain owned by HA."""
import math
from .control import controls_for,control_request,step_value,flags as feature_flags,options
DOMAINS=['climate','light','switch','input_boolean','fan','cover','media_player','vacuum','humidifier','water_heater','lock','scene','script','button','input_button','select','input_select','number','input_number','automation','sensor','binary_sensor']
LABELS={'climate':'空调','light':'灯光','switch':'插座/开关','fan':'风扇','cover':'窗帘','media_player':'影音','vacuum':'扫地机','humidifier':'加湿器','water_heater':'热水器','lock':'门锁','scene':'场景','script':'脚本'}
def finite(v):return type(v) in (int,float) and abs(v)<=1e12 and math.isfinite(v)
def descriptors(s):
 d=s['entity_id'].split('.')[0];a=s.get('attributes',{});status=s['state'];items=[]
 def add(key,label,value,kind='action',**kw):items.append(dict(key=key,label=label,value=value,kind=kind,supported=kw.pop('supported',True),**kw))
 def power():add('power','开关',status!='off' if status not in ('unknown','unavailable') else None,'toggle',_up='turn_on',_down='turn_off')
 def numeric(key,label,value,low,high,step,unit,service,param):
  valid=all(finite(n) for n in (value,low,high,step)) and low<=value<=high and step>0
  add(key,label,value if finite(value) else None,'number',minimum=low if finite(low) else None,maximum=high if finite(high) else None,step=step if finite(step) else None,unit=unit,supported=valid,_service=service,_param=param)
 def choice(key,label,value,choices,service,param):
  choices=options({'items':choices},'items')
  add(key,label,value,'choice',choices=choices,supported=bool(choices),_service=service,_param=param)
 if d in ('climate','light'):
  for c in controls_for(s):
   c=dict(c);c['kind']='toggle' if c['key']=='power' else 'choice' if 'choices' in c else 'number';items.append(c)
  if d=='climate' and finite(a.get('current_temperature')):
   add('room_temperature','室温',a['current_temperature'],'readonly',supported=False,unit=a.get('temperature_unit','°C'))
 elif d in ('switch','input_boolean'):power()
 elif d=='fan':
  power();numeric('percentage','风速',a.get('percentage'),0,100,a.get('percentage_step',5),'%','set_percentage','percentage')
  add('oscillating','摇头',a.get('oscillating'),'toggle',supported=type(a.get('oscillating')) is bool,_up='oscillate',_down='oscillate',_boolean='oscillating')
  choice('preset','预设',a.get('preset_mode'),a.get('preset_modes',[]),'set_preset_mode','preset_mode')
  if feature_flags(a)&4:
   choice('direction','方向',a.get('direction'),['forward','reverse'],'set_direction','direction')
 elif d=='cover':
  numeric('position','开合度',a.get('current_position'),0,100,5,'%','set_cover_position','position')
  add('movement','开合',status,'relative',_up='open_cover',_down='close_cover',up_label='打开',down_label='关闭')
  add('stop','停止',None,_up='stop_cover',up_label='停止')
  if feature_flags(a)&128 and finite(a.get('current_tilt_position')):
   numeric('tilt','叶片角度',a['current_tilt_position'],0,100,5,'%','set_cover_tilt_position','tilt_position')
 elif d=='media_player':
  power();v=a.get('volume_level');numeric('volume','音量',round(v*100) if finite(v) else None,0,100,5,'%','volume_set','volume_level')
  add('mute','静音',a.get('is_volume_muted'),'toggle',supported=type(a.get('is_volume_muted')) is bool,_up='volume_mute',_down='volume_mute',_boolean='is_volume_muted')
  add('playback','播放 / 暂停',status=='playing' if status in ('playing','paused','idle','on','off','buffering') else None,'toggle',playback_state=status,display_value={'playing':'播放中','paused':'已暂停','idle':'空闲','buffering':'缓冲中','off':'已关闭','on':'已就绪'}.get(status,'未反馈'),_up='media_play',_down='media_pause',up_label='播放',down_label='暂停')
  add('track','切歌',None,'relative',_up='media_previous_track',_down='media_next_track',up_label='上一曲',down_label='下一曲')
  choice('source','音源',a.get('source'),a.get('source_list',[]),'select_source','source')
 elif d=='vacuum':
  add('clean','清扫/回充',status,'relative',_up='start',_down='return_to_base',up_label='清扫',down_label='回充')
  add('pause','暂停',None,_up='pause');add('stop','停止',None,_up='stop')
  choice('fan','吸力',a.get('fan_speed'),a.get('fan_speed_list',[]),'set_fan_speed','fan_speed')
 elif d=='humidifier':
  power();numeric('humidity','湿度',a.get('humidity'),a.get('min_humidity',0),a.get('max_humidity',100),5,'%','set_humidity','humidity')
  choice('mode','模式',a.get('mode'),a.get('available_modes',[]),'set_mode','mode')
  if finite(a.get('current_humidity')):add('measured_humidity','当前湿度',a['current_humidity'],'readonly',supported=False,unit='%')
 elif d=='water_heater':
  numeric('temperature','水温',a.get('temperature'),a.get('min_temp',0),a.get('max_temp',100),1,a.get('temperature_unit','°C'),'set_temperature','temperature')
  choice('mode','模式',a.get('operation_mode',status),a.get('operation_list',[]),'set_operation_mode','operation_mode')
  if finite(a.get('current_temperature')):add('water_temperature','当前水温',a['current_temperature'],'readonly',supported=False,unit=a.get('temperature_unit','°C'))
  if feature_flags(a)&8:power()
 elif d=='lock':add('lock','门锁',status,'relative',_up='lock',_down='unlock',up_label='上锁',down_label='解锁')
 elif d in ('scene','script','button','input_button'):add('execute','执行',None,_up='press' if d in ('button','input_button') else 'turn_on',up_label='执行')
 elif d in ('select','input_select'):choice('option','选项',status,a.get('options',[]),'select_option','option')
 elif d in ('number','input_number'):
  try:v=float(status)
  except (TypeError,ValueError):v=None
  numeric('value','数值',v,a.get('min'),a.get('max'),a.get('step',1),a.get('unit_of_measurement',''),'set_value','value')
 elif d=='automation':power();add('execute','运行',None,_up='trigger')
 else:add('state','状态',status,'readonly',supported=False,unit=a.get('unit_of_measurement',''))
 # Match advertised HA capabilities, including asymmetric directions.
 flags=feature_flags(a)
 if d=='media_player' and flags&1024 and not (flags&4 and finite(v)):
  volume=next(c for c in items if c['key']=='volume')
  volume.update(kind='relative',supported=True,_up='volume_up',_down='volume_down',up_label='增大',down_label='减小')
 masks={'fan':{'percentage':1,'oscillating':2,'preset':8},'cover':{'position':4,'stop':8},'media_player':{'volume':4,'mute':8,'source':2048},'vacuum':{'pause':4,'stop':8,'fan':32}}
 directions={'fan':{'power':(32,16)},'cover':{'movement':(1,2)},'media_player':{'power':(128,256),'playback':(16384,1),'track':(16,32)},'vacuum':{'clean':(8192,16)}}
 for c in items:
  bit=masks.get(d,{}).get(c['key'])
  if 'supported_features' in a:
   bit={'water_heater':{'temperature':1,'mode':2},'humidifier':{'mode':1}}.get(d,{}).get(c['key'],bit)
  if bit is not None and not (c['key']=='volume' and c['kind']=='relative'):c['supported']=c['supported'] and bool(flags&bit)
  if c['kind']=='number' and not all(finite(c.get(k)) for k in ('minimum','maximum','step')):c['supported']=False
  if c['value'] in ('unknown','unavailable') or status=='unavailable':c['value']=None
  if status=='unavailable' or status=='unknown' and d not in ('button','input_button','scene','script'):c['supported']=False
  bits=directions.get(d,{}).get(c['key'])
  if bits:
   for field,bit in zip(('_up','_down'),bits):
    if not flags&bit:c.pop(field,None)
   c['supported']=c['supported'] and bool(c.get('_up') or c.get('_down'))
  if c['kind'] in ('action','relative','toggle') and d not in ('climate','light'):
   c.update(can_up=bool(c.get('_up')),can_down=bool(c.get('_down')))
 return items[:8]
def public(s):return [{k:v for k,v in x.items() if not k.startswith('_')} for x in descriptors(s)]
def plan(s,key,body,pending=None):
 if ('delta' in body)==('value' in body):raise ValueError('delta/value')
 delta=body.get('delta')
 if 'delta' in body and (type(delta) is not int or not delta or abs(delta)>20):raise ValueError('delta')
 d=s['entity_id'].split('.')[0];entity=s['entity_id']
 if s.get('state')=='unavailable' or s.get('state')=='unknown' and d not in ('button','input_button','scene','script'):raise ValueError('unavailable')
 if d in ('climate','light'):
  if pending is not None:
   from .control import state_with_value
   calculation=state_with_value(s,key,pending)
  else:calculation=s
  value=body['value'] if 'value' in body else step_value(calculation,key,delta)
  return [control_request(s,key,value)],value
 c=next((c for c in descriptors(s) if c['key']==key),None)
 if not c or not c['supported'] or c['kind']=='readonly':raise ValueError('unsupported')
 kind=c['kind'];value=body.get('value');data={'entity_id':entity}
 current=pending if pending is not None else c['value']
 if kind=='number':
  lo,hi,step=c['minimum'],c['maximum'],c['step']
  if not all(finite(x) for x in (lo,hi,step)) or lo>hi or step<=0:raise ValueError('range')
  if delta is not None:
   if not finite(current):raise ValueError('unknown value')
   value=round(max(lo,min(hi,current+delta*step)),5)
  if not finite(value) or not lo<=value<=hi:raise ValueError('value')
  if d in ('number','input_number') and abs((value-lo)/step-round((value-lo)/step))>1e-5:raise ValueError('step')
  if d=='media_player' and key=='volume':value=round(value,3);data[c['_param']]=value/100
  elif d=='fan' and key=='percentage':value=round(value);data[c['_param']]=value
  else:data[c['_param']]=value
  service=c['_service']
 elif kind=='choice':
  choices=c['choices']
  # Clockwise selects the preceding entry for cyclic features only.
  if delta is not None and key in ('mode','source','preset','fan'):delta=-delta
  if delta is not None:value=choices[((choices.index(current) if current in choices else (-1 if delta>0 else 0))+delta)%len(choices)]
  if value not in choices:raise ValueError('choice')
  data[c['_param']]=value;service=c['_service']
 else:
  if kind=='toggle':
   value=delta>0 if delta is not None else value
   if type(value) is not bool:raise ValueError('boolean')
   positive=value
  else:
   if delta is None:raise ValueError('relative action')
   positive=delta>0;value=None
  service=c.get('_up' if positive else '_down')
  if not service:raise ValueError('direction')
  if c.get('_boolean'):data[c['_boolean']]=positive
 return [(d,service,dict(data)) for _ in range(abs(delta) if d=='media_player' and key in ('track','volume') and delta is not None else 1)],value
