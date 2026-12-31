"""Home Assistant controls shared by the UI and transport implementation."""
from __future__ import annotations
import math
from .composite import target_temperature, read_choice, numeric_attribute

CLIMATE_OPTIONS = {
    'mode': ('模式','hvac_mode','hvac_modes','set_hvac_mode',0),
    'fan': ('风速','fan_mode','fan_modes','set_fan_mode',8),
    'swing': ('摆风','swing_mode','swing_modes','set_swing_mode',32),
    'swing_horizontal': ('左右摆风','swing_horizontal_mode','swing_horizontal_modes','set_swing_horizontal_mode',512),
    'preset': ('预设','preset_mode','preset_modes','set_preset_mode',16),
}

def options(attrs, key):
    values=attrs.get(key)
    if key=='supported_color_modes' and isinstance(values,(set,frozenset)):values=tuple(values)
    return [x for x in values if isinstance(x,str) and x] if isinstance(values,(list,tuple)) else []

def flags(attrs):
    value=attrs.get('supported_features')
    return int(value) if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


MAX_DEVICES=6

def validate_devices(devices):
    if not isinstance(devices,list) or len(devices)>MAX_DEVICES:
        raise ValueError('最多配置六个设备')
    seen=set()
    for item in devices:
        entity=item.get('entity_id','')
        if not isinstance(entity,str) or not __import__('re').fullmatch(r'(climate|light)\.[a-z0-9_]+',entity):
            raise ValueError('只支持 climate.* 和 light.* 实体')
        if entity in seen:raise ValueError('不能重复分配同一设备')
        seen.add(entity)
    return devices

def control_request(state,option,value):
    entity=state['entity_id'];domain=entity.split('.',1)[0];attrs=state.get('attributes',{})
    if domain not in ('climate','light'):raise ValueError('不支持的设备类型')
    if state.get('state') in ('unavailable','unknown'):raise ValueError('设备当前不可用')
    data={'entity_id':entity}
    if option=='power':
        if type(value) is not bool:raise ValueError('开关状态无效')
        if domain=='climate':
            if flags(attrs) & (256 if value else 128):
                return domain, 'turn_on' if value else 'turn_off', data
            modes=[x for x in options(attrs,'hvac_modes') if x!='off']
            if not value and 'off' not in options(attrs,'hvac_modes'):raise ValueError('设备没有提供关闭模式')
            if not value:return domain,'set_hvac_mode',dict(data,hvac_mode='off')
            # Prefer the currently running mode; otherwise the first supported mode.
            mode=state.get('state');mode=mode if mode in modes else next(iter(modes),None)
            if mode is None:raise ValueError('空调没有可用模式')
            return domain,'set_hvac_mode',dict(data,hvac_mode=mode)
        return domain,'turn_on' if value else 'turn_off',data
    if domain=='climate' and option in CLIMATE_OPTIONS:
        _,key,allowed,service,bit=CLIMATE_OPTIONS[option]
        if value not in options(attrs,allowed) or (bit and 'supported_features' in attrs and not flags(attrs)&bit):raise ValueError('设备不支持这个选项')
        return domain,service,dict(data,**{key:value})
    if domain=='climate' and option=='humidity':
        if not flags(attrs)&4 or type(value) is not int or not attrs.get('min_humidity',30)<=value<=attrs.get('max_humidity',99):raise ValueError('湿度无效')
        return domain,'set_humidity',dict(data,humidity=value)
    if domain=='climate' and option=='temperature':
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):raise ValueError('温度无效')
        if not flags(attrs)&1:raise ValueError('设备不支持单一目标温度')
        low,high=numeric_attribute(attrs.get('min_temp')),numeric_attribute(attrs.get('max_temp'))
        if low is None or high is None or not low<=value<=high:raise ValueError('超出设备温度范围')
        return domain,'set_temperature',dict(data,temperature=value)
    if domain=='light' and option=='brightness':
        if not any(x not in ('onoff','unknown') for x in options(attrs,'supported_color_modes')):raise ValueError('灯不支持调光')
        if type(value) is not int or not 0<=value<=100:raise ValueError('亮度应为0到100')
        return domain,'turn_on',dict(data,brightness_pct=value)
    if domain=='light' and option=='color_temperature':
        if 'color_temp' not in options(attrs,'supported_color_modes'):raise ValueError('灯不支持调色温')
        if type(value) is not int or not attrs.get('min_color_temp_kelvin',0)<=value<=attrs.get('max_color_temp_kelvin',100000):raise ValueError('超出设备色温范围')
        return domain,'turn_on',dict(data,color_temp_kelvin=value)
    raise ValueError('不支持的控制选项')


def controls_for(state):
    domain=state['entity_id'].split('.',1)[0];a=state.get('attributes',{});result=[]
    def add(key,label,value,**extra):result.append(dict(key=key,label=label,value=value,**extra))
    status=state.get('state')
    known=status not in ('unknown','unavailable',None)
    modes=[x for x in options(a,'hvac_modes') if x!='off']
    features=flags(a)
    up=domain=='light' or bool(modes or features&256)
    down=domain=='light' or 'off' in options(a,'hvac_modes') or bool(features&128)
    add('power','开关',status!='off' if known else None,supported=up or down,can_up=up,can_down=down)
    if domain=='climate':
        def choice(key):
            title,attr,available,_,bit=CLIMATE_OPTIONS[key]
            choices=modes if key=='mode' else options(a,available)
            value=read_choice(state,key) if key in ('mode','fan') else a.get(attr)
            if key not in ('mode','fan') and not choices and value is None:return
            supported=bool(choices) and (not bit or 'supported_features' not in a or bool(features&bit))
            add(key,title,value,supported=supported,choices=choices)
        choice('mode')
        choice('fan')
        target=target_temperature(state)
        step=numeric_attribute(a.get('target_temp_step')) or 1
        add('temperature','设定温度',target,supported=target is not None and step>0 and bool(features&1),
            minimum=numeric_attribute(a.get('min_temp')),maximum=numeric_attribute(a.get('max_temp')),
            step=step,unit=a.get('temperature_unit','°C'))
        for key in ('swing','swing_horizontal','preset'):choice(key)
        if features&4:
            humidity=numeric_attribute(a.get('humidity'))
            add('humidity','设定湿度',humidity,supported=humidity is not None,minimum=a.get('min_humidity',30),maximum=a.get('max_humidity',99),step=1,unit='%')
    elif domain=='light':
        modes=options(a,'supported_color_modes')
        dimmable=any(x not in ('onoff','unknown') for x in modes)
        brightness=numeric_attribute(a.get('brightness'))
        add('brightness','亮度',round(brightness*100/255) if brightness is not None and 0<=brightness<=255 else 0 if status=='off' and dimmable else None,supported=dimmable,minimum=0,maximum=100,step=5,unit='%')
        kelvin=numeric_attribute(a.get('color_temp_kelvin'))
        mired=numeric_attribute(a.get('color_temp'))
        if kelvin is None and mired and mired>0:kelvin=round(1e6/mired)
        add('color_temperature','色温',kelvin,supported='color_temp' in modes and kelvin is not None,minimum=a.get('min_color_temp_kelvin'),maximum=a.get('max_color_temp_kelvin'),step=100,unit='K')
    return result

def step_value(state,option,delta):
    if type(delta) is not int or not -20<=delta<=20 or delta==0:raise ValueError('旋转步数应为-20到20的非零整数')
    controls=controls_for(state)
    control=next((x for x in controls if x['key']==option),None)
    if not control or control.get('supported',True) is False:raise ValueError('设备不支持此控制项')
    if option=='power':
        if not control.get('can_up' if delta>0 else 'can_down',True):raise ValueError('不支持该方向')
        return delta>0
    choices=control.get('choices')
    if choices:
        value=control['value']
        if option in ('mode','swing','swing_horizontal','preset'):delta=-delta
        return choices[(choices.index(value)+delta)%len(choices)] if value in choices else choices[0 if delta>0 else -1]
    low,high=control.get('minimum'),control.get('maximum')
    if not isinstance(low,(int,float)) or not isinstance(high,(int,float)) or not math.isfinite(low) or not math.isfinite(high) or high<low:raise ValueError('设备没有提供有效的调整范围')
    value=control['value']
    if type(value) not in (int,float) or not math.isfinite(value):raise ValueError('没有可用的当前设定值')
    result=round(max(low,min(high,value+delta*control.get('step',1))),3)
    return int(result) if option in ('brightness','color_temperature','humidity') else result

def state_with_value(state,option,value):
    """A local calculation base, never written into HA's entity state."""
    result=dict(state,attributes=dict(state.get('attributes',{})));a=result['attributes']
    if option=='temperature':a['temperature']=value
    elif option=='mode':result['state']=value
    elif option in CLIMATE_OPTIONS:a[CLIMATE_OPTIONS[option][1]]=value
    elif option=='humidity':a['humidity']=value
    elif option=='brightness':a['brightness']=round(value*255/100)
    elif option=='color_temperature':a['color_temp_kelvin']=value
    return result
