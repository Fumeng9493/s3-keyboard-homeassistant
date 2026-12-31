"""HA composite controls. Feedback and actions can be separate entities."""
import re

from .labels import label as display_label
from .remote_commands import command_name, send_command

TRIGGER = ['button', 'input_button', 'script', 'scene', 'remote']
NUMBERS = ['number', 'input_number']
SELECTS = ['select', 'input_select']
SOURCES = ['sensor', 'remote']
FIELDS = {
    'power_on': TRIGGER + ['switch', 'input_boolean'],
    'power_off': TRIGGER + ['switch', 'input_boolean'],
    'power_state': SOURCES + ['switch', 'input_boolean', 'binary_sensor', 'climate', 'light'] + SELECTS + NUMBERS,
    'state_entity': ['climate', 'light'] + SOURCES,
    'mode_state': SOURCES + ['climate'] + SELECTS + NUMBERS,
    'fan_state': SOURCES + ['climate', 'fan'] + SELECTS + NUMBERS,
    'mode_select': SELECTS, 'mode_up': TRIGGER, 'mode_down': TRIGGER,
    'fan_select': SELECTS, 'fan_up': TRIGGER, 'fan_down': TRIGGER,
    'temperature_value': NUMBERS + SELECTS,
    'temperature_state': SOURCES + NUMBERS + SELECTS + ['climate'],
    'temperature_up': TRIGGER, 'temperature_down': TRIGGER,
    'brightness_value': NUMBERS, 'brightness_state': SOURCES + NUMBERS + ['light'],
    'brightness_up': TRIGGER, 'brightness_down': TRIGGER,
    'color_temperature_value': NUMBERS, 'color_temperature_state': SOURCES + NUMBERS + ['light'],
    'color_temperature_up': TRIGGER, 'color_temperature_down': TRIGGER,
}

# Only read top-level scalar device properties. MIoT may prefix a property with
# the service name and use dashes or camelCase instead of HA's snake_case.
PROPERTIES = {
    'power': ('power_state', 'power_switch', 'is_on', 'switch_status', 'on', 'power', 'switch', '电源', '开关'),
    'temperature': ('target_temperature', 'target_temp', 'set_temperature', 'set_temp', 'setpoint',
                    'temperature_setpoint', 'temperature_setting', '目标温度', '设定温度', '设置温度', 'temperature', '温度'),
    'mode': ('hvac_mode', 'ac_mode', 'operation_mode', 'work_mode', 'mode', '运行模式', '模式'),
    'fan': ('fan_mode', 'fan_level', 'fan_speed', 'wind_speed', 'wind_level', 'speed_level',
            'air_volume', 'fan_percentage', 'percentage', '风速', '风量'),
    'brightness': ('brightness_pct', 'brightness_percent', 'brightness', '亮度'),
    'color_temperature': ('color_temp_kelvin', 'color_temperature_kelvin', 'color_temperature', 'color_temp', '色温'),
}
OTHER_PROPERTIES = {
    'media_channel', 'media_position', 'media_duration', 'media_title', 'channel', 'channel_number',
    'current_temperature', 'current_temp', 'room_temperature', 'indoor_temperature', 'humidity',
    'current_humidity', 'target_humidity', 'position', 'current_position', 'current_tilt_position',
    'volume_level', 'is_volume_muted', 'oscillating', 'preset_mode', 'source', 'hvac_action',
    'battery_level', 'battery', 'status', 'state', 'value', 'level', 'speed', 'direction', 'color_mode',
}
ALL_PROPERTIES = OTHER_PROPERTIES.union(*PROPERTIES.values())
ATTRIBUTE_FIELDS = {key + '_attribute' for key in PROPERTIES}
ACTION_FIELDS = {k for k in FIELDS if k in ('power_on', 'power_off') or k.endswith(('_up', '_down'))}


def _property(name):
    if not isinstance(name, str) or not re.fullmatch(r'[\w][\w.-]{0,95}', name) or '..' in name:
        return None
    if re.search(r'token|secret|password|credential|api[_-]?key|private|identity|serial|address|location|auth|密钥|密码', name, re.I):
        return None
    leaf = name.rsplit('.', 1)[-1]
    leaf = re.sub(r'(?<=[a-z])(?=[A-Z])', '_', leaf).lower().replace('-', '_')
    return re.sub(r'_\d+_\d+$', '', leaf)


def safe_attribute(name, role=None):
    keys = PROPERTIES.get(role, ALL_PROPERTIES)
    return _property(name) in keys


def safe_value(value):
    if type(value) is bool:
        return True
    if type(value) in (int, float):
        return -1e12 <= value <= 1e12
    return (isinstance(value, str) and 0 < len(value) <= 64 and value.isprintable()
            and value.strip().casefold() not in ('', 'unknown', 'unavailable', 'none', 'null')
            and not re.search(r'://|[\\/@]|[a-zA-Z0-9_-]{32,}', value))


CARD_LABELS = {
    'climate': {'power': '开关', 'mode': '模式', 'fan': '风速', 'temperature': '温度'},
    'light': {'power': '开关', 'brightness': '亮度', 'color_temperature': '色温'},
}


def selected_cards(kind, cards):
    if (not isinstance(cards, list) or
            not all(isinstance(key, str) and key in CARD_LABELS[kind] for key in cards) or
            len(cards) != len(set(cards))):
        raise ValueError('invalid_base')
    return list(cards)


def validate_mapping(config, *, preview=False, allow_empty=False):
    if not isinstance(config, dict) or config.get('kind') not in ('climate', 'light'):
        raise ValueError('kind')
    if not isinstance(config.get('name'), str) or not 1 <= len(config['name'].strip()) <= 48:
        raise ValueError('name')
    interval = config.get('pulse_interval', .15)
    if type(interval) not in (int, float) or not 0 <= interval <= .5:
        raise ValueError('interval')
    if 'cards' in config:
        # The checked roles are authoritative, including on a resubmitted old form.
        cards = selected_cards(config['kind'], config['cards'])
        if not cards and not allow_empty and not preview:
            raise ValueError('missing_tag')
        config = {k: v for k, v in config.items()
                  if k in ('name', 'kind', 'pulse_interval', 'cards')
                  or (cards and k in ('state_entity', 'remote_device'))
                  or any(k.startswith(role + '_') for role in cards)}
        if cards and (config.get('state_entity') or any(config.get(k + '_state') for k in cards)):
            allow_empty = True
    for key, domains in FIELDS.items():
        entity = config.get(key)
        if entity and (not isinstance(entity, str) or not re.fullmatch(r'(' + '|'.join(domains) + r')\.[a-z0-9_]+', entity)):
            raise ValueError('entity')
    for role in PROPERTIES:
        attr = config.get(role + '_attribute')
        if attr and not (safe_attribute(attr, role) and (config.get(role + '_state') or config.get('state_entity'))):
            raise ValueError('attribute')
    if not preview and not allow_empty and not any(config.get(k) for k in FIELDS if k != 'state_entity' and not k.endswith('_state')):
        raise ValueError('empty')
    result = {k: v for k, v in config.items() if k in ('name', 'kind', 'pulse_interval', 'cards')
              or ((k in FIELDS or k in ATTRIBUTE_FIELDS) and v)}
    for key in ACTION_FIELDS:
        if result.get(key, '').startswith('remote.') and not (preview and not config.get(key + '_command')):
            result[key + '_command'] = command_name(config.get(key + '_command'))
            if config.get('remote_device'):
                result['remote_device'] = command_name(config['remote_device'])
    return result


def entities(config):
    return {config[k] for k in FIELDS if config.get(k)}


def state(hass, config, key):
    entity = config.get(key)
    obj = hass.states.get(entity) if entity else None
    if obj is None:
        return None
    result = obj.as_dict()
    if entity.startswith('climate.'):
        units = getattr(getattr(hass, 'config', None), 'units', None)
        if units is not None:
            result = dict(result, attributes=dict(result.get('attributes', {}), temperature_unit=units.temperature_unit))
    return result


def usable(source):
    return source is not None and source.get('state') != 'unavailable'


def _domain(source):
    return (source or {}).get('entity_id', '').partition('.')[0]


def _attrs(source):
    return source.get('attributes', {}) if usable(source) else {}


def _properties(source, role, explicit=None):
    """Yield only unambiguous properties of the requested kind."""
    attrs = _attrs(source)
    if explicit:
        if safe_attribute(explicit, role) and safe_value(attrs.get(explicit)):
            yield _property(explicit), attrs[explicit]
        return
    found = {}
    for name, value in attrs.items():
        prop = _property(name)
        if prop in PROPERTIES[role] and safe_value(value):
            found.setdefault(prop, []).append(value)
    for prop in PROPERTIES[role]:
        if prop in found:
            if safe_value(attrs.get(prop)):
                yield prop, attrs[prop]
            elif len(found[prop]) == 1:
                yield prop, found[prop][0]


def numeric_attribute(value):
    if isinstance(value, str):
        try:
            value = float(value.replace(',', '.'))
        except ValueError:
            return None
    return value if type(value) in (int, float) and safe_value(value) else None


def _temperature(raw):
    if isinstance(raw, str):
        match = re.fullmatch(r'\s*(?:设定温度|目标温度|设置温度|温度)?\s*[:：]?\s*([+-]?\d+(?:[.,]\d+)?)\s*(?:°\s*[CF]?|℃|℉|度|摄氏度|[CF])?\s*', raw, re.I)
        if not match:
            return None
        raw = numeric_attribute(match[1])
    return raw if type(raw) in (int, float) and -100 <= raw <= 200 else None


def target_temperature(source, attribute=None, *, aggregate=False):
    if not usable(source):
        return None
    attrs = _attrs(source)
    domain = _domain(source)
    # A writable setpoint's own state is authoritative, even when unavailable.
    if not attribute and domain in NUMBERS + SELECTS:
        return _temperature(source.get('state'))
    if not attribute and domain == 'climate':
        value = _temperature(attrs.get('temperature'))
        if value is not None:
            return value
    for prop, raw in _properties(source, 'temperature', attribute):
        if not attribute and prop in ('temperature', '温度') and domain != 'climate':
            continue
        value = _temperature(raw)
        if value is not None:
            return value
    if attribute or aggregate or domain != 'sensor':
        return None
    name = f"{source.get('entity_id', '')} {attrs.get('friendly_name', '')}".lower()
    # A measured room temperature must never become the starting point for an IR delta.
    if re.search(r'(?:^|[. _-])(?:ambient|room|current|outdoor|indoor)[_ .-]*temp|室温|环境温度|室内温度|室外温度|当前温度', name):
        return None
    if attrs.get('state_class') == 'measurement' and not re.search(r'setpoint|target|set[_ .-]?temp|目标|设定|设置|红外', name):
        return None
    unit = attrs.get('unit_of_measurement')
    if unit and unit not in ('℃', '℉', '°C', '°F', '°', 'C', 'F', '度', '摄氏度'):
        return None
    return _temperature(source.get('state'))


def power_kind(config, up, down):
    """A single trigger is stateless. Distinct on/off services form a toggle."""
    a, b = config.get(up), config.get(down)
    if not (a or b):
        return 'toggle'  # Feedback-only card, still unsupported.
    if not a or not b:
        return 'action'
    if a != b or a.startswith(('switch.', 'input_boolean.')):
        return 'toggle'
    if a.startswith('remote.') and any(config.get(up + suffix) != config.get(down + suffix)
                                       for suffix in ('_command', '_remote_device')):
        return 'toggle'
    return 'action'


def power_value(value):
    if type(value) is bool:
        return value
    if type(value) in (int, float) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        value = value.strip().casefold()
        if value in ('on', 'true', '1', '1.0', 'open', '开', '开启', '打开', '已开启', '开机'):
            return True
        if value in ('off', 'false', '0', '0.0', 'closed', '关', '关闭', '已关闭', '关机'):
            return False
    return None


def _power(source, attribute=None, *, aggregate=False):
    if not usable(source):
        return None
    domain = _domain(source)
    if not attribute and domain in ('climate', 'light'):
        value = source.get('state')
        if domain == 'climate' and value in ('auto', 'heat', 'cool', 'heat_cool', 'dry', 'fan_only'):
            return True
        return power_value(value)
    for _, raw in _properties(source, 'power', attribute):
        value = power_value(raw)
        if value is not None:
            return value
    # The remote's own "on" state only says that the transmitter is available.
    if attribute or aggregate or domain == 'remote' or _attrs(source).get('unit_of_measurement'):
        return None
    return power_value(source.get('state'))


HVAC_ONLY = {'cool', 'heat', 'dry', 'fan_only', 'heat_cool', '制冷', '制热', '除湿', '送风', '自动冷暖'}


def read_choice(source, key, attribute=None, *, aggregate=False):
    if not usable(source):
        return None
    domain = _domain(source)
    value = source.get('state')
    if not attribute and domain == 'climate' and key == 'mode':
        if value == 'off':
            return None
        if safe_value(value):
            return value
    if domain not in NUMBERS + SELECTS or attribute:
        for prop, raw in _properties(source, key, attribute):
            if prop in ('percentage', 'fan_percentage'):
                n = numeric_attribute(raw)
                if n is not None and 0 <= n <= 100 and (attribute or domain == 'fan' or prop == 'fan_percentage'):
                    return f'{n:g}%'
                continue
            if type(raw) is not bool:
                return str(raw).strip()
    if attribute or aggregate or domain in ('climate', 'remote'):
        return None
    if domain == 'fan':
        value = _attrs(source).get('preset_mode')
    if not safe_value(value) or type(value) is bool:
        return None
    if key == 'fan':
        if str(value).strip().casefold() in HVAC_ONLY:
            return None
        n = numeric_attribute(value)
        if n is not None and _attrs(source).get('unit_of_measurement') == '%':
            return f'{n:g}%' if 0 <= n <= 100 else None
    return str(value).strip()


def _light_level(source, key, attribute=None, *, aggregate=False):
    if not usable(source):
        return None
    domain = _domain(source)
    for prop, raw in _properties(source, key, attribute):
        number = numeric_attribute(raw)
        if number is None:
            continue
        if domain == 'light' and prop == 'brightness':
            return round(number * 100 / 255) if 0 <= number <= 255 else None
        if domain == 'light' and prop == 'color_temp':
            return round(1e6 / number) if number > 0 else None
        return number
    if attribute or aggregate or domain in ('light', 'remote'):
        return None
    return numeric_attribute(source.get('state'))


def _feedback(config, states, key, setter):
    """Prefer explicit feedback, then the setter, then whole-device attributes."""
    attribute = config.get(key + '_attribute')
    source = states.get(key + '_state')
    overall = states.get('state_entity')
    if _domain(overall) in ('climate', 'light') and _domain(overall) != config['kind']:
        overall = None
    if key == 'fan' and not attribute and _domain(source) != 'climate' and config.get('fan_state') in (
            config.get('mode_select'), config.get('mode_state')):
        # A shared structured entity may provide fan attributes, never use its mode state.
        shared = True
    else:
        shared = False
    if attribute and not config.get(key + '_state'):
        source, overall = overall, None
    for item, prop, aggregate in ((source, attribute, shared), (setter, None, False), (overall, None, True)):
        if not usable(item):
            continue
        if key == 'power':
            value = _power(item, prop, aggregate=aggregate)
        elif key in ('mode', 'fan'):
            value = read_choice(item, key, prop, aggregate=aggregate)
        elif key == 'temperature':
            value = target_temperature(item, prop, aggregate=aggregate)
        else:
            value = _light_level(item, key, prop, aggregate=aggregate)
        if value is not None:
            # Use the setter's native scale for the next step, never 0–100 as 0–255.
            if key=='brightness' and _domain(item)=='light' and usable(setter):
                high=numeric_attribute(_attrs(setter).get('max'))
                if high==255:
                    raw=numeric_attribute(_attrs(item).get('brightness'))
                    if raw is None or not 0<=raw<=255:continue
                    value=raw
                elif high!=100:
                    continue
            if key=='color_temperature' and _domain(item)=='light' and usable(setter):
                if _attrs(setter).get('unit_of_measurement') in ('mired','mireds'):
                    value=round(1e6/value) if value>0 else None
                    if value is None:continue
            return value, item
    return None, None


def _options(source):
    options = _attrs(source).get('options')
    if not isinstance(options, (list, tuple)):
        return []
    return [x for x in options if isinstance(x, str) and safe_value(x)]


def _temperature_options(source):
    # Preserve HA's original option strings, even for unordered / non-uniform steps.
    result = {}
    for option in _options(source):
        temperature = _temperature(option)
        if temperature is not None:
            if temperature in result:
                return {}
            result[temperature] = option
    return dict(sorted(result.items()))


def _numeric_config(key, setter, source, overall):
    attrs = _attrs(setter)
    reported = _attrs(source)
    low, high, step = (numeric_attribute(attrs.get(k)) for k in ('min', 'max', 'step'))
    if _domain(setter) in SELECTS:
        options = list(_temperature_options(setter))
        if len(options) >= 2:
            low, high = options[0], options[-1]
            step = min(b - a for a, b in zip(options, options[1:]))
    elif not setter:
        low, high, step = (numeric_attribute(reported.get(k)) for k in ('min', 'max', 'step'))
    unit = attrs.get('unit_of_measurement') or reported.get('unit_of_measurement')
    if key == 'temperature':
        climate = reported if _domain(source) == 'climate' else _attrs(overall)
        if not setter:
            low = low if low is not None else numeric_attribute(climate.get('min_temp'))
            high = high if high is not None else numeric_attribute(climate.get('max_temp'))
            step = step if step is not None else numeric_attribute(climate.get('target_temp_step'))
        unit = unit or climate.get('temperature_unit') or '°C'
    elif _domain(source) == 'light' and not setter:
        if key == 'brightness':
            low, high, unit = 0, 100, '%'
        else:
            low, high = (numeric_attribute(reported.get(k)) for k in ('min_color_temp_kelvin', 'max_color_temp_kelvin'))
            unit = 'K'
    elif not unit:
        unit = '原值' if setter else '%' if key == 'brightness' else 'K'
    if setter and step is None:
        step = 1
    return dict(minimum=low, maximum=high, step=step, unit=unit if safe_value(unit) else '')


def controls(hass, config, *, diagnostics=False):
    # Cache each HA snapshot once per request, including missing or shared entities.
    cache = {}
    states = {}
    for field in FIELDS:
        entity = config.get(field)
        if entity:
            if entity not in cache:
                cache[entity] = state(hass, config, field)
            states[field] = cache[entity]
    result = []
    labels = CARD_LABELS[config['kind']]
    for key in config.get('cards', labels):
        label = labels[key]
        power = key == 'power'
        choice = key in ('mode', 'fan')
        setter = states.get(key + ('_select' if choice else '_value'))
        if key == 'fan' and setter:
            if (config.get('fan_select') == config.get('mode_select') or
                    any(x.strip().casefold() in HVAC_ONLY for x in _options(setter))):
                setter = None
        if power and config.get('power_on') == config.get('power_off') and _domain(states.get('power_on')) in ('switch', 'input_boolean'):
            setter = states['power_on']
        value, source = _feedback(config, states, key, setter)
        kind = power_kind(config, 'power_on', 'power_off') if power else 'relative'
        extra = {}
        if choice:
            options = _options(setter)
            extra['choices'] = options
            if options:
                kind = 'choice'
        elif not power:
            extra = _numeric_config(key, setter, source, states.get('state_entity'))
            low, high, step = (extra[k] for k in ('minimum', 'maximum', 'step'))
            if usable(setter) and value is not None and None not in (low, high, step) and low <= value <= high and low < high and step > 0:
                kind = 'number'
        direct = kind in ('number', 'choice')
        if diagnostics:
            extra['source_entity'] = (source or {}).get('entity_id', '')
        up = direct or usable(states.get('power_on' if power else key + '_up'))
        down = direct or usable(states.get('power_off' if power else key + '_down'))
        result.append(dict(
            key=key, label=label, value=value, kind=kind, supported=up or down, can_up=up, can_down=down,
            up_label='开启' if power else '升温' if key == 'temperature' else '上一模式' if key == 'mode' else '增加',
            down_label='关闭' if power else '降温' if key == 'temperature' else '下一模式' if key == 'mode' else '减少', **extra))
    return result


def slot_payload(hass, config, slot, user, policy_read):
    if not all(user.permissions.check_entity(e, policy_read) for e in entities(config)):
        return dict(slot=slot, configured=True, available=False, reason='not_authorized')
    options = controls(hass, config)
    return dict(slot=slot, configured=True, available=any(c['supported'] or c['value'] is not None for c in options),
                kind=config['kind'], name=config['name'], state='unknown', controls=options,
                composite=True, state_feedback='reported_only')


def trigger(entity, on=True):
    domain = entity.split('.')[0]
    if domain in ('button', 'input_button'):
        service = 'press'
    elif domain in ('script', 'scene'):
        service = 'turn_on'
    elif domain in ('switch', 'input_boolean'):
        service = 'turn_on' if on else 'turn_off'
    else:
        raise ValueError('unsupported action')
    return domain, service, {'entity_id': entity}


def _action(config, key, on=True):
    entity = config.get(key)
    if not entity:
        raise ValueError('direction unsupported')
    if entity.startswith('remote.'):
        return send_command(entity, config.get(key + '_command'), config.get('remote_device'))
    return trigger(entity, on)


def _choice_match(key, current, options):
    """Match Chinese feedback to a service option without translating the command."""
    if current in options or not isinstance(current, str):
        return current
    expected = display_label(current.casefold(), key)
    matches = [x for x in options if display_label(x.casefold(), key) == expected]
    return matches[0] if len(matches) == 1 else None


def _select_temperature(source, current, delta, value):
    options = _temperature_options(source)
    if delta is not None:
        if current is None:
            raise ValueError('unknown current value')
        candidates = [x for x in options if x > current] if delta > 0 else [x for x in reversed(options) if x < current]
        value = candidates[min(abs(delta), len(candidates)) - 1] if candidates else current
    if type(value) not in (float, int) or value not in options:
        raise ValueError('temperature option')
    return options[value], value


def plan(hass, config, option, body, pending=None):
    """Return a complete validated plan before performing the first action."""
    if ('value' in body) == ('delta' in body):
        raise ValueError('value/delta')
    delta = body.get('delta')
    if 'delta' in body and (type(delta) is not int or not -20 <= delta <= 20 or not delta):
        raise ValueError('delta')
    control = next((c for c in controls(hass, config) if c['key'] == option), None)
    if not control or not control['supported']:
        raise ValueError('unsupported')
    current = pending if pending is not None else control['value']
    value = body.get('value')
    if option == 'power':
        if delta is not None:
            value = delta > 0
        if type(value) is not bool:
            raise ValueError('power')
        requests = [_action(config, 'power_on' if value else 'power_off', value)]
        if control['kind'] == 'action':
            value = None  # A single IR command does not report its resulting state.
    elif control['kind'] == 'choice':
        entity = config[option + '_select']
        choices = control['choices']
        if delta is not None:
            current = _choice_match(option, current, choices)
            if current not in choices:
                current = read_choice(state(hass, config, option + '_select'), option)
            if option == 'mode':
                delta = -delta
            start = choices.index(current) if current in choices else (-1 if delta > 0 else 0)
            value = choices[(start + delta) % len(choices)]
        if value not in choices:
            raise ValueError('option')
        requests = [(entity.split('.')[0], 'select_option', {'entity_id': entity, 'option': value})]
    elif control['kind'] == 'number':
        entity = config[option + '_value']
        domain = entity.split('.')[0]
        if domain in SELECTS:
            raw, value = _select_temperature(state(hass, config, option + '_value'), current, delta, value)
            requests = [(domain, 'select_option', {'entity_id': entity, 'option': raw})]
        else:
            low, high, step = control['minimum'], control['maximum'], control['step']
            if delta is not None:
                if current is None or not low <= current <= high:
                    raise ValueError('unknown current value')
                value = round(max(low, min(high, current + delta * step)), 8)
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError('value')
            if abs((value - low) / step - round((value - low) / step)) > 1e-5:
                raise ValueError('step')
            requests = [(domain, 'set_value', {'entity_id': entity, 'value': value})]
    else:
        if delta is None:
            raise ValueError('relative action only')
        value = None
        requests = [_action(config, option + ('_up' if delta > 0 else '_down'))] * abs(delta)
    for _, _, data in requests:
        target = hass.states.get(data['entity_id'])
        if target is None or not usable(target.as_dict()):
            raise ValueError('entity unavailable')
    return requests, value
