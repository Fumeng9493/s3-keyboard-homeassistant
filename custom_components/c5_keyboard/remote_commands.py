"""Named HA remote commands. Never accept a service name or arbitrary data."""
import re


def command_name(value):
    if not isinstance(value, str):
        raise ValueError("remote command")
    name = value.strip()
    if not re.fullmatch(r"[\w .:+/-]{1,96}", name):
        raise ValueError("remote command")
    return name


def send_command(entity, value, device=None):
    if not isinstance(entity, str) or not re.fullmatch(r"remote\.[a-z0-9_]+", entity):
        raise ValueError("remote entity")
    data = {"entity_id": entity, "command": command_name(value)}
    if device:
        data["device"] = command_name(device)
    return "remote", "send_command", data
