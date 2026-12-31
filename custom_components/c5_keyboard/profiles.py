"""Keep the legacy layout until a keyboard saves its own six slots."""
from copy import deepcopy

def layout(entry, serial=None):
    base = dict(entry.options or entry.data)
    profiles = base.pop("keyboard_profiles", {})
    return deepcopy(profiles.get(serial, base))

def merge(entry, serial, draft):
    current = dict(entry.options or entry.data)
    profiles = dict(current.pop("keyboard_profiles", {}))
    if serial:
        profiles[serial] = deepcopy(draft)
    else:
        current = deepcopy(draft)
    if profiles:
        current["keyboard_profiles"] = profiles
    return current
