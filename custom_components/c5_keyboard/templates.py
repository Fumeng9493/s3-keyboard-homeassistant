"""Control suggestions for the keyboard editor, independent of stored bindings.

Aliases refer to existing HA actions, never to guessed command strings. Features
are only hints: a domain match alone does not establish support on a given unit.
"""
from copy import deepcopy


_DOMAINS = {
    "climate": ("climate",),
    "light": ("light",),
    "media_player": ("media_player",),
    "cover": ("cover",),
    "fan": ("fan",),
    "switch": ("switch", "input_boolean"),
    "socket": ("switch",),
    "tv": ("media_player",),
    "lock": ("lock",),
    "vacuum": ("vacuum",),
    "humidity": ("humidifier",),
    "temperature": ("sensor", "water_heater", "number", "input_number"),
}


def _control(key, label, up, down, up_names, down_names, **features):
    return dict(id=key, label=label, up_label=up, down_label=down,
                single=not down, features=features,
                match_up=list(up_names), match_down=list(down_names))


def _press(key, label, *names, **features):
    return _control(key, label, label, "", names, (), **features)


def _reading(key, label, attr=None):
    result = _control(key, label, "", "", (), ())
    result.update(single=False, readonly=True)
    if attr:
        result["feedback_attribute"] = attr
    return result


def _power(*domains):
    return _control("power", "电源", "开机", "关机",
                    ("开机", "打开电源", "power_on", "turn_on"),
                    ("关机", "关闭电源", "power_off", "turn_off"),
                    **{domain: "power" for domain in domains})


_POWER_TOGGLE = _press("power_toggle", "电源切换", "电源切换", "开关机", "power_toggle", "toggle_power")
_VOLUME = _control("volume", "音量", "音量加", "音量减",
                   ("音量加", "音量增加", "音量+", "增大音量", "volume_up", "vol_up"),
                   ("音量减", "音量减少", "音量-", "减小音量", "volume_down", "vol_down"),
                   media_player="volume")
_MUTE = _control("mute", "静音", "开启静音", "解除静音",
                 ("开启静音", "打开静音", "mute_on"), ("解除静音", "取消静音", "mute_off", "unmute"),
                 media_player="mute")
_MUTE_TOGGLE = _press("mute_toggle", "静音切换", "静音", "静音切换", "mute", "mute_toggle")
_PLAYBACK = _control("playback", "播放暂停", "播放", "暂停",
                     ("播放", "继续播放", "media_play"), ("暂停", "暂停播放", "media_pause"),
                     media_player="playback")
_PLAY_TOGGLE = _press("play_toggle", "播放切换", "播放暂停", "播放或暂停", "play_pause")
_SEEK = _control("seek", "播放进度", "快进", "快退",
                 ("快进", "向前跳转", "fast_forward", "seek_forward"),
                 ("快退", "后退播放", "rewind", "seek_backward"))
_TIMER = _control("timer", "定时", "延长", "缩短",
                  ("定时加", "定时增加", "timer_up"), ("定时减", "定时减少", "timer_down"))
_BATTERY = _reading("battery", "电量")

_TEMPLATES = {
    "tv": [
        _power("media_player"),
        _VOLUME,
        _control("channel", "频道", "上一频道", "下一频道",
                 ("频道减", "频道-", "上一频道", "上一个频道", "channel_down", "ch_down"),
                 ("频道加", "频道+", "下一频道", "下一个频道", "channel_up", "ch_up")),
        _MUTE,
        _control("source", "信号源", "上一信号源", "下一信号源",
                 ("上一信号源", "上一个信号源", "previous_source", "input_previous"),
                 ("下一信号源", "下一个信号源", "next_source", "input_next"),
                 media_player="source"),
        _PLAYBACK,
        _SEEK,
        _control("nav_vertical", "上下导航", "向上", "向下",
                 ("向上", "方向上", "上方向键", "dpad_up", "cursor_up"),
                 ("向下", "方向下", "下方向键", "dpad_down", "cursor_down")),
        _control("nav_horizontal", "左右导航", "向右", "向左",
                 ("向右", "方向右", "右方向键", "dpad_right", "cursor_right"),
                 ("向左", "方向左", "左方向键", "dpad_left", "cursor_left")),
        _control("track", "选集", "上一集", "下一集",
                 ("上一集", "上集", "previous_episode"), ("下一集", "下集", "next_episode"),
                 media_player="track"),
        _press("confirm", "确认", "确认", "确定键", "dpad_center", "enter_key", "ok"),
        _press("back", "返回", "返回", "返回键", "go_back", "back"),
        _press("home", "主页", "主页", "首页", "主页键", "home_key", "home"),
        _press("menu", "菜单", "菜单", "菜单键", "menu"),
        _press("app", "启动应用", "启动应用", "打开应用", "launch_app"),
        _POWER_TOGGLE, _MUTE_TOGGLE, _PLAY_TOGGLE,
        _press("source_menu", "信号源菜单", "信号源菜单", "选择输入源", "source_menu"),
        _press("settings", "设置", "设置键", "电视设置", "settings_key"),
        _TIMER,
    ],
    "media_player": [
        _power("media_player"), _VOLUME, _PLAYBACK,
        _control("track", "切歌", "上一曲", "下一曲",
                 ("上一曲", "上一首", "previous_track"), ("下一曲", "下一首", "next_track"),
                 media_player="track"),
        _MUTE,
        _control("source", "音源", "上一音源", "下一音源",
                 ("上一音源", "previous_source"), ("下一音源", "next_source"),
                 media_player="source"),
        _SEEK, _POWER_TOGGLE, _MUTE_TOGGLE, _PLAY_TOGGLE,
        _press("favorite", "收藏", "加入收藏", "add_favorite"),
        _TIMER,
    ],
    "climate": [
        _power("climate"),
        _control("temperature", "设定温度", "升温", "降温",
                 ("升温", "温度加", "温度+", "temperature_up"),
                 ("降温", "温度减", "温度-", "temperature_down"), climate="temperature"),
        _control("mode", "模式", "上一模式", "下一模式",
                 ("上一模式", "模式上一项", "mode_previous"),
                 ("下一模式", "模式下一项", "mode_next"), climate="mode"),
        _control("fan", "风速", "增大风速", "减小风速",
                 ("风速加", "风速+", "风速增加", "fan_speed_up"),
                 ("风速减", "风速-", "风速减少", "fan_speed_down"), climate="fan"),
        _control("swing", "上下摆风", "上一档", "下一档",
                 ("上下摆风上一档", "swing_previous"), ("上下摆风下一档", "swing_next"),
                 climate="swing"),
        _control("swing_horizontal", "左右摆风", "上一档", "下一档",
                 ("左右摆风上一档", "horizontal_swing_previous"),
                 ("左右摆风下一档", "horizontal_swing_next"), climate="swing_horizontal"),
        _control("preset", "预设", "上一预设", "下一预设",
                 ("上一预设", "preset_previous"), ("下一预设", "preset_next"), climate="preset"),
        _control("humidity", "设定湿度", "增加湿度", "降低湿度",
                 ("湿度加", "humidity_up"), ("湿度减", "humidity_down"), climate="humidity"),
        _reading("room_temperature", "室温", "current_temperature"),
        _POWER_TOGGLE, _TIMER,
    ],
    "light": [
        _power("light"),
        _control("brightness", "亮度", "调亮", "调暗",
                 ("调亮", "亮度加", "亮度+", "brightness_up"),
                 ("调暗", "亮度减", "亮度-", "brightness_down"), light="brightness"),
        _control("color_temperature", "色温", "调冷", "调暖",
                 ("调冷", "色温加", "色温+", "color_temp_up"),
                 ("调暖", "色温减", "色温-", "color_temp_down"), light="color_temperature"),
        _control("color", "颜色", "上一颜色", "下一颜色",
                 ("上一颜色", "上一个颜色", "color_previous"), ("下一颜色", "下一个颜色", "color_next")),
        _control("effect", "灯效", "上一灯效", "下一灯效",
                 ("上一灯效", "effect_previous"), ("下一灯效", "effect_next")),
        _press("night", "小夜灯", "小夜灯", "夜灯模式", "night_light"),
        _press("scene", "灯光场景", "灯光场景", "lighting_scene"),
        _POWER_TOGGLE, _TIMER,
    ],
    "cover": [
        _control("movement", "开合", "打开", "关闭",
                 ("打开窗帘", "开帘", "open_cover"), ("关闭窗帘", "关帘", "close_cover"),
                 cover="movement"),
        _control("position", "开合度", "开大", "关小",
                 ("开合度增加", "position_up"), ("开合度减少", "position_down"), cover="position"),
        _press("stop", "停止", "停止窗帘", "暂停窗帘", "stop_cover", cover="stop"),
        _control("tilt", "叶片角度", "调大角度", "调小角度",
                 ("叶片角度加", "tilt_up"), ("叶片角度减", "tilt_down"), cover="tilt"),
        _press("favorite", "常用位置", "常用位置", "收藏位置", "favorite_position"),
        _reading("position_state", "当前位置", "current_position"), _BATTERY,
    ],
    "fan": [
        _power("fan"),
        _control("percentage", "风速", "加速", "减速",
                 ("风速加", "风速+", "风速增加", "fan_speed_up"),
                 ("风速减", "风速-", "风速减少", "fan_speed_down"), fan="percentage"),
        _control("oscillating", "摇头", "开启摇头", "停止摇头",
                 ("开启摇头", "oscillate_on"), ("停止摇头", "oscillate_off"), fan="oscillating"),
        _control("preset", "预设", "上一模式", "下一模式",
                 ("上一模式", "preset_previous"), ("下一模式", "preset_next"), fan="preset"),
        _control("direction", "风向", "正转", "反转",
                 ("正转", "fan_forward"), ("反转", "fan_reverse"), fan="direction"),
        _press("oscillate_toggle", "切换摇头", "摇头切换", "oscillate_toggle"),
        _POWER_TOGGLE, _TIMER,
    ],
    "switch": [
        _power("switch", "input_boolean"), _POWER_TOGGLE,
        _press("scene", "触发场景", "触发场景", "activate_scene"),
        _press("script", "执行脚本", "执行脚本", "run_script"),
        _TIMER, _reading("status", "开关状态"), _BATTERY,
    ],
    "socket": [
        _power("switch"), _POWER_TOGGLE, _TIMER,
        _reading("status", "通断状态"), _reading("watts", "实时功率"),
        _reading("energy", "累计用电"), _reading("voltage", "电压"),
        _reading("current", "电流"), _reading("temperature", "插座温度"),
    ],
    "lock": [
        # A selected lock never authorizes automatic binding of a lock / unlock action.
        _reading("status", "门锁状态"), _reading("door", "门磁状态"), _BATTERY,
        _press("lock", "上锁"), _press("unlock", "解锁"),
    ],
    "vacuum": [
        _control("clean", "清扫回充", "开始清扫", "返回充电",
                 ("开始清扫", "启动清扫", "start_cleaning"), ("回充", "返回充电", "return_to_base"),
                 vacuum="clean"),
        _press("pause", "暂停", "暂停清扫", "pause_cleaning", vacuum="pause"),
        _press("stop", "停止", "停止清扫", "stop_cleaning", vacuum="stop"),
        _control("fan", "吸力", "上一档", "下一档",
                 ("吸力减", "吸力减少", "suction_down"), ("吸力加", "吸力增加", "suction_up"),
                 vacuum="fan"),
        _press("locate", "寻找机器", "寻找机器人", "找机器", "locate_vacuum"),
        _press("spot", "定点清扫", "定点清扫", "clean_spot"),
        _reading("status", "清扫状态"), _BATTERY,
    ],
    "humidity": [
        _power("humidifier"),
        _control("humidity", "设定湿度", "增加湿度", "降低湿度",
                 ("湿度加", "湿度+", "humidity_up"), ("湿度减", "湿度-", "humidity_down"),
                 humidifier="humidity"),
        _control("mode", "模式", "上一模式", "下一模式",
                 ("上一模式", "mode_previous"), ("下一模式", "mode_next"), humidifier="mode"),
        _reading("current_humidity", "当前湿度", "current_humidity"), _reading("water", "水位"),
        _press("sleep", "睡眠模式", "睡眠模式", "sleep_mode"), _POWER_TOGGLE, _TIMER,
    ],
    "temperature": [
        _reading("temperature", "温度"), _reading("humidity", "湿度"), _BATTERY,
        _reading("maximum", "最高温度"), _reading("minimum", "最低温度"),
        _control("water_target", "设定水温", "升温", "降温",
                 ("升高水温", "water_temp_up"), ("降低水温", "water_temp_down"),
                 water_heater="temperature"),
        _reading("water_current", "当前水温", "current_temperature"),
        _control("water_mode", "热水模式", "上一模式", "下一模式",
                 ("上一热水模式", "water_mode_previous"), ("下一热水模式", "water_mode_next"),
                 water_heater="mode"),
    ],
}


def catalog(icon):
    """Return independent dictionaries so edits never change any keyboard's defaults."""
    return deepcopy(_TEMPLATES.get(icon, []))


def domains(icon):
    """Prefer compatible HA entities without excluding script-only devices."""
    return list(_DOMAINS.get(icon, ()))

# Previous releases saved the generated hints directly into each tag.
_OLD_PAIRS = {(t["id"], t["down_label"], t["up_label"])
              for group in _TEMPLATES.values() for t in group
              if t["up_label"].startswith("上一") and t["down_label"].startswith("下一")}


def directional(item):
    """Move each untouched legacy hint and its associated binding as a unit."""
    if (item.get("mode") not in ("buttons", "remote") or item.get("single")
            or item.get("manual_order") or not isinstance(item.get("template"), str)
            or not isinstance(item.get("up_label"), str) or not isinstance(item.get("down_label"), str)
            or (item["template"], item["up_label"], item["down_label"]) not in _OLD_PAIRS):
        return item
    result = dict(item)
    for suffix in ("", "_command", "_remote_device", "_label"):
        for side, other in (("up", "down"), ("down", "up")):
            if other + suffix in item:
                result[side + suffix] = item[other + suffix]
            else:
                result.pop(side + suffix, None)
    return result
