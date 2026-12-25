from __future__ import annotations
from .icons import ICONS, normalized, CATEGORIES, inferred_icon
import json
import voluptuous as vol
from copy import deepcopy
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .profiles import layout, merge
from .const import DOMAIN, MAX_DEVICES
from .composite import FIELDS, PROPERTIES, OTHER_PROPERTIES, validate_mapping
from . import composite,devices,custom,editor
from . import remote_state,media_actions
from .navigation import NavigationMixin,navigable

def select(options):return selector.SelectSelector(selector.SelectSelectorConfig(options=options,mode="dropdown"))
def optional_entity(fields,key,domains,current):
    fields[vol.Optional(key,description={"suggested_value":current[key]} if current.get(key) else {})]=selector.EntitySelector(selector.EntitySelectorConfig(domain=domains))

def validate(values):
    if not isinstance(values.get('name'),str) or not 1<=len(values['name'].strip())<=48:raise ValueError('name')
    selected=[{'entity_id':values['device_'+str(i)]} for i in range(1,MAX_DEVICES+1) if values.get('device_'+str(i)) and values.get('kind_'+str(i),'standard')=='standard']
    ids=[x['entity_id'] for x in selected]
    if len(set(ids))!=len(ids) or any(not custom.entity_id(e,devices.DOMAINS) for e in ids):raise ValueError('entities')
    for i in range(1,7):
        name=values.get('alias_'+str(i),'')
        if not isinstance(name,str) or len(name)>32:raise ValueError('alias')
        if values.get('kind_'+str(i),'standard') not in ('standard','climate','light','custom'):raise ValueError('kind')
    return {k:v.strip() if isinstance(v,str) else v for k,v in values.items() if k=='name' or (k.startswith(('device_','alias_')) and v)}

def mapping_schema(kind,current):
    fields={vol.Required('name',default=current.get('name','组合空调' if kind=='climate' else '组合灯')):str}
    optional_entity(fields,'state_entity',[kind,'sensor','remote'],current)
    for role in composite.CARD_LABELS[kind]:
        if role!='power':
            key=role+('_select' if role in ('mode','fan') else '_value')
            optional_entity(fields,key,FIELDS[key],current)
        key=role+'_state'
        optional_entity(fields,key,[d for d in FIELDS[key] if d not in ('climate','light') or d==kind],current)
        attr=role+'_attribute'
        fields[vol.Optional(attr,description={'suggested_value':current.get(attr,'')})]=str
        for suffix in (('_on','_off') if role=='power' else ('_up','_down')):
            key=role+suffix
            optional_entity(fields,key,FIELDS[key],current)
            command=key+'_command'
            fields[vol.Optional(command,description={'suggested_value':current.get(command,'')})]=str
    fields[vol.Optional('remote_device',description={'suggested_value':current.get('remote_device','')})]=str
    fields[vol.Optional('pulse_interval',default=current.get('pulse_interval',.15))]=vol.All(vol.Coerce(float),vol.Range(min=0,max=.5))
    return vol.Schema(fields)

def attribute_keys():
    return json.dumps(dict(PROPERTIES,feedback=sorted(OTHER_PROPERTIES)),ensure_ascii=False)


def feedback_preview(hass, mapping):
    # Options flows are admin-only. Read current HA state without sending actions
    # or touching the keyboard's pending requests and stored remote estimates.
    controls=composite.controls(hass,mapping,diagnostics=True)
    return json.dumps([{key:c.get(key) for key in
                        ('key','label','value','unit','source_entity','can_up','can_down')}
                       for c in controls],ensure_ascii=False)


def editor_error(exc, fallback='invalid_mapping'):
    message=str(exc)
    if message in ('control_limit','invalid_base','invalid_feature','invalid_label','missing_tag'):
        return message
    return {'attribute':'invalid_feedback','remote command':'invalid_command','empty':'missing_action',
            'label/unit':'invalid_label','step':'invalid_step','integer step':'invalid_step',
            'empty feedback':'missing_feedback','empty actions':'missing_action',
            'remote commands':'invalid_command'}.get(message, fallback)


class MappingFlow:
    async def begin(self,user_input,current):
        self._values=validate(user_input);self._current=current
        self._todo=[(i,user_input.get('kind_'+str(i),'standard')) for i in range(1,7) if user_input.get('kind_'+str(i),'standard')!='standard']
        return await self.async_step_mapping()
    async def async_step_mapping(self,user_input=None):
        errors={}
        if not self._todo:return await self._mapping_done()
        i,kind=self._todo[0]
        if kind=='custom':return await self.async_step_custom(user_input)
        info={'slot':str(i),'kind':kind,'attributes':attribute_keys()}
        raw=None
        if user_input is not None:
            user_input=dict(user_input)
            raw=user_input.pop('_editor',None)
            try:
                preview=user_input.pop('_preview',False)
                extra=self._values.get('extra_'+str(i))
                if raw is not None:
                    extra=editor.build(self.hass,raw,'附加项','custom',user_input.get('pulse_interval',.15),
                                       kind=kind,previous=extra,aliases=self._values.get('labels_'+str(i)))
                candidate=dict(user_input,kind=kind)
                if self._values.get('alias_'+str(i)):candidate['name']=self._values['alias_'+str(i)]
                if raw is not None and 'base' in raw:
                    candidate['cards']=raw['base']
                elif raw is None:
                    previous=self._current.get('custom_'+str(i),{})
                    if 'cards' in previous:candidate['cards']=previous['cards']
                mapping=validate_mapping(candidate,preview=preview,allow_empty=bool(extra and extra.get('controls')))
                if preview:
                    items=json.loads(feedback_preview(self.hass,mapping))+editor.preview(self.hass,extra)
                    info['preview']=json.dumps(editor.ordered(items,extra),ensure_ascii=False)
                else:
                    if raw is not None:editor.assign(self._values,i,extra)
                    self._values['custom_'+str(i)]=mapping
                    self._values.pop('device_'+str(i),None)
                    self._todo.pop(0)
                    return await self.async_step_mapping()
            except (ValueError,TypeError) as exc:errors['base']=editor_error(exc)
        current=user_input if user_input is not None else self._current.get('custom_'+str(i),{})
        if not current.get('name') and self._values.get('alias_'+str(i)):current=dict(current,name=self._values['alias_'+str(i)])
        values=dict(self._values)
        values['custom_'+str(i)]=self._current.get('custom_'+str(i),{})
        info['editor']=editor.describe(values,i,kind,raw)
        return self.async_show_form(step_id='mapping',data_schema=mapping_schema(kind,current),errors=errors,description_placeholders=info)

    async def async_step_custom(self,user_input=None):
        i,_=self._todo[0];current=self._current.get('custom_'+str(i),{});errors={}
        icon=self._values.get('icon_'+str(i))
        category=CATEGORIES.get(icon,icon)
        if category not in custom.CATEGORIES:category=current.get('category','climate')
        info={'slot':str(i),'category':category,'attributes':attribute_keys()}
        raw=(user_input or {}).get('_editor')
        if user_input is not None:
            if self._values.get('alias_'+str(i)):user_input=dict(user_input,name=self._values['alias_'+str(i)])
            try:
                if raw is not None:
                    config=editor.build(self.hass,raw,user_input['name'],category,user_input['pulse_interval'],previous=current,
                                        aliases=self._values.get('labels_'+str(i)))
                    if user_input.get('_preview'):
                        info['preview']=json.dumps(editor.preview(self.hass,config),ensure_ascii=False)
                    else:
                        config['editor']['icon']=icon
                        editor.assign(self._values,i,config,extra=False)
                        self._values.pop('extra_'+str(i),None)
                        self._values.pop('device_'+str(i),None)
                        self._todo.pop(0)
                        return await self.async_step_mapping()
                else:
                    count=user_input['count']
                    if type(count) is not int or not 1<=count<=8 or not user_input['name'].strip():raise ValueError('count')
                    self._custom=dict(kind='custom',name=user_input['name'],category=user_input['category'],pulse_interval=user_input['pulse_interval'],controls=[])
                    self._count=count;return await self.async_step_control()
            except (KeyError,ValueError,TypeError) as exc:errors['base']=editor_error(exc)
        values=dict(self._values);values['custom_'+str(i)]=current
        info['editor']=editor.describe(values,i,'custom',raw)
        data=user_input or current
        fields={vol.Required('name',default=data.get('name',self._values.get('alias_'+str(i),ICONS.get(icon,'我的设备')))):vol.All(str,vol.Length(min=1,max=48)),
                vol.Required('category',default=category):select([{'value':d,'label':devices.LABELS.get(d,'自定义设备')} for d in custom.CATEGORIES]),
                vol.Required('count',default=len(current.get('controls',[])) or 1):vol.All(int,vol.Range(min=1,max=8)),
                vol.Required('pulse_interval',default=data.get('pulse_interval',.15)):vol.All(vol.Coerce(float),vol.Range(min=0,max=.5))}
        return self.async_show_form(step_id='custom',data_schema=vol.Schema(fields),errors=errors,description_placeholders=info)

    async def async_step_control(self,user_input=None):
        i,_=self._todo[0];index=len(self._custom['controls']);errors={}
        old=self._current.get('custom_'+str(i),{}).get('controls',[])
        saved_label=old[index].get('label','') if index<len(old) else ''
        if user_input is not None:
            try:
                user_input.pop('_preview',None)
                editor.check_label(user_input.get('label'),saved_label)
                c=dict(user_input,key='c'+str(index+1))
                if c.get('mode')=='single':c.update(mode='buttons',single=True)
                if c.get('mode')=='entity':
                    s=custom.snapshot(self.hass,c.get('entity'))
                    choices=[x for x in devices.public(s) if x.get('supported')] if s else []
                    if not choices:raise ValueError('missing controllable entity')
                    self._editing=c;self._features=choices;return await self.async_step_feature()
                custom.validate(dict(self._custom,controls=self._custom['controls']+[c]))
                return await self._append_control(c)
            except (KeyError,TypeError,ValueError) as exc:errors['base']=editor_error(exc)
        current=user_input if user_input is not None else custom.action_fields(old[index]) if index<len(old) else {}
        icon=self._values.get('icon_'+str(i))
        fields={vol.Required('label',default=current['label'] if current.get('label') else vol.UNDEFINED):vol.All(str,vol.Length(min=1,max=max(editor.MAX_LABEL_LENGTH,len(saved_label)))),
                vol.Required('mode',default='single' if current.get('single') else current.get('mode','readonly' if icon=='temperature' else 'buttons')):select([
                    {'value':'entity','label':'设备功能'},{'value':'single','label':'单击控制'},
                    {'value':'buttons','label':'双向控制'},{'value':'readonly','label':'仅显示状态'}])}
        optional_entity(fields,'entity',devices.DOMAINS,current)
        for side in ('up','down'):
            optional_entity(fields,side,custom.TRIGGERS+['remote'],current)
            for key in (side+'_command',side+'_remote_device'):
                fields[vol.Optional(key,description={'suggested_value':current.get(key,'')})]=str
        optional_entity(fields,'feedback',devices.DOMAINS+['remote'],current)
        for key,default in (('up_label','增加'),('down_label','减少'),('unit','')):
            fields[vol.Optional(key,default=current.get(key,default))]=vol.All(str,vol.Length(max=8))
        fields[vol.Optional('feedback_attribute',description={'suggested_value':current.get('feedback_attribute','')})]=str
        if self._custom.get('category')=='climate' or current.get('role') not in (None,'auto'):
            fields[vol.Optional('role',default=current.get('role','auto'))]=select([{'value':role,'label':label} for role,label in [('auto','自动识别'),('power','空调开关'),('mode','空调模式'),('fan','空调风速'),('temperature','空调温度')]])
        return self.async_show_form(step_id='control',data_schema=vol.Schema(fields),errors=errors,description_placeholders={'slot':str(i),'index':str(index+1),'count':str(self._count),'attributes':attribute_keys(),'category':self._custom.get('category','custom')})

    async def async_step_feature(self,user_input=None):
        errors={}
        if user_input is not None:
            try:
                if user_input['feature'] not in [c['key'] for c in self._features]:raise ValueError('feature')
                c=dict(self._editing,feature=user_input['feature'])
                custom.validate(dict(self._custom,controls=self._custom['controls']+[c]))
                return await self._append_control(c)
            except (ValueError,KeyError,TypeError):errors['base']='invalid_mapping'
        i,_=self._todo[0];old=self._current.get('custom_'+str(i),{}).get('controls',[]);index=len(self._custom['controls'])
        default=old[index].get('feature') if index<len(old) else None
        keys=[c['key'] for c in self._features]
        return self.async_show_form(step_id='feature',data_schema=vol.Schema({vol.Required('feature',default=default if default in keys else keys[0]):select([{'value':c['key'],'label':c['label']} for c in self._features])}),errors=errors,description_placeholders={'slot':str(i),'index':str(index+1),'count':str(self._count)})

    async def _append_control(self,c):
        self._custom['controls'].append(c)
        if len(self._custom['controls'])<self._count:return await self.async_step_control()
        i,_=self._todo.pop(0);self._values['custom_'+str(i)]=custom.validate(self._custom);self._values.pop('device_'+str(i),None)
        return await self.async_step_mapping()

class DeviceManager(NavigationMixin):
    """A draft device list; no entry changes until the user chooses Save."""
    def _start_manager(self,current):
        self._manager=True;self._draft=deepcopy(current);self._origin=None
    def _slots(self):return [i for i in range(1,7) if self._draft.get('device_'+str(i)) or self._draft.get('custom_'+str(i))]
    @staticmethod
    def _clear_slot(values,slot):
        for prefix in ('device_','custom_','alias_','remote_','media_','icon_','labels_','extra_','scope_'):values.pop(prefix+str(slot),None)
    @staticmethod
    def _scope_info(values,slot):
        if not slot:return {}
        suffix=str(slot)
        if 'scope_'+suffix in values:
            # An explicit empty string means the user selected all devices.
            return {'device_scope':values['scope_'+suffix]}
        # Older configurations only have entity IDs. The frontend can resolve
        # them against the current HA registry if they identify a single device.
        entity=values.get('device_'+suffix)
        if entity:ids={entity}
        else:
            mapping=values.get('custom_'+suffix,{})
            ids=custom.entities(mapping) if mapping.get('kind')=='custom' else composite.entities(mapping)
            ids.update(custom.entities(values.get('extra_'+suffix,{})))
        return {'scope_entities':json.dumps(sorted(ids))} if ids else {}

    def _slot_name(self,slot):
        values=self._draft;entity=values.get('device_'+str(slot));mapping=values.get('custom_'+str(slot),{})
        name=values.get('alias_'+str(slot)) or mapping.get('name')
        if not name and entity and getattr(self,'hass',None):
            state=custom.snapshot(self.hass,entity);name=state.get('attributes',{}).get('friendly_name') if state else None
        return name or entity or '未命名设备'
    async def async_step_devices(self,user_input=None):
        options={'slot_'+str(i):'按键 '+str(i)+' · '+self._slot_name(i) for i in self._slots()}
        if len(options)<6:options['add']='添加设备'
        if isinstance(self, KeyboardOptionsFlow):
            panel=getattr(self.hass,'data',{}).get(DOMAIN,{}).get('entries',{}).get(self.config_entry.entry_id,{})
            links=getattr(panel.get('secure_links'),'links',{})
            self._keyboard_choices=[None]+sorted(links)
            if links:
                for i,sn in enumerate(self._keyboard_choices):
                    options['keyboard_'+str(i)]=sn or '默认布局'
        options['finish']='保存设置'
        return self.async_show_menu(step_id='devices',menu_options=options,description_placeholders={'count':str(len(self._slots())), 'selected_serial':getattr(self,'_keyboard',None) or '', **options})
    async def async_step_device(self,user_input=None):
        options={'devices':'← 返回设备列表','edit_device':'设备基本设置'}
        options['configure']='配置控制项'
        mapping=self._draft.get('custom_'+str(self._selected_slot),{});kind=mapping.get('category',mapping.get('kind')) or self._draft.get('device_'+str(self._selected_slot),'').split('.')[0]
        if kind=='climate' and mapping:options['remote']='遥控记忆与校准'
        if self._draft.get('device_'+str(self._selected_slot),'').startswith('media_player.'):options['media']='影音播放动作'
        options.update(remove='删除此设备')
        info={'device':'按键 '+str(self._selected_slot)+' · '+self._slot_name(self._selected_slot)}
        if mapping.get('kind') in ('climate','light'):
            info['preview']=feedback_preview(self.hass,mapping)
        elif mapping.get('kind')=='custom':
            info['preview']=json.dumps([dict(label=c['label'],value=c.get('value'),unit=c.get('unit'),
                source_entity=item.get('feedback') or item.get('entity') or '')
                for c,item in zip(custom.controls(self.hass,mapping),mapping['controls'])],ensure_ascii=False)
        elif kind:
            state=custom.snapshot(self.hass,self._draft['device_'+str(self._selected_slot)])
            controls=devices.public(state) if state else []
            if not state or state.get('state')=='unavailable':
                info['preview_problem']='设备不可用'
            elif state.get('state')=='unknown':
                info['preview_problem']='设备状态未知'
            info['preview']=json.dumps([dict(label=c['label'],value=c.get('value'),unit=c.get('unit'),
                source_entity=state['entity_id']) for c in controls if c.get('supported') or c.get('value') is not None],ensure_ascii=False)
        extra=self._draft.get('extra_'+str(self._selected_slot))
        if extra:
            base=json.loads(info.get('preview','[]'))
            if not mapping:
                chosen=editor.native_keys(self._draft,self._selected_slot)
                if chosen is not None:
                    base=[dict(key=c['key'],label=c['label'],value=c.get('value'),unit=c.get('unit'),source_entity=state['entity_id'])
                          for c in controls if c['key'] in chosen]
            aliases=self._draft.get('labels_'+str(self._selected_slot),{})
            info['preview']=json.dumps(editor.ordered(base+editor.preview(self.hass,extra),extra,aliases),ensure_ascii=False)
        return self.async_show_menu(step_id='device',menu_options=options,description_placeholders=info)
    async def async_step_add(self,user_input=None):
        self._origin=None
        return await self._source_form('add',user_input)
    async def async_step_edit_device(self,user_input=None):
        self._origin=self._selected_slot
        return await self._source_form('edit_device',user_input)
    def _identity_fields(self,current_slot=None,name=''):
        if current_slot and not name:
            name=self._draft.get('custom_'+str(current_slot),{}).get('name','')
        free=[i for i in range(1,7) if i not in self._slots() or i==current_slot]
        fields={vol.Required('slot',default=str(current_slot or free[0])):select([{'value':str(i),'label':'按键 '+str(i)} for i in free]),
                vol.Required('name',description={'suggested_value':name} if name else {}):vol.All(str,vol.Length(min=1,max=32))}
        suffix=str(current_slot)
        icon=normalized(self._draft.get('icon_'+suffix))
        if icon=='default':
            icon=inferred_icon(self._draft.get('device_'+suffix,''),self._draft.get('custom_'+suffix,{})) if current_slot else 'climate'
        fields[vol.Required('icon',default=icon)]=select([{'value':k,'label':v} for k,v in ICONS.items() if k!='default'])
        return fields
    def _validate_identity(self,data,current_slot):
        raw=data.get('slot')
        if isinstance(raw,bool):raise ValueError('slot')
        slot=int(raw)
        if str(slot)!=str(raw) or not 1<=slot<=6 or slot in self._slots() and slot!=current_slot:raise ValueError('occupied')
        name=data.get('name','')
        if not isinstance(name,str) or not 1<=len(name.strip())<=32:raise ValueError('name')
        return slot,name.strip()
    async def _source_form(self,step,user_input):
        errors={};origin=self._origin;existing=self._draft.get('custom_'+str(origin),{}) if origin else {}
        kind=existing.get('kind','standard');current_entity=self._draft.get('device_'+str(origin),'') if origin else ''
        old_icon=normalized(self._draft.get('icon_'+str(origin)))
        if origin and old_icon=='default':old_icon=inferred_icon(current_entity,existing)
        scope_info=self._scope_info(self._draft,origin)
        if user_input is not None and '_scope' in user_input:scope_info={'device_scope':user_input['_scope']}
        if user_input is not None:
            try:
                slot,name=self._validate_identity(user_input,origin);kind=user_input.get('kind','standard');entity=user_input.get('entity','')
                icon=normalized(user_input.get('icon',old_icon))
                if kind=='combined':
                    if icon not in ICONS or icon=='default':raise ValueError('icon')
                    kind=icon if icon in ('climate','light') else 'custom'
                    if existing.get('kind')=='custom' and icon==old_icon:
                        kind='custom'
                if kind not in ('standard','climate','light','custom'):raise ValueError('kind')
                if kind=='standard':
                    if not custom.entity_id(entity,devices.DOMAINS):raise ValueError('entity')
                    if any(self._draft.get('device_'+str(i))==entity for i in self._slots() if i!=origin):raise ValueError('duplicate entity')
                self._values=deepcopy(self._draft);self._pending_slot=slot
                self._clear_slot(self._values,slot)
                # Different device types share the 'custom' storage kind. Reuse
                # actions only for the same composite type or the same standard source.
                compatible=bool(origin and kind==existing.get('kind','standard') and
                                (entity==current_entity if kind=='standard' else icon==old_icon))
                if 'device_scope' in scope_info and ('_scope' in user_input or compatible):
                    self._values['scope_'+str(slot)]=scope_info['device_scope']
                if compatible:
                    if self._draft.get('extra_'+str(origin)):
                        self._values['extra_'+str(slot)]=deepcopy(self._draft['extra_'+str(origin)])
                    self._values['labels_'+str(slot)]=deepcopy(self._draft.get('labels_'+str(origin),{}))
                self._values['icon_'+str(slot)]=icon
                if name:self._values['alias_'+str(slot)]=name
                if kind=='standard':
                    self._values['device_'+str(slot)]=entity
                    if entity==current_entity and self._draft.get('remote_'+str(origin)):
                        self._values['remote_'+str(slot)]=deepcopy(self._draft['remote_'+str(origin)])
                    if entity==current_entity and self._draft.get('media_'+str(origin)):
                        self._values['media_'+str(slot)]=deepcopy(self._draft['media_'+str(origin)])
                    if user_input.get('_next') and (step=='add' or entity!=current_entity):
                        return await self.async_step_standard()
                    # An already open panel from before the split can still submit its tags.
                    if '_editor' in user_input:self._apply_standard(user_input['_editor'])
                    elif step=='edit_device' and entity!=current_entity and self._save_stay_requested:
                        # Start a fresh editor without importing labels from the old source.
                        self._apply_standard(dict(base=[],items=[],names={},order=[]))
                    return await self._mapping_done()
                if compatible and self._draft.get('remote_'+str(origin)):
                    self._values['remote_'+str(slot)]=deepcopy(self._draft['remote_'+str(origin)])
                if getattr(self,'_save_stay_requested',False) and compatible:
                    self._values['custom_'+str(slot)]=dict(deepcopy(existing),name=name)
                    return await self._mapping_done()
                self._current={'custom_'+str(slot):deepcopy(existing) if compatible else {}}
                self._todo=[(slot,kind)]
                return await self.async_step_mapping()
            except (ValueError,TypeError,KeyError) as exc:errors['base']=editor_error(exc,'invalid_device')
        free=[i for i in range(1,7) if i not in self._slots() or i==origin]
        if not free:return await self.async_step_devices()
        fields=self._identity_fields(origin,self._draft.get('alias_'+str(origin),'') if origin else '')
        fields[vol.Required('kind',default='standard' if kind=='standard' else 'combined')]=select([
            {'value':'standard','label':'标准设备'},{'value':'combined','label':'组合设备'}])
        optional_entity(fields,'entity',devices.DOMAINS,{'entity':current_entity})
        return self.async_show_form(step_id=step,data_schema=vol.Schema(fields),errors=errors,
            description_placeholders={'attributes':attribute_keys(),'original_entity':current_entity,'original_icon':old_icon,**scope_info})
    async def async_step_identity(self,user_input=None):
        origin=self._selected_slot;errors={}
        if user_input is not None:
            try:
                slot,name=self._validate_identity(user_input,origin);values=deepcopy(self._draft)
                old={p:values.get(p+str(origin)) for p in ('device_','custom_','remote_','media_','icon_','labels_','extra_','scope_')}
                self._clear_slot(values,origin)
                for prefix,value in old.items():
                    if value is not None:values[prefix+str(slot)]=value
                values['alias_'+str(slot)]=name
                if old['custom_']:values['custom_'+str(slot)]['name']=name
                values['icon_'+str(slot)]=normalized(user_input.get('icon',old.get('icon_','default')))
                self._draft=values;return await self.async_step_devices()
            except (ValueError,TypeError,KeyError):errors['base']='invalid_device'
        return self.async_show_form(step_id='identity',data_schema=vol.Schema(self._identity_fields(origin,self._draft.get('alias_'+str(origin),''))),errors=errors)
    async def async_step_configure(self,user_input=None):
        slot=self._selected_slot;mapping=self._draft.get('custom_'+str(slot))
        self._origin=slot;self._pending_slot=slot;self._values=deepcopy(self._draft)
        if not mapping:
            if self._values.get('device_'+str(slot)):return await self.async_step_standard()
            return await self.async_step_device()
        self._current=deepcopy(self._draft);self._todo=[(slot,mapping['kind'])]
        return await self.async_step_mapping()

    def _apply_standard(self,data):
        slot=self._pending_slot;suffix=str(slot)
        extra=editor.build(self.hass,data,'附加项','custom',.15,kind='standard',
                           entity=self._values['device_'+suffix],previous=self._values.get('extra_'+suffix),
                           aliases=self._values.get('labels_'+suffix))
        if extra:extra['editor']['icon']=self._values.get('icon_'+suffix,'default')
        editor.assign(self._values,slot,extra)

    async def async_step_standard(self,user_input=None):
        errors={}
        new_standard=self._draft.get('device_'+str(self._origin))!=self._values['device_'+str(self._pending_slot)]
        if user_input is not None:
            try:
                if new_standard and '_editor' in user_input:
                    user_input['_editor'].setdefault('base',[])
                if '_editor' in user_input:self._apply_standard(user_input['_editor'])
                return await self._mapping_done()
            except (ValueError,TypeError,KeyError) as exc:errors['base']=editor_error(exc,'invalid_mapping')
        return self.async_show_form(step_id='standard',data_schema=vol.Schema({}),errors=errors,
            description_placeholders={'attributes':attribute_keys(),
                'editor':editor.describe(self._values,self._pending_slot,'standard',(user_input or {}).get('_editor'),new_standard=new_standard)})

    async def _mapping_done(self):
        if not getattr(self,'_manager',False):
            return self.async_create_entry(title=self._values['name'] if isinstance(self,KeyboardConfigFlow) else '',data=self._values)
        if self._origin and self._origin!=self._pending_slot:self._clear_slot(self._values,self._origin)
        self._draft=deepcopy(self._values)
        return await self.async_step_devices()
    async def async_step_remote(self,user_input=None):
        slot=self._selected_slot;current=remote_state.settings(self._draft,slot,'climate');errors={}
        if user_input is not None:
            try:
                values=remote_state.validate(dict(user_input,epoch=current['epoch']+(1 if user_input.get('calibrate') else 0)))
                self._draft['remote_'+str(slot)]=values;return await self.async_step_device()
            except (ValueError,TypeError,KeyError):errors['base']='invalid_remote'
        fields={vol.Required('enabled',default=current['enabled']):bool,
                vol.Required('initial_power',default=current['initial_power']):select([{'value':'unknown','label':'尚未设定'},{'value':'on','label':'开启'},{'value':'off','label':'关闭'}])}
        for key in ('temperature_min','temperature_max','temperature_step','initial_temperature'):
            fields[vol.Required(key,default=current[key])]=vol.Coerce(float)
        for key in ('mode_choices','initial_mode','fan_choices','initial_fan'):fields[vol.Required(key,default=current[key])]=str
        fields[vol.Optional('calibrate',default=False)]=bool
        return self.async_show_form(step_id='remote',data_schema=vol.Schema(fields),errors=errors)

    async def async_step_media(self,user_input=None):
        slot=self._selected_slot;current=self._draft.get('media_'+str(slot),{});errors={}
        if not self._draft.get('device_'+str(slot),'').startswith('media_player.'):return await self.async_step_device()
        if user_input is not None:
            try:
                self._draft['media_'+str(slot)]=media_actions.validate(user_input)
                return await self.async_step_device()
            except (ValueError,TypeError):errors['base']='invalid_mapping'
        fields={}
        for key in media_actions.FIELDS:optional_entity(fields,key,media_actions.DOMAINS,current)
        return self.async_show_form(step_id='media',data_schema=vol.Schema(fields),errors=errors)

    async def async_step_remove(self,user_input=None):
        if user_input is not None and user_input.get('confirm') is True:
            self._clear_slot(self._draft,self._selected_slot)
            return await self.async_step_devices()
        errors={'base':'confirm_removal'} if user_input is not None else {}
        return self.async_show_form(step_id='remove',errors=errors,
            data_schema=vol.Schema({vol.Required('confirm',default=False):bool}),
            description_placeholders={'device':self._slot_name(self._selected_slot)})
    async def async_step_finish(self,user_input=None):
        return self.async_create_entry(title=self._draft['name'] if isinstance(self,KeyboardConfigFlow) else '',data=merge(self.config_entry,getattr(self,'_keyboard',None),self._draft) if isinstance(self,KeyboardOptionsFlow) else deepcopy(self._draft))

class KeyboardConfigFlow(DeviceManager,MappingFlow,config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1
    async def async_step_user(self,user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason='single_instance_allowed')
        errors={}
        if user_input is not None:
            # Accept already-open forms submitted by older plugin versions.
            if any(k.startswith(('device_','kind_')) for k in user_input):
                try:
                    self._manager=False;return await self.begin(user_input,{})
                except (ValueError,TypeError):errors['base']='invalid_devices'
        if errors:
            return self.async_show_form(step_id='user',data_schema=vol.Schema({}),errors=errors)
        self._start_manager({'name':'DialtaroKeyX1'})
        return await self.async_step_devices()
    @staticmethod
    @callback
    def async_get_options_flow(config_entry):return KeyboardOptionsFlow()

class KeyboardOptionsFlow(DeviceManager,MappingFlow,config_entries.OptionsFlow):
    async def async_step_init(self,user_input=None):
        from . import active_entry
        primary = active_entry(self.hass)
        if primary is None or primary.entry_id != self.config_entry.entry_id:
            return self.async_abort(reason='inactive_entry')
        current=layout(self.config_entry)
        if user_input is not None:
            try:
                self._manager=False;return await self.begin(user_input,current)
            except (ValueError,TypeError):pass
        self._start_manager(current)
        return await self.async_step_devices()

def _keyboard_step(index):
    async def step(self,user_input=None):
        choices=getattr(self,'_keyboard_choices',[])
        if index>=len(choices):return await self.async_step_devices()
        serial=choices[index]
        panel=self.hass.data[DOMAIN]['entries'][self.config_entry.entry_id]
        if serial and serial not in panel['secure_links'].links:return await self.async_step_devices()
        self._keyboard=serial
        self._start_manager(layout(self.config_entry,serial))
        return await self.async_step_devices()
    return step
for i in range(17):
    setattr(KeyboardOptionsFlow,'async_step_keyboard_'+str(i),_keyboard_step(i))

def _slot_step(slot):
    async def step(self,user_input=None):
        if slot not in self._slots():return await self.async_step_devices()
        self._selected_slot=slot;return await self.async_step_device()
    return step
for _slot in range(1,7):
    setattr(DeviceManager,'async_step_slot_'+str(_slot),_slot_step(_slot))

for _class in (MappingFlow,DeviceManager,KeyboardConfigFlow,KeyboardOptionsFlow):
    for _name,_method in list(_class.__dict__.items()):
        if _name.startswith('async_step_'):setattr(_class,_name,navigable(_method))
