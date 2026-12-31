ICONS={'default': '通用设备（默认）', 'climate': '空调', 'light': '灯光', 'media_player': '音箱', 'cover': '窗帘', 'fan': '风扇', 'switch': '智能开关', 'socket': '插座', 'tv': '电视', 'lock': '门锁', 'vacuum': '扫地机器人', 'humidity': '加湿器', 'temperature': '温度计'}
# Persisted icon identifiers remain valid for older keyboards and profiles.
CATEGORIES={'tv':'media_player','socket':'switch','humidity':'humidifier','temperature':'custom'}
def inferred_icon(entity,mapping):
    kind=mapping.get('category') or mapping.get('kind') or entity.partition('.')[0]
    if kind in ICONS and kind!='default':return kind
    return {'sensor':'temperature','humidifier':'humidity','input_boolean':'switch','water_heater':'temperature'}.get(kind,'switch')

def normalized(value):
    return value if isinstance(value,str) and value in ICONS else "default"
