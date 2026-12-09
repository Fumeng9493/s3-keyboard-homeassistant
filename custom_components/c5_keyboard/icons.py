ICONS={'default': '通用设备（默认）', 'climate': '空调', 'light': '灯光', 'media_player': '音箱', 'cover': '窗帘', 'fan': '风扇', 'switch': '智能开关', 'socket': '插座', 'tv': '电视', 'lock': '门锁', 'vacuum': '扫地机器人', 'humidity': '加湿器', 'temperature': '温度计'}
def normalized(value):
    return value if isinstance(value,str) and value in ICONS else "default"
