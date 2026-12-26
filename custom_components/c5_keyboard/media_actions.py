"""Explicit media action fallbacks; never guess another device's buttons."""
import re
from . import devices
from .composite import trigger
FIELDS=('play','pause','next','previous')
DOMAINS=['button','input_button','script','scene']
def validate(values):
 if not isinstance(values,dict):raise ValueError('media actions')
 result={}
 for key in FIELDS:
  entity=values.get(key)
  if entity:
   if not isinstance(entity,str) or not re.fullmatch(r'(button|input_button|script|scene)\.[a-z0-9_]+',entity):raise ValueError('media action')
   result[key]=entity
 return result

def entities(values):return set(validate(values).values())
def available(hass, entity):
 if hass is None:return True
 state=hass.states.get(entity)
 return state is not None and state.as_dict().get('state')!='unavailable'

def controls(snapshot,values,hass=None):
 values=validate(values);result=devices.public(snapshot)
 if not snapshot['entity_id'].startswith('media_player.') or snapshot['state'] in ('unknown','unavailable'):
  return result
 for c in result:
  pair=('play','pause') if c['key']=='playback' else ('previous','next') if c['key']=='track' else None
  if pair:
   for direction,key in zip(('up','down'),pair):
    if values.get(key):c['can_'+direction]=available(hass,values[key])
   c['supported']=bool(c.get('can_up') or c.get('can_down'))
   if not c['supported']:c['unsupported_reason']='此实体未提供该功能，可在影音播放动作中绑定按钮或脚本'
 return result

def plan(snapshot,key,body,values,pending=None,hass=None):
 values=validate(values);delta=body.get('delta')
 pair=('play','pause') if key=='playback' else ('previous','next') if key=='track' else None
 if pair and delta is not None:
  if 'value' in body or type(delta) is not int or not delta or abs(delta)>20:raise ValueError('delta')
  entity=values.get(pair[0 if delta>0 else 1])
  if entity:
   if (not snapshot['entity_id'].startswith('media_player.') or snapshot['state'] in ('unknown','unavailable')
       or not available(hass,entity)):raise ValueError('unavailable')
   return [trigger(entity)],None
 return devices.plan(snapshot,key,body,pending)
