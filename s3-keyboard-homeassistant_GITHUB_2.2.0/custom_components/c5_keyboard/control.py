"""Home Assistant controls shared by the UI and transport implementation."""
from __future__ import annotations
import math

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
            modes=[x for x in attrs.get('hvac_modes',[]) if x!='off']
            if not value and 'off' not in attrs.get('hvac_modes',[]):raise ValueError('设备没有提供关闭模式')
            if not value:return domain,'set_hvac_mode',dict(data,hvac_mode='off')
            # Prefer the currently running mode; otherwise the first supported mode.
            mode=state.get('state');mode=mode if mode in modes else next(iter(modes),None)
            if mode is None:raise ValueError('空调没有可用模式')
            return domain,'set_hvac_mode',dict(data,hvac_mode=mode)
        return domain,'turn_on' if value else 'turn_off',data
    if domain=='climate' and option in ('mode','fan'):
        key,allowed,service=('hvac_mode','hvac_modes','set_hvac_mode') if option=='mode' else ('fan_mode','fan_modes','set_fan_mode')
        if value not in attrs.get(allowed,[]):raise ValueError('设备不支持这个选项')
        return domain,service,dict(data,**{key:value})
    if domain=='climate' and option=='temperature':
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):raise ValueError('温度无效')
        if not attrs.get('supported_features',0)&1:raise ValueError('设备不支持单一目标温度')
        if not attrs.get('min_temp',-273.15)<=value<=attrs.get('max_temp',1000):raise ValueError('超出设备温度范围')
        return domain,'set_temperature',dict(data,temperature=value)
    if domain=='light' and option=='brightness':
        if not any(x not in ('onoff','unknown') for x in attrs.get('supported_color_modes',[])):raise ValueError('灯不支持调光')
        if type(value) is not int or not 0<=value<=100:raise ValueError('亮度应为0到100')
        return domain,'turn_on',dict(data,brightness_pct=value)
    if domain=='light' and option=='color_temperature':
        if 'color_temp' not in attrs.get('supported_color_modes',[]):raise ValueError('灯不支持调色温')
        if type(value) is not int or not attrs.get('min_color_temp_kelvin',0)<=value<=attrs.get('max_color_temp_kelvin',100000):raise ValueError('超出设备色温范围')
        return domain,'turn_on',dict(data,color_temp_kelvin=value)
    raise ValueError('不支持的控制选项')


def controls_for(state):
    domain=state['entity_id'].split('.',1)[0];a=state.get('attributes',{});result=[]
    def add(key,label,value,**extra):result.append(dict(key=key,label=label,value=value,**extra))
    add('power','开关',state.get('state') not in ('off','unavailable','unknown'),supported=domain=='light' or ('off' in a.get('hvac_modes',[]) and any(x!='off' for x in a.get('hvac_modes',[]))))
    if domain=='climate':
        modes=[x for x in a.get('hvac_modes',[]) if x!='off']
        add('mode','模式',state.get('state'),supported=bool(modes),choices=modes)
        add('fan','风速',a.get('fan_mode'),supported=bool(a.get('fan_modes')),choices=a.get('fan_modes',[]))
        add('temperature','温度',a.get('temperature'),supported=bool(a.get('supported_features',0)&1),minimum=a.get('min_temp'),maximum=a.get('max_temp'),step=a.get('target_temp_step',1),unit=a.get('temperature_unit','°C'))
    elif domain=='light':
        modes=a.get('supported_color_modes',[])
        add('brightness','亮度',round(a.get('brightness',0)*100/255) if a.get('brightness') is not None else None,supported=any(x not in ('onoff','unknown') for x in modes),minimum=0,maximum=100,step=5,unit='%')
        add('color_temperature','色温',a.get('color_temp_kelvin'),supported='color_temp' in modes,minimum=a.get('min_color_temp_kelvin'),maximum=a.get('max_color_temp_kelvin'),step=100,unit='K')
    return result

def step_value(state,option,delta):
    if type(delta) is not int or not -20<=delta<=20 or delta==0:raise ValueError('旋转步数应为-20到20的非零整数')
    controls=controls_for(state)
    control=next((x for x in controls if x['key']==option),None)
    if not control or control.get('supported',True) is False:raise ValueError('设备不支持此控制项')
    if option=='power':return delta>0
    choices=control.get('choices')
    if choices:
        value=control['value']
        return choices[(choices.index(value)+delta)%len(choices)] if value in choices else choices[0 if delta>0 else -1]
    low,high=control.get('minimum'),control.get('maximum')
    if not isinstance(low,(int,float)) or not isinstance(high,(int,float)) or not math.isfinite(low) or not math.isfinite(high) or high<low:raise ValueError('设备没有提供有效的调整范围')
    value=control['value'];value=low if not isinstance(value,(int,float)) else value
    result=round(max(low,min(high,value+delta*control.get('step',1))),3)
    return int(result) if option in ('brightness','color_temperature') else result

def state_with_value(state,option,value):
    """A local calculation base, never written into HA's entity state."""
    result=dict(state,attributes=dict(state.get('attributes',{})));a=result['attributes']
    if option=='temperature':a['temperature']=value
    elif option=='fan':a['fan_mode']=value
    elif option=='mode':result['state']=value
    elif option=='brightness':a['brightness']=round(value*255/100)
    elif option=='color_temperature':a['color_temp_kelvin']=value
    return result
