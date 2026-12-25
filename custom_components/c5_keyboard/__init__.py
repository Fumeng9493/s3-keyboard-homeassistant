"""Authenticated local control panels for C5/DialtaroKeyX1s."""
from __future__ import annotations
import asyncio,json,math,time,re
from aiohttp import web
try:
    from homeassistant.components.http import HomeAssistantView
except ImportError:
    from homeassistant.helpers.http import HomeAssistantView
from homeassistant.auth.permissions.const import POLICY_READ,POLICY_CONTROL
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from .icons import normalized, ICONS
from contextlib import AsyncExitStack, asynccontextmanager
from .profiles import layout, merge
from .const import DOMAIN,MAX_DEVICES,SCHEMA_VERSION
from .composite import entities as mapped_entities, slot_payload, plan, validate_mapping
from . import devices,custom,media_actions,editor
from .remote_state import RemoteState
from .labels import decorate as display_labels
from homeassistant.helpers.storage import Store
from .composite import entities as legacy_entities, slot_payload as legacy_payload, plan as legacy_plan, validate_mapping as legacy_validate

@asynccontextmanager
async def control_locks(panel, entities):
    # Keep dependent service calls ordered without blocking unrelated devices.
    locks = panel.setdefault("entity_locks", {})
    async with AsyncExitStack() as stack:
        for entity in sorted(set(entities)):
            await stack.enter_async_context(locks.setdefault(entity, asyncio.Lock()))
        yield

def mapped_entities(c):return custom.entities(c) if c.get("kind")=="custom" else legacy_entities(c)
def slot_payload(*args):return (custom.slot_payload if args[1].get("kind")=="custom" else legacy_payload)(*args)
def plan(*args):return (custom.plan if args[1].get("kind")=="custom" else legacy_plan)(*args)
def validate_mapping(c):return custom.validate(c) if c.get("kind")=="custom" else legacy_validate(c)

def extra_entities(values, slot):
    return custom.entities(values.get('extra_'+str(slot), {}))


def slot_entities(values, slot):
    suffix = str(slot)
    entities = extra_entities(values,slot) | media_actions.entities(values.get('media_'+suffix, {}))
    if values.get('custom_'+suffix):
        entities.update(mapped_entities(values['custom_'+suffix]))
    if values.get('device_'+suffix):
        entities.add(values['device_'+suffix])
    return entities


def apply_pending(pending, key, control):
    """Retire only this target, so a later external change cannot revive it."""
    record = pending.get(key)
    if record is None:
        return
    current, target = control.get('value'), record['value']
    matched = current == target
    if devices.finite(current) and devices.finite(target):
        matched = math.isclose(current, target, rel_tol=0, abs_tol=1e-8)
    changed = 'baseline' in record and current != record['baseline'] and current not in record.get('intermediate', ())
    if matched or changed or record['expires'] <= time.monotonic():
        pending.pop(key, None)
    else:
        control.update(pending=True, requested_value=target)

def pending_record(previous, baseline, target):
    # A rapid reversal can report earlier accepted targets before its final value.
    # Other changes are authoritative immediately, including changes to unknown.
    intermediate = []
    if previous and previous['expires'] > time.monotonic():
        intermediate = [*previous.get('intermediate', ()), previous['value']][-20:]
    return dict(value=target, baseline=baseline, intermediate=intermediate, expires=time.monotonic()+1.5)


def absolute_number(domain, control):
    """Only standard, writable numbers with a reliable local calculation base."""
    if control.get('kind') != 'number' or not control.get('supported'):
        return False
    low, high, step, value = (control.get(k) for k in ('minimum','maximum','step','value'))
    points = (low, high, step, value, control.get('requested_value', value))
    if not all(devices.finite(x) and abs(x) <= 1e9 and round(x, 3) == x for x in points):
        return False
    if step <= 0 or high <= low or not all(low <= x <= high for x in points[3:]):
        return False
    if domain in ('number','input_number'):
        # HA may reject off-grid values, including a clamped maximum.
        return all(abs((x-low)/step - round((x-low)/step)) <= 1e-5 for x in (high, *points[3:]))
    if domain in ('light','cover','fan','humidifier','media_player'):
        return all(int(x) == x for x in points)
    return domain in ('climate','water_heater')

def response_payload(hass,entry,user,request):
    query=getattr(request,"query",{})
    slot=None
    if query.get("compact")=="1":
        try:slot=int(query.get("slot",1))
        except (ValueError,TypeError):slot=1
    data=panel_payload(hass,entry,user,getattr(request,"keyboard_serial",None),slot)
    if slot is not None:
        keep={"custom_label","key","label","value","unit","supported","pending","requested_value","kind","up_label","down_label","can_up","can_down","minimum","maximum","step","absolute","display_value","display_requested_value","state_source","role","playback_state"}
        for s in data["slots"]:
            s["controls"]=[{k:v for k,v in c.items() if k in keep} for c in s.get("controls",[])]
    return display_labels(data)

async def async_setup(hass,config):
    from .panel import async_setup_panel
    await async_setup_panel(hass)
    return True

def active_entry(hass):
    # Configuration order is stable even when entries load concurrently.
    return next((item for item in hass.config_entries.async_entries(DOMAIN)
                 if item.disabled_by is None), None)

async def async_setup_entry(hass,entry):
    primary = active_entry(hass)
    if primary is None or primary.entry_id != entry.entry_id:
        # Keep legacy extra entries and their pairing stores dormant.
        return True
    data=hass.data.setdefault(DOMAIN,{'entries':{}})
    store=Store(hass,1,DOMAIN+'.'+entry.entry_id+'.remote')
    remote=RemoteState(store,await store.async_load())
    data['entries'][entry.entry_id]={'entry':entry,'lock':asyncio.Lock(),'pending':{},'remote':remote}
    from .secure_channel import setup_links, ProvisionView, SecureView
    await setup_links(hass,entry,data['entries'][entry.entry_id])
    if not data.get('registered'):
        hass.http.register_view(ProvisionView(hass))
        hass.http.register_view(SecureView(hass))
        hass.http.register_view(KeyboardPanelView(hass))
        hass.http.register_view(KeyboardNamesView(hass))
        hass.http.register_view(KeyboardFeaturesView(hass))
        hass.http.register_view(KeyboardPanelsView(hass));data['registered']=True
    entry.async_on_unload(entry.add_update_listener(_updated))
    return True

async def _updated(hass,entry):await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass,entry):
    panel=hass.data.get(DOMAIN,{}).get('entries',{}).get(entry.entry_id)
    if panel:
        async with panel['lock']:await panel['remote'].flush()
    hass.data.get(DOMAIN,{}).get('entries',{}).pop(entry.entry_id,None)
    return True

def panel_payload(hass,entry,user,serial=None,only_slot=None):
    values=layout(entry,serial);slots=[]
    runtime=hass.data.get(DOMAIN,{}).get('entries',{}).get(entry.entry_id,{})
    remote=runtime.get('remote')
    pending=runtime.get('pending',{})
    for number in range(1,MAX_DEVICES+1):
        if only_slot is not None and only_slot != number:
            continue
        if not all(user.permissions.check_entity(e,POLICY_READ) for e in extra_entities(values,number)):
            slots.append(dict(slot=number,configured=True,available=False,reason='not_authorized'))
            continue
        mapping=values.get('custom_'+str(number))
        if mapping:
            payload=slot_payload(hass,mapping,number,user,POLICY_READ)
            for c in payload.get('controls',[]):
                if mapping.get('kind')=='custom':c['custom_label']=True
                apply_pending(pending, (serial,'custom_'+str(number),c['key']), c)
                if mapping.get('kind')=='climate' and c['key']=='temperature' and mapping.get('temperature_value') and absolute_number(mapping['temperature_value'].split('.')[0],c):
                    c['absolute']=True
            if remote:
                for c in payload.get('controls',[]):remote.decorate(values,number,mapping,payload.get('kind'),c)
            if payload.get('reason')!='not_authorized':payload['name']=values.get('alias_'+str(number)) or payload.get('name','')
            slots.append(payload);continue
        entity=values.get('device_'+str(number))
        if not entity:slots.append({'slot':number,'configured':False});continue
        if not user.permissions.check_entity(entity,POLICY_READ):
            slots.append({'slot':number,'configured':True,'available':False,'reason':'not_authorized'});continue
        state=hass.states.get(entity)
        if state is None:
            slots.append({'slot':number,'configured':True,'entity_id':entity,'available':False,'reason':'not_found'});continue
        snapshot=state.as_dict();attrs=dict(snapshot.get('attributes',{}))
        if entity.split('.')[0] in ('climate','water_heater'):
            units=getattr(getattr(hass,'config',None),'units',None)
            if units is not None:attrs['temperature_unit']=units.temperature_unit
        snapshot=dict(snapshot,attributes=attrs)
        overrides=values.get('media_'+str(number),{})
        if not all(user.permissions.check_entity(e,POLICY_READ) for e in media_actions.entities(overrides)):
            slots.append({'slot':number,'configured':True,'available':False,'reason':'not_authorized'});continue
        controls=media_actions.controls(snapshot,overrides)
        if snapshot['state']=='unavailable':
            for c in controls:c.update(value=None,supported=False)
        elif snapshot['state']=='unknown' and entity.partition('.')[0] not in ('button','input_button','scene','script'):
            # Some entities report their attributes before their primary state.
            for c in controls:c['supported']=False
        for control in controls:
            apply_pending(pending, (entity,control['key']), control)
            if absolute_number(entity.split('.')[0], control):
                control['absolute']=True
        if remote:
            for c in controls:remote.decorate(values,number,None,entity.split('.')[0],c)
        slots.append({'slot':number,'configured':True,'entity_id':entity,'kind':entity.split('.',1)[0],
            'name':values.get('alias_'+str(number)) or attrs.get('friendly_name',entity),'state':snapshot['state'],
            'available':snapshot['state']!='unavailable' and (snapshot['state']!='unknown' or any(c.get('value') is not None for c in controls) or entity.split('.')[0] in ('button','input_button','scene','script')),
            'controls':controls})
    for payload in slots:
        slot=payload['slot']
        extra=values.get('extra_'+str(slot))
        if extra and 'controls' in payload:
            base_keys=extra.get('editor',{}).get('base')
            if base_keys is not None:
                by_key={c['key']:c for c in payload['controls']}
                payload['controls']=[by_key[k] for k in base_keys if k in by_key]
            more=custom.controls(hass,extra)
            for item in more:
                item['custom_label']=True
                apply_pending(pending,(serial,'custom_'+str(slot),item['key']),item)
                if remote:remote.decorate(values,slot,extra,'custom',item)
            payload['controls']=editor.ordered(payload['controls']+more,extra)
            payload['available']=payload.get('available',False) or any(c.get('supported') or c.get('value') is not None for c in more)
        aliases=values.get('labels_'+str(payload['slot']),{})
        for control in payload.get('controls',[]):
            if values.get('icon_'+str(payload['slot']))=='tv':
                if control['key']=='track':
                    control.update(label='选集',up_label='下一集',down_label='上一集',custom_label=True)
                if control['key']=='source':control.update(label='信号源',custom_label=True)
            if aliases.get(control['key']):
                control.update(label=aliases[control['key']],custom_label=True)
        payload['icon']=normalized(values.get('icon_'+str(payload['slot']),'default'))
    return {'schema':SCHEMA_VERSION,'panel_id':entry.entry_id,'name':values.get('name',entry.title),'slots':slots}

class KeyboardFeaturesView(HomeAssistantView):
    """Read-only picker metadata for the current HA administrator."""
    url='/api/c5_keyboard/{panel_id}/features'
    name='api:c5_keyboard:features'
    requires_auth=True

    def __init__(self,hass):
        self.hass=hass

    async def get(self,request,panel_id):
        from .editor import feature_list
        user=request['hass_user']
        if not getattr(user,'is_admin',False):
            return self.json_message('Administrator required',status_code=403)
        if panel_id not in self.hass.data.get(DOMAIN,{}).get('entries',{}):
            return self.json_message('Panel not loaded',status_code=404)
        entity=request.query.get('entity_id','')
        if not custom.entity_id(entity,devices.DOMAINS):
            return self.json_message('Invalid entity',status_code=400)
        if not user.permissions.check_entity(entity,POLICY_READ):
            return self.json_message('Entity access denied',status_code=403)
        return self.json({'features':feature_list(self.hass,entity)})


class KeyboardPanelsView(HomeAssistantView):
    url='/api/c5_keyboard'
    name='api:c5_keyboard:panels'
    requires_auth=True
    def __init__(self,hass):self.hass=hass
    async def get(self,request):
        user=request['hass_user'];result=[]
        for panel in self.hass.data.get(DOMAIN,{}).get('entries',{}).values():
            entry=panel['entry'];values=entry.options or entry.data
            entities=set().union(*(slot_entities(values,i) for i in range(1,7)))
            if any(e and not user.permissions.check_entity(e,POLICY_READ) for e in entities):continue
            result.append({'panel_id':entry.entry_id,'name':values.get('name',entry.title)})
        return self.json(result)

class KeyboardPanelView(HomeAssistantView):
    url='/api/c5_keyboard/{panel_id}'
    name='api:c5_keyboard:panel'
    requires_auth=True
    def __init__(self,hass):self.hass=hass
    def _panel(self,panel_id):
        return self.hass.data.get(DOMAIN,{}).get('entries',{}).get(panel_id)
    def _legacy_blocked(self,panel,request):
        from .secure_channel import DecodedRequest
        return not isinstance(request,DecodedRequest)
    async def get(self,request,panel_id):
        panel=self._panel(panel_id)
        if panel is None:return self.json_message('Panel not loaded',status_code=404)
        if self._legacy_blocked(panel,request):return self.json_message('Encrypted device channel required',status_code=403)
        return self.json(response_payload(self.hass,panel['entry'],request['hass_user'],request))
    async def post(self,request,panel_id):
        panel=self._panel(panel_id)
        if panel is None:return self.json_message('Panel not loaded',status_code=404)
        if self._legacy_blocked(panel,request):return self.json_message('Encrypted device channel required',status_code=403)
        raw=bytearray()
        async for chunk in request.content.iter_chunked(512):
            raw.extend(chunk)
            if len(raw)>2048:return self.json_message('Request too large',status_code=413)
        try:
            body=json.loads(raw)
            if not isinstance(body,dict):raise ValueError('请求应为JSON对象')
            slot=body.get('slot');option=body.get('option')
            if type(slot) is not int or not 1<=slot<=MAX_DEVICES:raise ValueError('设备位应为1到6')
            if not isinstance(option,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,22}',option):raise ValueError('不支持的控制项')
            serial=getattr(request,'keyboard_serial',None)
            values=layout(panel['entry'],serial)
            user=request['hass_user']
            if not all(user.permissions.check_entity(e,POLICY_READ) for e in slot_entities(values,slot)):
                return self.json_message('Entity access denied',status_code=403)
            mapping=values.get('custom_'+str(slot))
            extra=values.get('extra_'+str(slot))
            is_extra=bool(extra and re.fullmatch(r'x[1-8]',option))
            if is_extra:
                mapping=custom.validate(extra,key_prefix='x')
            elif extra and 'base' in extra.get('editor',{}) and option not in extra['editor']['base']:
                raise ValueError('disabled control')
            elif mapping:
                mapping=validate_mapping(mapping)
            if mapping:
                async with control_locks(panel, mapped_entities(mapping)):
                    record=panel['pending'].get((serial,'custom_'+str(slot),option))
                    prior=record['value'] if record and record['expires']>time.monotonic() else None
                    public=slot_payload(self.hass,mapping,slot,user,POLICY_READ)
                    control=next((c for c in public.get('controls',[]) if c['key']==option),None)
                    if control is None or not control.get('supported',True):raise ValueError('control')
                    delta=body.get('delta')
                    if type(delta) is int and not control.get('can_up' if delta>0 else 'can_down',True):raise ValueError('direction')
                    if record:
                        apply_pending(panel['pending'], (serial,'custom_'+str(slot),option), control)
                        if not control.get('pending'):prior=record=None
                    if prior is not None:control.update(pending=True,requested_value=prior)
                    panel['remote'].decorate(values,slot,mapping,public.get('kind'),control)
                    adjusted,prediction=panel['remote'].prepare(values,slot,mapping,public.get('kind'),control,body)
                    if adjusted.get('delta')==0:requests,value=[],prediction['target']
                    else:requests,value=plan(self.hass,mapping,option,adjusted,prior)
                    if prediction:value=prediction['target']
                    if not all(user.permissions.check_entity(data['entity_id'],POLICY_CONTROL) for _,_,data in requests):
                        return self.json_message('Entity access denied',status_code=403)
                    panel['pending'].pop((serial,'custom_'+str(slot),option),None)
                    async with asyncio.timeout(12):
                        for index,(domain,service,data) in enumerate(requests):
                            if index:await asyncio.sleep(mapping.get('pulse_interval',.15))
                            await self.hass.services.async_call(domain,service,data,blocking=True,context=Context(user_id=user.id))
                            panel['remote'].commit(prediction,index+1,len(requests))
                    if not requests:panel['remote'].commit(prediction,0,0)
                    if value is not None and control.get('value') is not None:
                        record=pending_record(record,control['value'],value)
                        panel['pending'][(serial,'custom_'+str(slot),option)]=record
                return self.json({'accepted':True,'requested_value':value,'panel':response_payload(self.hass,panel['entry'],user,request)})
            entity=values.get('device_'+str(slot))
            if not entity:raise ValueError('设备位尚未配置')
            user=request['hass_user']
            if not user.permissions.check_entity(entity,POLICY_CONTROL) or not user.permissions.check_entity(entity,POLICY_READ):
                return self.json_message('Entity access denied',status_code=403)
            async with control_locks(panel, [entity, *media_actions.entities(values.get('media_'+str(slot),{}))]):
                state=self.hass.states.get(entity)
                if state is None:raise ValueError('设备不存在')
                snapshot=state.as_dict()
                record=panel['pending'].get((entity,option))
                prior=record['value'] if record and record['expires']>time.monotonic() else None
                overrides=values.get('media_'+str(slot),{})
                baseline=next((item.get('value') for item in media_actions.controls(snapshot,overrides) if item['key']==option),None)
                if record:
                    probe={'value':baseline}
                    apply_pending(panel['pending'], (entity,option), probe)
                    if not probe.get('pending'):prior=record=None
                requests,value=media_actions.plan(snapshot,option,body,overrides,prior)
                if not all(user.permissions.check_entity(data['entity_id'],POLICY_CONTROL) and user.permissions.check_entity(data['entity_id'],POLICY_READ) for _,_,data in requests):
                    return self.json_message('Entity access denied',status_code=403)
                async with asyncio.timeout(12):
                    for domain,service,data in requests:
                        await self.hass.services.async_call(domain,service,data,blocking=True,context=Context(user_id=user.id))
                panel['pending'].pop((entity,option),None)
                if value is not None:panel['pending'][(entity,option)]=pending_record(record,baseline,value)
            # accepted describes the service call; the reported state remains authoritative.
            return self.json({'accepted':True,'requested_value':value,'panel':response_payload(self.hass,panel['entry'],user,request)})
        except (ValueError,TypeError,KeyError,UnicodeError):
            return self.json_message('Invalid or unsupported device control',status_code=400)
        except TimeoutError:
            return self.json_message('Control timed out; device outcome is unknown, refresh state',status_code=504)
        except HomeAssistantError:
            return self.json_message('Home Assistant could not execute the device service',status_code=409)

class KeyboardNamesView(HomeAssistantView):
    """Configuration writes require an administrator; control tokens stay unprivileged."""
    url='/api/c5_keyboard/{panel_id}/names'
    name='api:c5_keyboard:names'
    requires_auth=True
    def __init__(self,hass):self.hass=hass
    async def post(self,request,panel_id):
        from .secure_channel import DecodedRequest
        if not isinstance(request,DecodedRequest):return self.json_message('Encrypted device channel required',status_code=403)
        user=request['hass_user']
        if not getattr(user,'is_admin',False):return self.json_message('Administrator required to rename devices',status_code=403)
        panel=self.hass.data.get(DOMAIN,{}).get('entries',{}).get(panel_id)
        if panel is None:return self.json_message('Panel not loaded',status_code=404)
        raw=bytearray()
        async for chunk in request.content.iter_chunked(512):
            raw.extend(chunk)
            if len(raw)>2048:return self.json_message('Request too large',status_code=413)
        try:
            body=json.loads(raw);slot=body['slot'];name=body.get('name','')
            if 'name' not in body and 'icon' not in body:raise ValueError('missing change')
            if 'icon' in body and (not isinstance(body['icon'],str) or body['icon'] not in ICONS):raise ValueError('icon')
            if type(slot) is not int or not 1<=slot<=6 or not isinstance(name,str) or len(name)>32:raise ValueError('name')
            async with panel['lock']:
                entry=panel['entry'];serial=getattr(request,'keyboard_serial',None);values=layout(entry,serial)
                labels=body.get('labels',{})
                current=panel_payload(self.hass,entry,user,serial)['slots']
                item=next((x for x in current if x['slot']==slot and x.get('configured')),None)
                if not item or not isinstance(labels,dict):raise ValueError('slot')
                keys={x['key']:x.get('label') for x in item.get('controls',[])}
                aliases=dict(values.get('labels_'+str(slot),{}))
                for key,value in labels.items():
                    if key not in keys or not isinstance(value,str) or len(value.encode())>30 or (value and not value.isprintable()):raise ValueError('label')
                    if value.strip():
                        editor.check_label(value,aliases.get(key,keys[key]))
                        aliases[key]=value.strip()
                    else:aliases.pop(key,None)
                values['labels_'+str(slot)]=aliases
                if 'name' in body:values['alias_'+str(slot)]=name.strip()
                if 'icon' in body:values['icon_'+str(slot)]=body['icon']
                self.hass.config_entries.async_update_entry(entry,options=merge(entry,serial,values))
            return self.json({'saved':True,'panel':response_payload(self.hass,entry,user,request)})
        except (ValueError,TypeError,KeyError):return self.json_message('Invalid name or slot',status_code=400)
