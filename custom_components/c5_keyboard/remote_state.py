"""Persistent IR remote settings, explicitly separate from device feedback."""
from copy import deepcopy
import hashlib,json,math

ROLES=('auto','power','mode','fan','temperature')
DEFAULTS=dict(enabled=True,temperature_min=16,temperature_max=30,temperature_step=1,
              initial_temperature=26,initial_power='unknown',
              mode_choices='cool,heat,dry,fan_only,auto',initial_mode='cool',
              fan_choices='auto,low,medium,high',initial_fan='auto',epoch=0)

def finite(value):return type(value) in (int,float) and math.isfinite(value)
def choices(value):return [x.strip() for x in value.split(',') if x.strip()]
def validate(values):
    result=dict(DEFAULTS,**{k:v for k,v in values.items() if k in DEFAULTS})
    if type(result['enabled']) is not bool or result['initial_power'] not in ('unknown','on','off'):raise ValueError('remote setting')
    for k in ('temperature_min','temperature_max','temperature_step','initial_temperature'):
        if not finite(result[k]):raise ValueError('remote number')
        result[k]=float(result[k])
    low,high,step=result['temperature_min'],result['temperature_max'],result['temperature_step']
    if not -50<=low<high<=100 or not .1<=step<=10 or not low<=result['initial_temperature']<=high:raise ValueError('remote range')
    for role in ('mode','fan'):
        text=result[role+'_choices'];initial=result['initial_'+role]
        if not isinstance(text,str) or len(text)>300 or not isinstance(initial,str):raise ValueError('remote choices')
        items=choices(text)
        if not 1<=len(items)<=12 or len(set(items))!=len(items) or any(len(v)>24 for v in items) or initial not in items:raise ValueError('remote choice')
    if type(result['epoch']) is not int or not 0<=result['epoch']<=1000000:raise ValueError('remote epoch')
    return result

def role_for(mapping,control):
    role=control.get('role')
    if role in ROLES[1:]:return role
    if mapping and mapping.get('kind')=='custom':
        item=next((x for x in mapping.get('controls',[]) if x['key']==control['key']),{})
        if item.get('role') in ROLES[1:]:return item['role']
    if control['key'] in ROLES[1:]:return control['key']
    return {'开关':'power','电源':'power','模式':'mode','风速':'fan','温度':'temperature','目标温度':'temperature','设定温度':'temperature'}.get(control.get('label',''),'')

def settings(values,slot,kind):
    raw=values.get('remote_'+str(slot))
    if raw is None:return dict(validate(DEFAULTS),enabled=kind=='climate')
    try:return validate(raw)
    except (ValueError,TypeError):return dict(DEFAULTS,enabled=False)

def identity(values,slot,mapping,control,config):
    # Display names and physical key numbers are excluded, so moving a device
    # or changing its name does not erase its remote settings.
    def actions(obj):
        return {k:v for k,v in obj.items() if k not in ('name','key','label','up_label','down_label','pulse_interval','unit','controls')}
    source=actions(mapping) if mapping else {'entity':values.get('device_'+str(slot))}
    if mapping and mapping.get('kind')=='custom':
        item=next((x for x in mapping['controls'] if x['key']==control['key']),{})
        source=actions(item)
    raw=dict(source=source,option=role_for(mapping,control) or control['key'],profile={k:v for k,v in config.items() if not k.startswith('initial_')})
    return hashlib.sha256(json.dumps(raw,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def expects_temperature(mapping,role):
    return role=='temperature' and mapping and mapping.get('kind')=='climate' and any(
        mapping.get(field) for field in ('temperature_state','state_entity','temperature_value'))

class RemoteState:
    def __init__(self,store,data=None):
        self.store=store;self.data={};self.dirty=False
        if isinstance(data,dict):
            for key,value in list(data.items())[-256:]:
                if isinstance(key,str) and len(key)==64 and self.valid_value(value):self.data[key]=value
    @staticmethod
    def valid_value(value):return type(value) is bool or finite(value) or isinstance(value,str) and len(value)<=80
    def remember(self,key,value):
        if not self.valid_value(value) or self.data.get(key,object())==value:return
        self.data.pop(key,None);self.data[key]=value
        while len(self.data)>256:self.data.pop(next(iter(self.data)))
        self.dirty=True
        if self.store:self.store.async_delay_save(lambda:deepcopy(self.data),2)
    async def flush(self):
        if self.store and self.dirty:await self.store.async_save(deepcopy(self.data));self.dirty=False
    def decorate(self,values,slot,mapping,kind,control):
        role=role_for(mapping,control);control['role']=role
        config=settings(values,slot,kind);enabled=config['enabled'] and bool(role)
        key=identity(values,slot,mapping,control,config)
        reported=control.get('value');pending=control.get('pending',False)
        if role=='power' and isinstance(reported,str) and reported.lower() in ('on','off','true','false','1','0'):
            reported=reported.lower() in ('on','true','1');control['value']=reported
        if role=='temperature' and not control.get('unit'):control['unit']='°C'
        if role=='power':control['kind']='toggle'
        if enabled and role=='temperature':
            for field,setting in [('minimum','temperature_min'),('maximum','temperature_max'),('step','temperature_step')]:
                if not finite(control.get(field)):control[field]=config[setting]
        if expects_temperature(mapping,role) and reported is None:
            control.update(display_value=None,state_source='unknown',pending=False)
            control.pop('requested_value',None)
            return
        if enabled and reported is not None and not pending:self.remember(key,reported)
        if pending:
            control.update(display_value=control.get('requested_value'),state_source='requested');return
        if reported is not None:
            control.update(display_value=reported,state_source='reported');return
        current=self.data.get(key)
        if enabled and current is None:
            current=config.get('initial_'+role)
            if role=='power':current=None if current=='unknown' else current=='on'
        control.update(display_value=current if enabled else None,state_source='remote' if enabled and current is not None else 'unknown')
        if enabled and role=='power':control['kind']='toggle'
        if enabled and role=='temperature':
            control.update(kind='number',minimum=config['temperature_min'],maximum=config['temperature_max'],step=config['temperature_step'])
        if enabled and role in ('mode','fan'):control.update(kind='choice',choices=choices(config[role+'_choices']))
    def prepare(self,values,slot,mapping,kind,control,body):
        """Return a prediction only for directional IR controls, never a sensor."""
        role=role_for(mapping,control);config=settings(values,slot,kind)
        if not mapping or not config['enabled'] or not role:return body,None
        if mapping.get('kind')=='custom':
            item=next((c for c in mapping['controls'] if c['key']==control['key']),{})
            relative=item.get('mode')=='buttons'
        else:relative=role=='power' or not (mapping.get(role+'_select') or mapping.get(role+'_value'))
        if not relative:return body,None
        if expects_temperature(mapping,role) and control.get('value') is None:
            # Uncalibrated buttons can still send deltas without seeding a fictitious setpoint.
            return body,None
        delta=body.get('delta')
        if delta is not None and (type(delta) is not int or not delta or abs(delta)>20):raise ValueError('delta')
        if role!='power' and ('value' in body or delta is None):raise ValueError('relative only')
        current=control.get('display_value');effective=delta;target=None
        if role=='power':
            target=body.get('value') if 'value' in body else delta>0
            if type(target) is not bool:raise ValueError('power')
        elif role=='temperature':
            current=current if finite(current) else config['initial_temperature']
            step=config['temperature_step'];low,high=config['temperature_min'],config['temperature_max']
            target=round(max(low,min(high,current+delta*step)),4)
            effective=round((target-current)/step)
            # Only whole physical button presses can be sent.
            target=round(current+effective*step,4)
        else:
            options=choices(config[role+'_choices'])
            aliases={'制冷':'cool','制热':'heat','除湿':'dry','送风':'fan_only','自动':'auto','低速':'low','低风':'low','中速':'medium','中风':'medium','高速':'high','高风':'high'}
            candidate=aliases.get(current,current) if isinstance(current,str) else f'{current:g}' if finite(current) else current
            if candidate in options:current=candidate
            start=options.index(current) if current in options else options.index(config['initial_'+role])
            target=options[(start+delta)%len(options)]
        changed=dict(body)
        if delta is not None:changed['delta']=effective
        return changed,dict(key=identity(values,slot,mapping,control,config),role=role,current=current,target=target,delta=effective,config=config)
    def commit(self,prediction,completed,total):
        if not prediction:return
        value=prediction['target'];role=prediction['role']
        if completed<total:
            sign=1 if prediction['delta']>0 else -1
            if role=='temperature':value=round(prediction['current']+sign*completed*prediction['config']['temperature_step'],4)
            elif role in ('mode','fan'):
                items=choices(prediction['config'][role+'_choices']);start=items.index(prediction['current']) if prediction['current'] in items else items.index(prediction['config']['initial_'+role]);value=items[(start+sign*completed)%len(items)]
        self.remember(prediction['key'],value)
