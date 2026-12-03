"""Named, ordered controls assembled from HA entities and directional actions."""
import math,re
from . import devices
from .composite import trigger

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
        if attribute:
            if not isinstance(attribute,str) or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]{0,63}',attribute):raise ValueError('attribute')
            c['feedback_attribute']=attribute
        if mode=='entity':
            if not entity_id(item.get('entity'),devices.DOMAINS) or not re.fullmatch(r'[a-z_]{1,23}',item.get('feature','')):raise ValueError('entity/feature')
            c.update(entity=item['entity'],feature=item['feature'])
        elif mode in ('buttons','readonly'):
            for field in ('up','down','feedback'):
                value=item.get(field)
                if not value:continue
                if not entity_id(value,devices.DOMAINS if field=='feedback' else TRIGGERS):raise ValueError('action/feedback')
                c[field]=value
            if mode=='buttons' and not (c.get('up') or c.get('down')):raise ValueError('empty actions')
            if mode=='readonly' and not c.get('feedback'):raise ValueError('empty feedback')
            for field,default in (('up_label','增加'),('down_label','减少')):
                value=item.get(field,default)
                if not isinstance(value,str) or len(value)>8:raise ValueError('direction label')
                c[field]=value
        else:raise ValueError('mode')
        result.append(c)
    return dict(kind='custom',category=category,name=name.strip(),pulse_interval=interval,controls=result)

def entities(config):return {c[k] for c in config.get('controls',[]) for k in ('entity','up','down','feedback') if c.get(k)}
def snapshot(hass,entity):
    s=hass.states.get(entity or '')
    if not s:return None
    result=s.as_dict()
    if entity.split('.')[0] in ('climate','water_heater'):
        units=getattr(getattr(hass,'config',None),'units',None)
        if units is not None:result=dict(result,attributes=dict(result.get('attributes',{}),temperature_unit=units.temperature_unit))
    return result
def usable(s):return s is not None and s['state']!='unavailable'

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
            if usable(state) and state['state']!='unknown':
                value=state.get('attributes',{}).get(c['feedback_attribute']) if c.get('feedback_attribute') else state['state']
                try:
                    number=float(value)
                    if math.isfinite(number):value=number
                except (ValueError,TypeError):pass
                if type(value) not in (bool,int,float,str) or type(value) is float and not math.isfinite(value):value=None
                public['value']=value
                if not public['unit']:public['unit']=state.get('attributes',{}).get('unit_of_measurement','')
                if c.get('feedback_attribute')=='temperature' and not public['unit']:public['unit']=state.get('attributes',{}).get('temperature_unit','°C')
            public.update(up_label=c['up_label'],down_label=c['down_label'],can_up=usable(snapshot(hass,c.get('up'))),can_down=usable(snapshot(hass,c.get('down'))))
            public['supported']=c['mode']=='buttons' and (public['can_up'] or public['can_down'])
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
    if c['mode']!='buttons' or 'value' in body:raise ValueError('relative only')
    delta=body.get('delta')
    if type(delta) is not int or not delta or abs(delta)>20:raise ValueError('delta')
    entity=c.get('up' if delta>0 else 'down')
    if not entity or not usable(snapshot(hass,entity)):raise ValueError('direction unavailable')
    return [trigger(entity,delta>0)]*abs(delta),None
