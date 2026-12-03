"""Display labels only; service values and remote-state memory stay unchanged."""
LABELS={'cool':'制冷','heat':'制热','dry':'除湿','fan_only':'送风','heat_cool':'自动冷暖','auto':'自动','on':'开启','off':'关闭','low':'低速','medium':'中速','high':'高速','quiet':'静音','silent':'静音','turbo':'强劲','max':'最大','min':'最小','normal':'标准','strong':'强劲','sleep':'睡眠','natural':'自然风'}
def label(value,role):
    if role not in ('mode','fan') or not isinstance(value,str):return value
    if value in LABELS:return LABELS[value]
    return value+'档' if role=='fan' and value.isdigit() else value

def decorate(payload):
    for slot in payload.get('slots',[]):
        for control in slot.get('controls',[]):
            role=control.get('role') or control['key']
            if control.get('playback_state') is not None:
                state=control['playback_state'];control['display_value']={'playing':'播放中','paused':'已暂停','idle':'空闲','buffering':'缓冲中','off':'已关闭','on':'已就绪'}.get(state,'未反馈')
                if control.get('pending'):control['display_requested_value']='播放中' if control.get('requested_value') else '已暂停'
            if role not in ('mode','fan'):continue
            control['display_value']=label(control.get('display_value',control.get('value')),role)
            if control.get('pending'):control['display_requested_value']=label(control.get('requested_value'),role)
            if control.get('choices'):control['display_choices']=[label(v,role) for v in control['choices']]
    return payload
