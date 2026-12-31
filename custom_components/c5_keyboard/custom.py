"""Named, ordered controls assembled from HA entities and directional actions."""
import re
from . import devices, templates
from .composite import trigger, safe_attribute, safe_value, read_choice, target_temperature, power_value, power_kind, numeric_attribute
from .remote_commands import command_name, send_command

TRIGGERS=['button','input_button','script','scene','switch','input_boolean']
CATEGORIES=['climate','light','switch','fan','cover','media_player','vacuum','humidifier','water_heater','lock','custom']

def entity_id(value,domains):
    return isinstance(value,str) and re.fullmatch(r'('+'|'.join(domains)+r')\.[a-z0-9_]+',value)

# Numeric controls use the same public scale as devices.public (volume in %).
STEP_FEATURES = {
    'media_player': {'volume'}, 'light': {'brightness', 'color_temperature'},
    'cover': {'position', 'tilt'}, 'fan': {'percentage'}, 'humidifier': {'humidity'},
    'climate': {'temperature', 'humidity'}, 'water_heater': {'temperature'},
    'number': {'value'}, 'input_number': {'value'},
}


def validate(config, *, key_prefix='c'):
    if key_prefix not in ('c','x'):raise ValueError('control prefix')
    if not isinstance(config,dict) or config.get('kind')!='custom':raise ValueError('custom')
    name=config.get('name','');category=config.get('category','custom');items=config.get('controls')
    interval=config.get('pulse_interval',.15)
    if not isinstance(name,str) or not 1<=len(name.strip())<=48 or category not in CATEGORIES:raise ValueError('name/category')
    if not devices.finite(interval) or not 0<=interval<=.5:raise ValueError('interval')
    if not isinstance(items,list) or not 1<=len(items)<=8:raise ValueError('controls')
    result=[]
    for index,item in enumerate(items):
        if not isinstance(item,dict):raise ValueError('control')
        label=item.get('label','');mode=item.get('mode');unit=item.get('unit','')
        if not isinstance(label,str) or not 1<=len(label.strip())<=10 or not isinstance(unit,str) or len(unit)>8:raise ValueError('label/unit')
        c=dict(key=key_prefix+str(index+1),label=label.strip(),mode=mode,unit=unit)
        template=item.get('template')
        if isinstance(template,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,30}',template):
            c['template']=template
        single=item.get('single',False)
        if type(single) is not bool or single and mode not in ('buttons','remote'):raise ValueError('single')
        if single:c['single']=True
        role=item.get('role','auto')
        if role not in ('auto','power','mode','fan','temperature'):raise ValueError('role')
        if role!='auto':c['role']=role
        feedback=item.get('feedback')
        if feedback:
            if not entity_id(feedback,devices.DOMAINS+['remote']):raise ValueError('feedback')
            c['feedback']=feedback
        attribute=item.get('feedback_attribute','')
        if attribute:
            if not feedback:raise ValueError('missing feedback')
            if not safe_attribute(attribute):raise ValueError('attribute')
            c['feedback_attribute']=attribute
        if mode=='entity':
            feature=item.get('feature')
            if not entity_id(item.get('entity'),devices.DOMAINS) or not isinstance(feature,str) or not re.fullmatch(r'[a-z_]{1,23}',feature):
                raise ValueError('entity/feature')
            c.update(entity=item['entity'],feature=feature)
            step=item.get('step')
            if step is not None:
                domain=c['entity'].partition('.')[0]
                if feature not in STEP_FEATURES.get(domain, ()) or not devices.finite(step) or step<=0:
                    raise ValueError('step')
                if feature not in ('temperature','value') and int(step)!=step:
                    raise ValueError('integer step')
                c['step']=step if feature in ('temperature','value') else int(step)
        elif mode in ('buttons','readonly','remote'):
            if mode=='remote':
                if not entity_id(item.get('remote'),['remote']):raise ValueError('remote')
                c['remote']=item['remote']
                for key in ('up_command','remote_device') if single else ('up_command','down_command','remote_device'):
                    if item.get(key):c[key]=command_name(item[key])
                if not (c.get('up_command') or c.get('down_command')):raise ValueError('remote commands')
            if mode=='buttons':
                for field in ('up',) if single else ('up','down'):
                    value=item.get(field)
                    if not value:continue
                    if entity_id(value,['remote']):
                        c[field+'_command']=command_name(item.get(field+'_command'))
                        target=field+'_remote_device'
                        if item.get(target):c[target]=command_name(item[target])
                    elif not entity_id(value,TRIGGERS):raise ValueError('action')
                    c[field]=value
                if not (c.get('up') or c.get('down')):raise ValueError('empty actions')
                # Keep the original shared-remote representation when possible.
                # The IR memory key includes the stored action fields.
                sides=[side for side in ('up','down') if c.get(side)]
                targets={(c[side],c.get(side+'_remote_device')) for side in sides}
                if len(targets)==1 and c[sides[0]].startswith('remote.'):
                    remote,target=targets.pop()
                    c.update(mode='remote',remote=remote)
                    if target:c['remote_device']=target
                    for side in sides:
                        del c[side]
                        c.pop(side+'_remote_device',None)
            if mode=='readonly' and not c.get('feedback'):raise ValueError('empty feedback')
            if item.get('manual_order') is True:c['manual_order']=True
            for field,default in (('up_label','执行' if single else '增加'),('down_label','' if single else '减少')):
                value=item.get(field,default)
                if not isinstance(value,str) or len(value)>8:raise ValueError('direction label')
                c[field]=value
        else:raise ValueError('mode')
        result.append(c)
    return dict(kind='custom',category=category,name=name.strip(),pulse_interval=interval,controls=result)

def action_fields(item):
    """Expose older shared remote bindings as independent directional actions."""
    item=templates.directional(item)
    if item.get('mode')!='remote':return item
    result=dict(item,mode='buttons')
    remote=result.pop('remote','')
    target=result.pop('remote_device','')
    for side in ('up','down'):
        if result.get(side+'_command'):
            result[side]=remote
            if target:result[side+'_remote_device']=target
    return result

def entities(config):return {c[k] for c in config.get('controls',[]) for k in ('entity','up','down','feedback','remote') if c.get(k)}
def snapshot(hass,entity):
    if not entity:return None
    s=hass.states.get(entity)
    if not s:return None
    result=s.as_dict()
    if entity.split('.')[0] in ('climate','water_heater'):
        units=getattr(getattr(hass,'config',None),'units',None)
        if units is not None:result=dict(result,attributes=dict(result.get('attributes',{}),temperature_unit=units.temperature_unit))
    return result
def usable(s):return s is not None and s['state']!='unavailable'

def as_percentage(value, limit):
    number=numeric_attribute(value)
    return round(number*100/limit) if number is not None and 0<=number<=limit else None


# Preserve the selected function even when the user renames its display label.
# Legacy controls without template metadata still use the original label lookup.
_FEEDBACK_LABELS = {
    'power':'电源', 'power_toggle':'电源切换', 'volume':'音量', 'mute':'静音',
    'mute_toggle':'静音切换', 'source':'信号源', 'channel':'频道', 'seek':'播放进度',
    'percentage':'风速', 'oscillating':'摇头', 'preset':'预设', 'direction':'方向',
    'temperature':'温度', 'room_temperature':'室温', 'humidity':'设定湿度',
    'fan':'风速', 'mode':'模式', 'position':'开合度', 'position_state':'开合度',
    'battery':'电量', 'current_humidity':'当前湿度', 'tilt':'叶片角度',
    'water_target':'设定水温', 'water_current':'当前水温',
    'brightness':'亮度', 'color_temperature':'色温',
}


def power_actions(item):
    # Explicit bindings win over a user-defined caption. Never reinterpret a
    # temperature, volume or mode template just because its caption changed.
    if item.get('mode') not in ('buttons', 'remote') or item.get('single'):
        return False
    if item.get('role', 'auto') != 'auto':
        return item['role'] == 'power'
    if item.get('template'):
        return item['template'] in ('power', 'power_toggle')
    return item['label'].strip().casefold() in (
        '开关', '电源', '电源开关', '开关机', '电源切换', '开/关', 'power', 'on/off')


def read_feedback(config, item, state):
    """Resolve the selected feature before looking at a multi-function entity's state."""
    domain=item['feedback'].partition('.')[0]
    attrs=state.get('attributes',{})
    attr=item.get('feedback_attribute')
    label=_FEEDBACK_LABELS.get(item.get('template'),item['label'])
    if power_actions(item):label='电源'
    if item.get('template')=='fan' and domain=='vacuum':label='吸力'
    role=item.get('role') or item.get('feature')
    if not role or role=='auto':
        role={'开关':'power','电源':'power','电源切换':'power','风速':'fan','模式':'mode','设定温度':'temperature',
              '温度':'temperature','目标温度':'temperature'}.get(label)
    if attr:
        value=attrs.get(attr) if safe_attribute(attr) else None
        if item.get('mode')=='entity':
            if (attr,item.get('feature')) in (('volume_level','volume'),('brightness','brightness')):
                return as_percentage(value,1 if attr=='volume_level' else 255),'percentage'
        if role=='temperature' and config.get('category')=='climate':
            value=target_temperature(state,attr) if safe_attribute(attr,'temperature') else None
        return value,attr
    if domain in ('button','input_button','scene','script'):
        return None,None
    if item.get('mode')=='entity' and domain in devices.DOMAINS:
        # A user label may have been renamed. Prefer the selected feature, and
        # never substitute a TV's 'playing' state for a missing numeric value.
        source=next((x for x in devices.public(state) if x['key']==item['feature']),None)
        if source is not None:return source.get('value'),None
    if domain in ('climate','remote') or config.get('category')=='climate':
        if role=='temperature':return target_temperature(state),'temperature'
        if role in ('mode','fan'):return read_choice(state,role),None
        if role=='power' and domain=='climate' and state['state'] not in ('unknown','unavailable'):
            return state['state']!='off',None
    if domain=='remote':return None,None
    if role=='power' and domain=='sensor' and attrs.get('unit_of_measurement'):
        return None,None  # A power reading in watts is not a switch state.
    features={
        'media_player':{'音量':'volume_level','静音':'is_volume_muted','静音切换':'is_volume_muted',
                        '音源':'source','信号源':'source',
                        '频道':'media_channel','节目':'media_title','进度':'media_position','播放进度':'media_position'},
        'fan':{'风速':'percentage','摇头':'oscillating','预设':'preset_mode','方向':'direction'},
        'climate':{'设定湿度':'humidity','室温':'current_temperature','预设':'preset_mode'},
        'vacuum':{'吸力':'fan_speed','电量':'battery_level'},
        'cover':{'开合度':'current_position','叶片角度':'current_tilt_position'},
        'humidifier':{'湿度':'humidity','设定湿度':'humidity','当前湿度':'current_humidity','模式':'mode'},
        'water_heater':{'水温':'temperature','设定温度':'temperature','设定水温':'temperature','当前水温':'current_temperature'},
        'light':{'亮度':'brightness','色温':'color_temp_kelvin'},
    }
    prop=features.get(domain,{}).get(label)
    if prop:
        value=attrs.get(prop)
        if prop=='media_channel' and not safe_value(value):
            value=next((attrs[key] for key in ('channel','channel_number') if safe_value(attrs.get(key))),None)
        if prop in ('volume_level','brightness'):
            return as_percentage(value,1 if prop=='volume_level' else 255),'percentage'
        return value,prop
    if domain=='media_player' and role=='power':
        return (state['state'] not in ('off','standby') if safe_value(state['state']) else None),None
    if role=='power' and domain in ('switch','binary_sensor','input_boolean','light','fan','humidifier'):
        return power_value(state['state']),None
    return state['state'],None


def apply_feedback(hass, config, item, public):
    """Report the selected feedback only, including when the source goes offline."""
    state=snapshot(hass,item['feedback'])
    public['value']=None
    public.pop('display_value',None)
    public.pop('playback_state',None)
    if not usable(state):
        return
    value,attr=read_feedback(config,item,state)
    if not safe_value(value):
        return
    kind=public.get('kind')
    if kind=='toggle':
        if item.get('feature')=='playback' and state['state'] in ('playing','paused','idle','buffering','off','on'):
            public['playback_state']=state['state']
            value=state['state']=='playing'
        else:
            value=power_value(value)
    elif kind=='number':
        value=numeric_attribute(value)
        if value is None or not devices.finite(public.get('minimum')) or not devices.finite(public.get('maximum')):
            return
        if not public['minimum']<=value<=public['maximum']:
            return
    elif kind!='choice' and isinstance(value,str):
        number=numeric_attribute(value)
        if number is not None:value=number
    public['value']=value
    if not public.get('unit'):
        attrs=state.get('attributes',{})
        if not attr:public['unit']=attrs.get('unit_of_measurement','')
        elif attr in ('temperature','current_temperature','target_temperature','target_temp'):public['unit']=attrs.get('temperature_unit','°C')
        elif attr in ('current_position','current_tilt_position','humidity','current_humidity','percentage','battery_level'):public['unit']='%'
        elif attr=='color_temp_kelvin':public['unit']='K'
        elif attr in ('media_position','media_duration'):public['unit']='s'


def entity_control(hass, config, item, state):
    source=next((x for x in devices.public(state) if x['key']==item['feature']),{}) if state else {}
    public=dict(source,key=item['key'],label=item['label'])
    if item.get('template')=='track' and config.get('editor',{}).get('icon')=='tv':
        public.update(up_label='上一集',down_label='下一集')
    public.setdefault('value',None)
    public.setdefault('supported',False)
    public.setdefault('kind','readonly')
    if item.get('unit'):public['unit']=item['unit']
    if item.get('feedback'):
        apply_feedback(hass,config,item,public)
        if item['feature']=='power' and public['value'] is None and type(source.get('value')) is bool:
            public['value']=source['value']
    if public['kind']=='number':
        if item.get('step') is not None:public['step']=item['step']
        if public['value'] is None:public['supported']=False
    return public


def controls(hass,config):
    result=[]
    for c in config['controls']:
        c=templates.directional(c)
        if c['mode']=='entity':
            result.append(entity_control(hass,config,c,snapshot(hass,c['entity'])))
            continue
        public=dict(key=c['key'],label=c['label'],value=None,supported=False,kind='relative',unit=c.get('unit',''))
        if power_actions(c):
            fields=action_fields(c)
            public['kind']=power_kind(fields,'up','down')
            if public['kind']=='toggle':
                public['role']='power'
                # A switch used on both sides also reports the actual state.
                if fields.get('up')==fields.get('down') and str(fields.get('up')).startswith(('switch.','input_boolean.')):
                    source=snapshot(hass,fields['up'])
                    if usable(source):public['value']=power_value(source['state'])
        if c.get('feedback'):
            native=public['value']
            apply_feedback(hass,config,c,public)
            if public['value'] is None:public['value']=native
        public.update(up_label=c.get('up_label','增加'),down_label=c.get('down_label','减少'),
                      can_up=usable(snapshot(hass,c.get('up'))),can_down=usable(snapshot(hass,c.get('down'))))
        if c['mode']=='remote':
            ready=usable(snapshot(hass,c.get('remote')))
            public.update(can_up=ready and bool(c.get('up_command')),can_down=ready and bool(c.get('down_command')))
        if c['mode']=='readonly':
            public.update(kind='readonly',can_up=False,can_down=False,unsupported_reason='只读状态')
        elif c.get('single'):
            public.update(kind='action',can_down=False,down_label='')
        public['supported']=c['mode'] in ('buttons','remote') and (public['can_up'] or public['can_down'])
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
    c=templates.directional(c)
    if c['mode']=='entity':
        s=snapshot(hass,c['entity'])
        if not s:raise ValueError('entity missing')
        if 'delta' in body and ('step' in c or c.get('feedback')):
            delta=body['delta']
            if 'value' in body or type(delta) is not int or not 1<=abs(delta)<=20:raise ValueError('delta')
            control=entity_control(hass,config,c,s)
            if not control['supported']:raise ValueError('unsupported')
            current=pending if pending is not None else control['value']
            if control['kind']=='number':
                lo,hi,step=control['minimum'],control['maximum'],control['step']
                if not all(devices.finite(v) for v in (lo,hi,step,current)) or not lo<=current<=hi or step<=0:
                    raise ValueError('range')
                value=round(max(lo,min(hi,current+delta*step)),8)
                if c['feature'] not in ('temperature','value'):value=round(value)
                # Native service validation, conversion and permission checks still apply.
                body={'value':value}
            elif control['kind']=='choice' and c.get('feedback'):
                if current not in control['choices']:raise ValueError('unknown choice')
                pending=current
        return devices.plan(s,c['feature'],body,pending)
    if c['mode'] not in ('buttons','remote') or 'value' in body:raise ValueError('relative only')
    delta=body.get('delta')
    if type(delta) is not int or not delta or abs(delta)>20:raise ValueError('delta')
    if c.get('single'):
        if delta<0:raise ValueError('direction unavailable')
        delta=1
    elif power_actions(c):
        delta=1 if delta>0 else -1
    if c['mode']=='remote':
        if not usable(snapshot(hass,c['remote'])):raise ValueError('remote unavailable')
        command=c.get('up_command' if delta>0 else 'down_command')
        return [send_command(c['remote'],command,c.get('remote_device'))]*abs(delta),None
    side='up' if delta>0 else 'down'
    entity=c.get(side)
    if not entity or not usable(snapshot(hass,entity)):raise ValueError('direction unavailable')
    if entity.startswith('remote.'):
        request=send_command(entity,c.get(side+'_command'),c.get(side+'_remote_device'))
        return [request]*abs(delta),None
    if c.get('single') and entity.partition('.')[0] in ('switch','input_boolean'):
        return [(entity.partition('.')[0],'toggle',{'entity_id':entity})],None
    return [trigger(entity,delta>0)]*abs(delta),None
