"""Named, ordered controls assembled from HA entities and directional actions."""
import math,re
from . import devices
from .composite import trigger, safe_attribute, safe_value, read_choice, target_temperature, power_value, numeric_attribute
from .remote_commands import command_name, send_command

TRIGGERS=['button','input_button','script','scene','switch','input_boolean']
CATEGORIES=['climate','light','switch','fan','cover','media_player','vacuum','humidifier','water_heater','lock','custom']

def entity_id(value,domains):
    return isinstance(value,str) and re.fullmatch(r'('+'|'.join(domains)+r')\.[a-z0-9_]+',value)

def validate(config):
    if not isinstance(config,dict) or config.get('kind')!='custom':raise ValueError('custom')
    name=config.get('name','');category=config.get('category','custom');items=config.get('controls')
    interval=config.get('pulse_interval',.15)
    if not isinstance(name,str) or not 1<=len(name.strip())<=48 or category not in CATEGORIES:raise ValueError('name/category')
    if type(interval) not in (int,float) or not math.isfinite(interval) or not 0<=interval<=.5:raise ValueError('interval')
    if not isinstance(items,list) or not 1<=len(items)<=8:raise ValueError('controls')
    result=[]
    for index,item in enumerate(items):
        if not isinstance(item,dict):raise ValueError('control')
        label=item.get('label','');mode=item.get('mode');unit=item.get('unit','')
        if not isinstance(label,str) or not 1<=len(label.strip())<=10 or not isinstance(unit,str) or len(unit)>8:raise ValueError('label/unit')
        c=dict(key='c'+str(index+1),label=label.strip(),mode=mode,unit=unit)
        role=item.get('role','auto')
        if role not in ('auto','power','mode','fan','temperature'):raise ValueError('role')
        if role!='auto':c['role']=role
        attribute=item.get('feedback_attribute','')
        if attribute and mode!='entity':
            if not safe_attribute(attribute):raise ValueError('attribute')
            c['feedback_attribute']=attribute
        if mode=='entity':
            if not entity_id(item.get('entity'),devices.DOMAINS) or not re.fullmatch(r'[a-z_]{1,23}',item.get('feature','')):raise ValueError('entity/feature')
            c.update(entity=item['entity'],feature=item['feature'])
        elif mode in ('buttons','readonly','remote'):
            if mode=='remote':
                if not entity_id(item.get('remote'),['remote']):raise ValueError('remote')
                c['remote']=item['remote']
                for key in ('up_command','down_command','remote_device'):
                    if item.get(key):c[key]=command_name(item[key])
                if not (c.get('up_command') or c.get('down_command')):raise ValueError('remote commands')
            for field in (('up','down','feedback') if mode=='buttons' else ('feedback',)):
                value=item.get(field)
                if not value:continue
                if not entity_id(value,devices.DOMAINS+['remote'] if field=='feedback' else TRIGGERS):raise ValueError('action/feedback')
                c[field]=value
            if mode=='buttons' and not (c.get('up') or c.get('down')):raise ValueError('empty actions')
            if attribute and not c.get('feedback'):raise ValueError('missing feedback')
            if mode=='readonly' and not c.get('feedback'):raise ValueError('empty feedback')
            for field,default in (('up_label','增加'),('down_label','减少')):
                value=item.get(field,default)
                if not isinstance(value,str) or len(value)>8:raise ValueError('direction label')
                c[field]=value
        else:raise ValueError('mode')
        result.append(c)
    return dict(kind='custom',category=category,name=name.strip(),pulse_interval=interval,controls=result)

def entities(config):return {c[k] for c in config.get('controls',[]) for k in ('entity','up','down','feedback','remote') if c.get(k)}
def snapshot(hass,entity):
    s=hass.states.get(entity or '')
    if not s:return None
    result=s.as_dict()
    if entity.split('.')[0] in ('climate','water_heater'):
        units=getattr(getattr(hass,'config',None),'units',None)
        if units is not None:result=dict(result,attributes=dict(result.get('attributes',{}),temperature_unit=units.temperature_unit))
    return result
def usable(s):return s is not None and s['state']!='unavailable'

def read_feedback(config, item, state):
    """Resolve the selected feature before looking at a multi-function entity's state."""
    domain=item['feedback'].partition('.')[0]
    attrs=state.get('attributes',{})
    attr=item.get('feedback_attribute')
    label=item['label']
    role=item.get('role')
    if not role or role=='auto':
        role={'开关':'power','电源':'power','风速':'fan','模式':'mode','设定温度':'temperature',
              '温度':'temperature','目标温度':'temperature'}.get(label)
    if attr:
        value=attrs.get(attr) if safe_attribute(attr) else None
        if role=='temperature' and config.get('category')=='climate':
            value=target_temperature(state,attr) if safe_attribute(attr,'temperature') else None
        return value,attr
    if domain in ('button','input_button','scene','script'):
        return None,None
    if domain in ('climate','remote') or config.get('category')=='climate':
        if role=='temperature':return target_temperature(state),'temperature'
        if role in ('mode','fan'):return read_choice(state,role),None
        if role=='power' and domain=='climate' and state['state'] not in ('unknown','unavailable'):
            return state['state']!='off',None
    if domain=='remote':return None,None
    features={
        'media_player':{'音量':'volume_level','静音':'is_volume_muted','音源':'source','信号源':'source'},
        'fan':{'风速':'percentage','摇头':'oscillating','预设':'preset_mode'},
        'cover':{'开合度':'current_position','叶片角度':'current_tilt_position'},
        'humidifier':{'湿度':'humidity','设定湿度':'humidity','当前湿度':'current_humidity'},
        'water_heater':{'水温':'temperature','设定温度':'temperature','当前水温':'current_temperature'},
        'light':{'亮度':'brightness','色温':'color_temp_kelvin'},
    }
    prop=features.get(domain,{}).get(label)
    if prop:
        value=attrs.get(prop)
        if prop in ('volume_level','brightness'):
            number=numeric_attribute(value)
            limit=1 if prop=='volume_level' else 255
            return (round(number*100/limit) if number is not None and 0<=number<=limit else None),'percentage'
        return value,prop
    if role=='power' and domain in ('switch','binary_sensor','input_boolean','light','fan','humidifier'):
        return power_value(state['state']),None
    return state['state'],None


def controls(hass,config):
    result=[]
    for c in config['controls']:
        public=dict(key=c['key'],label=c['label'],value=None,supported=False,kind='relative',unit=c.get('unit',''))
        if c['mode']=='entity':
            state=snapshot(hass,c['entity'])
            if state:
                source=next((x for x in devices.public(state) if x['key']==c['feature']),{})
                public.update(source);public.update(key=c['key'],label=c['label'])
                if c.get('unit'):public['unit']=c['unit']
                if not usable(state):public['supported']=False
        else:
            state=snapshot(hass,c.get('feedback'))
            if usable(state):
                attrs=state.get('attributes',{})
                value,attr=read_feedback(config,c,state)
                if not safe_value(value):value=None
                if isinstance(value,str):
                    try:
                        number=float(value)
                        value=number if math.isfinite(number) else None
                    except ValueError:pass
                public['value']=value
                if not public['unit']:
                    if not attr:public['unit']=attrs.get('unit_of_measurement','')
                    elif attr in ('temperature','current_temperature','target_temperature','target_temp'):public['unit']=attrs.get('temperature_unit','°C')
                    elif attr in ('current_position','current_tilt_position','humidity','current_humidity','percentage','battery_level'):public['unit']='%'
                    elif attr=='color_temp_kelvin':public['unit']='K'
            public.update(up_label=c.get('up_label','增加'),down_label=c.get('down_label','减少'),can_up=usable(snapshot(hass,c.get('up'))),can_down=usable(snapshot(hass,c.get('down'))))
            if c['mode']=='remote':
                ready=usable(snapshot(hass,c.get('remote')))
                public.update(can_up=ready and bool(c.get('up_command')),can_down=ready and bool(c.get('down_command')))
            public['supported']=c['mode'] in ('buttons','remote') and (public['can_up'] or public['can_down'])
            if c['mode']=='readonly':public['kind']='readonly'
        result.append(public)
    return result

def slot_payload(hass,config,slot,user,policy):
    if not all(user.permissions.check_entity(e,policy) for e in entities(config)):
        return dict(slot=slot,configured=True,available=False,reason='not_authorized')
    options=controls(hass,config)
    return dict(slot=slot,configured=True,available=any(x['supported'] or x['kind']=='readonly' and x['value'] is not None for x in options),name=config['name'],kind=config['category'],controls=options,composite=True,state_feedback='reported_only')

def plan(hass,config,key,body,pending=None):
    c=next((c for c in config['controls'] if c['key']==key),None)
    if not c:raise ValueError('unknown control')
    if c['mode']=='entity':
        s=snapshot(hass,c['entity'])
        if not s:raise ValueError('entity missing')
        return devices.plan(s,c['feature'],body,pending)
    if c['mode'] not in ('buttons','remote') or 'value' in body:raise ValueError('relative only')
    delta=body.get('delta')
    if type(delta) is not int or not delta or abs(delta)>20:raise ValueError('delta')
    if c['mode']=='remote':
        if not usable(snapshot(hass,c['remote'])):raise ValueError('remote unavailable')
        command=c.get('up_command' if delta>0 else 'down_command')
        return [send_command(c['remote'],command,c.get('remote_device'))]*abs(delta),None
    entity=c.get('up' if delta>0 else 'down')
    if not entity or not usable(snapshot(hass,entity)):raise ValueError('direction unavailable')
    return [trigger(entity,delta>0)]*abs(delta),None
