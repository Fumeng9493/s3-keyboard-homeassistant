"""Back navigation within HA's standard dialog, preserving the draft."""
from copy import deepcopy
from .profiles import layout, merge
from functools import wraps
import json
from . import editor
import voluptuous as vol
from homeassistant.helpers import selector

class NavigationSchema(vol.Schema):
    def __init__(self,forward,inputs=None,clear_missing=False,*,step=None):
        self.step=step
        self.forward=forward;inputs=inputs or {}
        fields={vol.Optional('_nav',default='continue'):selector.SelectSelector(selector.SelectSelectorConfig(options=[{'value':'continue','label':'继续 / 保存本页'},{'value':'back','label':'← 返回上一级'},{'value':'devices','label':'← 返回设备列表'}],mode='dropdown'))}
        for marker,validator in forward.schema.items():
            key=marker.schema if isinstance(marker,vol.Marker) else marker
            # The device name belongs to the first step. The forward schema
            # supplies its default to the underlying mapping validators.
            if key=='name' and step in ('mapping','custom'):continue
            description=getattr(marker,'description',None)
            default=inputs[key] if key in inputs else getattr(marker,'default',vol.UNDEFINED)
            if key in inputs:description=dict(description or {},suggested_value=inputs[key])
            elif clear_missing and isinstance(marker,vol.Optional) and description:
                description=dict(description);description.pop('suggested_value',None)
            fields[vol.Optional(key,default=default,description=description)]=validator
        super().__init__(fields)
    def __call__(self,data):
        if isinstance(data,dict) and data.get('_nav') in ('back','devices'):return {'_nav':data['_nav']}
        values=dict(data);values.pop('_nav',None);stay=values.pop('_save_stay',False)
        preview=values.pop('_preview',False)
        advance=values.pop('_next',False)
        payload=values.pop('_editor',None)
        result=self.forward(values)
        fields=self.forward.schema
        if self.step in ('add','edit_device') and advance is True and not stay:result['_next']=True
        if payload is not None and (self.step=='standard' or 'state_entity' in fields or 'count' in fields or ('slot' in fields and 'kind' in fields)):
            try:editor.check_format(payload)
            except (ValueError,TypeError) as exc:raise vol.Invalid('invalid editor') from exc
            result['_editor']=payload
        if preview is True and ('state_entity' in fields or ('count' in fields and payload is not None)):
            result['_preview']=True
        if stay:result['_save_stay']=True
        return result

class NavigationMixin:
    _context_attributes=('_values','_current','_todo','_custom','_count','_editing','_features','_origin','_pending_slot','_selected_slot')
    def _nav_state(self):return {key:deepcopy(getattr(self,key)) for key in self._context_attributes if hasattr(self,key)}
    def _nav_record(self,result):
        if not getattr(self,'_manager',False):return result
        history=getattr(self,'_nav_history',[])
        identity=(result.get('step_id'),tuple(sorted((k,v) for k,v in (result.get('description_placeholders') or {}).items() if k not in ('preview','editor'))))
        frame=dict(result=result,state=self._nav_state(),identity=identity,inputs={})
        if result.get('step_id')=='devices':history=[frame]
        elif result.get('step_id')=='device':
            history=history[:1]+[frame]
        elif history and history[-1]['identity']==identity:
            frame['inputs']=history[-1]['inputs'];history[-1]=frame
        else:history.append(frame)
        self._nav_history=history
        return result
    def async_show_form(self,**kwargs):
        if getattr(self,'_manager',False):kwargs['data_schema']=NavigationSchema(kwargs['data_schema'],step=kwargs['step_id'])
        return self._nav_record(super().async_show_form(**kwargs))
    def async_show_menu(self,**kwargs):return self._nav_record(super().async_show_menu(**kwargs))
    async def _navigate_back(self,target):
        if target=='devices':return await self.async_step_devices()
        history=getattr(self,'_nav_history',[])
        if len(history)<2:return await self.async_step_devices()
        history.pop();frame=history[-1]
        for key in self._context_attributes:
            if key in frame['state']:setattr(self,key,deepcopy(frame['state'][key]))
            elif hasattr(self,key):delattr(self,key)
        result=dict(frame['result']);result['errors']={}
        if result['step_id']=='devices':return await self.async_step_devices()
        if result['step_id']=='device':return await self.async_step_device()
        schema=result.get('data_schema')
        if isinstance(schema,NavigationSchema):result['data_schema']=NavigationSchema(schema.forward,frame['inputs'],clear_missing=frame.get('clear_missing',False),step=result['step_id'])
        return result

def navigable(method):
    @wraps(method)
    async def wrapped(self,user_input=None):
        if isinstance(user_input,dict) and user_input.get('_nav') in ('back','devices'):
            return await self._navigate_back(user_input['_nav'])
        stay=isinstance(user_input,dict) and user_input.get('_save_stay') is True
        if stay:user_input={k:v for k,v in user_input.items() if k!='_save_stay'}
        history=getattr(self,'_nav_history',[])
        previous=list(history);context=self._nav_state();draft=deepcopy(getattr(self,'_draft',{}))
        self._save_stay_requested=stay
        if history and user_input is not None:history[-1]['inputs']=deepcopy(user_input)
        result=await method(self,user_input)
        # A different composite type needs its own controls before it can replace the old device.
        if stay and method.__name__=='async_step_edit_device' and result.get('step_id') in ('mapping','custom'):
            return result
        # Commit complete edits without ending the flow or navigating away.
        # Incomplete multi-step creation requires an explicit Next action.
        if stay and previous and result.get('step_id') in ('devices','device') and not result.get('errors') and previous[-1]['result'].get('type')=='form':
            self.hass.config_entries.async_update_entry(self.config_entry,options=merge(self.config_entry,getattr(self,"_keyboard",None),self._draft))
            # Removal already built the updated list. Never keep a live form for a deleted slot.
            if previous[-1]['result']['step_id']=='remove':
                return dict(result,saved=True)
            for key,value in context.items():setattr(self,key,deepcopy(value))
            self._values=deepcopy(self._draft);self._current=deepcopy(self._draft)
            step=previous[-1]['result']['step_id']
            slot=int(user_input['slot']) if step in ('identity','add','edit_device') else getattr(self,'_pending_slot',None) if step in ('standard','mapping','custom','control','feature') else None
            if slot:
                self._selected_slot=slot;self._origin=slot
                for frame in previous:
                    if '_selected_slot' in frame['state']:frame['state']['_selected_slot']=slot
                    if frame['result'].get('step_id') in ('add','edit_device'):
                        info=dict(frame['result'].get('description_placeholders',{}))
                        info['original_entity']=self._draft.get('device_'+str(slot),'')
                        frame['result']=dict(frame['result'],step_id='edit_device',description_placeholders=info)
                        frame['state']['_origin']=slot;frame['state']['_selected_slot']=slot
            self._nav_history=previous
            page=dict(previous[-1]['result']);page['errors']={};page['saved']=True
            if slot and 'editor' in page.get('description_placeholders',{}):
                info=page['description_placeholders']=dict(page['description_placeholders'])
                info['editor']=editor.describe(self._draft,slot,json.loads(info['editor'])['kind'])
            if 'preview' in page.get('description_placeholders',{}):
                page['description_placeholders']=dict(page['description_placeholders'])
                page['description_placeholders'].pop('preview')
            schema=page['data_schema'];page['data_schema']=NavigationSchema(schema.forward,user_input,clear_missing=True,step=page['step_id'])
            previous[-1]['result']=page;previous[-1]['inputs']=deepcopy(user_input);previous[-1]['clear_missing']=True
            return page
        if stay and previous and not result.get('errors') and previous[-1]['result'].get('type')=='form':
            # An incomplete wizard must never be disguised as a save/navigation.
            self._draft=draft
            for key in self._context_attributes:
                if key in context:setattr(self,key,deepcopy(context[key]))
                elif hasattr(self,key):delattr(self,key)
            self._nav_history=previous
            page=dict(previous[-1]['result']);page.pop('saved',None);page['errors']={'base':'configuration_incomplete'}
            schema=page['data_schema'];page['data_schema']=NavigationSchema(schema.forward,user_input,clear_missing=True,step=page['step_id'])
            previous[-1]['result']=page
            return page
        return result
    return wrapped
