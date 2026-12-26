"""Data shared by the sidebar editor and the native HA options flow."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from . import custom, devices, templates, composite
from .icons import ICONS, inferred_icon
from .remote_commands import command_name


MAX_LABEL_LENGTH = 5


def check_label(label, previous=None):
    # Keep existing labels readable without allowing new oversized names.
    if (not isinstance(label,str) or not label.isprintable() or not label.strip()
            or len(label.strip().encode())>30 or len(label.strip())>10
            or (len(label.strip())>MAX_LABEL_LENGTH and label.strip()!=previous)):
        raise ValueError('invalid_label')


def legacy_labels(config, aliases):
    labels = {c['key']: c['label'] for c in config.get('controls',[]) if c.get('key')}
    labels.update(aliases or {})
    return {key:value for key,value in labels.items() if len(value)>MAX_LABEL_LENGTH}


def feature_list(hass, entity):
    """Only expose control metadata. Don't pass all attributes to the client."""
    state = custom.snapshot(hass, entity)
    if not state:
        return []
    keep = ('key', 'label', 'kind', 'supported', 'can_up', 'can_down', 'step', 'unit')
    return [{k: item[k] for k in keep if k in item} for item in devices.public(state)]


def editor_state(config, aliases):
    result = deepcopy(config.get('editor', {}))
    result.pop('icon',None)
    items = result['items'] = [custom.action_fields(deepcopy(c)) for c in config.get('controls', [])]
    for item in items:
        if aliases.get(item.get('key')):
            item['label'] = aliases[item['key']]
    return result


def describe(values, slot, kind, raw=None, *, new_standard=False):
    suffix = str(slot)
    icon = values.get('icon_' + suffix, 'default')
    config = values.get(('custom_' if kind=='custom' else 'extra_') + suffix, {})
    if icon not in ICONS or icon == 'default':
        icon = inferred_icon(values.get('device_'+suffix, ''), values.get('custom_'+suffix, {}))
    info = dict(kind=kind, icon=icon, domains=devices.DOMAINS, actions=custom.TRIGGERS,
                titles=ICONS, primary_domains=templates.domains(icon), catalog=templates.catalog(icon),
                data=editor_state(config, values.get('labels_'+suffix, {})))
    info['legacy_labels']=legacy_labels(config,values.get('labels_'+suffix))
    info['steps']={domain:sorted(keys) for domain,keys in custom.STEP_FEATURES.items()}
    if kind!='custom':
        info['aliases']=values.get('labels_'+suffix,{})
    if kind=='standard':
        info['entity']=values.get('device_'+suffix,'')
        if new_standard:info['data']['base']=[]
    if kind in composite.CARD_LABELS:
        mapping=values.get('custom_'+suffix,{})
        info['cards']=composite.CARD_LABELS[kind]
        # Old mappings exposed every role. Only a new mapping starts empty.
        info['data']['base']=list(mapping.get('cards',info['cards'] if mapping else []))
    if raw is not None:
        info['data']=raw
    return json.dumps(info, ensure_ascii=False, separators=(',',':'))


def check_format(data):
    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
        raise ValueError('invalid_editor')
    if len(data['items'])>8 or not all(isinstance(item,dict) for item in data['items']):
        raise ValueError('control_limit')
    if len(json.dumps(data, ensure_ascii=False).encode()) > 32768:
        raise ValueError('invalid_editor')


def tag_layout(data, legacy):
    """Keep native command keys stable while interleaving them with custom tags."""
    base, order, names = data.get('base'), data.get('order'), data.get('names')
    if not isinstance(base,list) or not all(isinstance(k,str) for k in base):
        raise ValueError('invalid_base')
    expected = base + ['x'+str(i+1) for i in range(len(data['items']))]
    if (not isinstance(order,list) or not all(isinstance(k,str) for k in order)
            or len(set(order))!=len(order) or sorted(order)!=sorted(expected)
            or not isinstance(names,dict) or set(names)!=set(base)):
        raise ValueError('invalid_base')
    for key,label in names.items():
        check_label(label,legacy.get(key))
    return dict(order=list(order), names={k:v.strip() for k,v in names.items()})


def native_keys(values, slot):
    """None uses native capabilities. Keep an empty tag editor independent of runtime."""
    suffix = str(slot)
    extra = values.get('extra_' + suffix) or {}
    keys = extra.get('editor', {}).get('base')
    if (keys == [] and extra.get('controls') == [] and not values.get('custom_' + suffix)
            and custom.entity_id(values.get('device_' + suffix), devices.DOMAINS)):
        return None
    return keys


def select_native(values, slot, controls):
    """Keep explicit layouts in order. Automatic layouts need real actions or readings."""
    keys = native_keys(values, slot)
    if keys is not None:
        by_key = {c['key']: c for c in controls}
        return [by_key[key] for key in keys if key in by_key]
    if values.get('custom_' + str(slot)):
        return controls
    return [c for c in controls if c.get('supported') or c.get('value') is not None]


def display_names(values, slot, controls):
    aliases = values.get('labels_' + str(slot), {})
    tv = values.get('icon_' + str(slot)) == 'tv'
    for control in controls:
        key = control.get('key')
        if tv and key == 'track':
            control.update(label='选集',up_label='上一集',down_label='下一集',custom_label=True)
        if tv and key == 'source':
            control.update(label='信号源',custom_label=True)
        if aliases.get(key):
            control.update(label=aliases[key],custom_label=True)


def ordered(controls, extra, aliases=None):
    settings=(extra or {}).get('editor',{})
    order=settings.get('order',settings.get('base',[]))
    positions={key:i for i,key in enumerate(order)}
    names=settings.get('names',{}) if aliases is None else aliases
    for item in controls:
        if item.get('key') in names:
            item.update(label=names[item['key']],custom_label=True)
    return sorted(controls,key=lambda c:positions.get(c.get('key'),len(order)))


def build(hass, data, name, category, interval, *, kind='custom', entity='', previous=None, aliases=None):
    check_format(data)
    items = data['items']
    extra = kind!='custom'
    if kind in composite.CARD_LABELS and 'base' in data:
        composite.selected_cards(kind,data['base'])
    legacy = legacy_labels(previous or {},aliases)
    settings = tag_layout(data,legacy) if extra and ('order' in data or 'names' in data) else {}
    if not items:
        if kind=='standard':
            # Preserve [] for the editor. Resolve native capabilities at read time.
            if 'base' not in data:return None
        else:
            if not extra or data.get('base')==[]:raise ValueError('missing_tag')
            if not settings:return None
    if kind=='standard':
        available = {f['key'] for f in feature_list(hass,entity)}
        known = available | set((previous or {}).get('editor',{}).get('base',[]))
        base = data.get('base')
        if not isinstance(base,list) or not all(isinstance(k,str) and k in known for k in base) or len(set(base))!=len(base):
            raise ValueError('invalid_base')
        settings['base'] = base
        reserved = len(base)
    else:
        # Older panels submit no base selection and still use every role.
        reserved = len(data.get('base', composite.CARD_LABELS[kind])) if kind in composite.CARD_LABELS else 0
    if len(items)+reserved>8:
        raise ValueError('control_limit')
    for key, domains in (('primary',devices.DOMAINS), ('remote',['remote'])):
        if data.get(key):
            if not custom.entity_id(data[key],domains):
                raise ValueError('invalid_device')
            settings[key] = data[key]
    if data.get('remote_device'):
        settings['remote_device'] = command_name(data['remote_device'])
    for item in items:
        label=item.get('label')
        # A saved custom tag can move, but cannot be duplicated to bypass the limit.
        key=item.get('key')
        prefix='x' if extra else 'c'
        old=legacy.pop(key,None) if isinstance(key,str) and re.fullmatch(prefix+'[1-8]',key) else None
        check_label(label,old)
        if item.get('mode')=='entity':
            source=item.get('entity')
            if not custom.entity_id(source,devices.DOMAINS):
                raise ValueError('invalid_mapping')
            features=feature_list(hass,source)
            old=any((c.get('entity'),c.get('feature'))==(source,item.get('feature'))
                    for c in (previous or {}).get('controls',[]))
            if not old and not any(c['key']==item.get('feature') and c['supported'] for c in features):
                raise ValueError('invalid_feature')
    if not items:
        return dict(kind='custom',name=name,category=category,controls=[],editor=settings)
    result=custom.validate(dict(kind='custom', name=name, category=category, pulse_interval=interval,
                                controls=items), key_prefix='x' if extra else 'c')
    result['editor']=settings
    return result


def assign(values, slot, config, *, extra=True):
    suffix=str(slot)
    key=('extra_' if extra else 'custom_')+suffix
    if config is not None:
        values[key]=config
    else:
        values.pop(key,None)
    # The editor imports Studio aliases before editing. Keeping old index-based
    # aliases after deletion/reorder would put a previous label on another action.
    if extra and config and 'names' in config.get('editor',{}):
        # Use the same label store as the keyboard and desktop rename action.
        values['labels_'+suffix]=config['editor'].pop('names')
    aliases=values.get('labels_'+suffix,{})
    prefix='x' if extra else 'c'
    for identifier in list(aliases):
        if re.fullmatch(prefix+'[1-8]',identifier):
            del aliases[identifier]


def preview(hass, config):
    if not config:
        return []
    return [dict(key=c['key'],label=c['label'],value=c.get('value'),unit=c.get('unit'),
                 source_entity=item.get('feedback') or item.get('entity') or '')
            for c,item in zip(custom.controls(hass,config),config['controls'])]
