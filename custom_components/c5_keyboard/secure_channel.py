"""Per-device AES-256-GCM channel. No bearer token crosses the LAN channel.

Provisioning is restricted to an authenticated HA administrator. Challenges are
one-use, short-lived and bound to a link key generation; HA restart invalidates
all outstanding requests. Entity permissions are checked by the existing view.
"""
from __future__ import annotations
import json, re, secrets, time
from aiohttp import web
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
try:
    from homeassistant.components.http import HomeAssistantView
except ImportError:
    from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers.storage import Store
from .const import DOMAIN

SERIAL = re.compile(r'DialtaroKeyX1-[0-9A-F]{12}\Z')
PANEL = re.compile(r'[A-Za-z0-9_-]{1,79}\Z')
PREFIX = b'DKX1-HA-1\x00'

def aad(direction, panel, serial, challenge, request_nonce):
    return PREFIX + direction + b'\x00' + panel.encode('ascii') + b'\x00' + serial.encode('ascii') + b'\x00' + challenge + request_nonce

class LinkState:
    def __init__(self, store, links):
        self.store = store
        self.links = links if isinstance(links, dict) else {}
        self.challenges = {}
        self.last = {}
    async def save(self):
        await self.store.async_save(self.links)
    def issue(self, serial):
        now = time.monotonic()
        self.challenges = {k:v for k,v in self.challenges.items() if now-v[0] < 30}
        tokens, previous = self.last.get(serial, (8., now))
        tokens = min(8., tokens + max(0., now-previous)*4.)
        if tokens < 1 or len(self.challenges) >= 64:
            raise ValueError('Rate limit')
        self.last[serial] = (tokens-1, now)
        # At most two outstanding challenges for a device (desktop + keyboard).
        old = [k for k,v in self.challenges.items() if v[1] == serial]
        for k in old[:-1]: self.challenges.pop(k, None)
        challenge = secrets.token_bytes(32)
        self.challenges[challenge] = (now, serial, self.links[serial]['key'])
        return challenge
    def consume(self, serial, packet):
        if not 61 <= len(packet) <= 4096 or packet[0] != 1: raise ValueError('Packet')
        challenge, nonce = packet[1:33], packet[33:45]
        record = self.challenges.pop(challenge, None)
        link = self.links.get(serial)
        if not record or not link or record[1] != serial or time.monotonic()-record[0] >= 30 or record[2] != link['key']:
            raise ValueError('Challenge')
        return link, challenge, nonce

async def setup_links(hass, entry, runtime):
    store = Store(hass, 1, DOMAIN+'.'+entry.entry_id+'.secure_links')
    runtime['secure_links'] = LinkState(store, await store.async_load())

async def bounded(request, limit):
    raw = bytearray()
    async for chunk in request.content.iter_chunked(512):
        raw.extend(chunk)
        if len(raw) > limit: raise ValueError('Too large')
    return bytes(raw)

class ProvisionView(HomeAssistantView):
    url = '/api/dialtarokeyx1/{panel_id}/links'
    name = 'api:dialtarokeyx1:links'
    requires_auth = True
    def __init__(self, hass): self.hass = hass
    async def post(self, request, panel_id):
        user = request['hass_user']
        if not getattr(user, 'is_admin', False): return web.Response(status=403)
        panel = self.hass.data[DOMAIN]['entries'].get(panel_id)
        if not panel or not PANEL.fullmatch(panel_id): return web.Response(status=404)
        try:
            body = json.loads(await bounded(request, 256))
            serial = body['serial']
            if not isinstance(serial, str) or not SERIAL.fullmatch(serial): raise ValueError('Serial')
            action = body.get('action', 'create')
            if action not in ('create', 'revoke'): raise ValueError('Action')
            async with panel['lock']:
                state = panel['secure_links']
                if action == 'revoke':
                    state.links.pop(serial, None)
                    bundle = None
                else:
                    if serial not in state.links and len(state.links) >= 16: raise ValueError('Link limit')
                    key = secrets.token_hex(32)
                    state.links[serial] = {'key':key, 'user_id':user.id}
                    bundle = 'DKX1:'+serial+':'+panel_id+':'+key
                state.challenges = {k:v for k,v in state.challenges.items() if v[1] != serial}
                await state.save()
            return web.json_response({'bundle':bundle, 'revoked':action == 'revoke'}, headers={'Cache-Control':'no-store'})
        except (ValueError, TypeError, KeyError): return web.Response(status=400)

class Content:
    def __init__(self, raw): self.raw = raw
    async def iter_chunked(self, n):
        for i in range(0, len(self.raw), n): yield self.raw[i:i+n]

class DecodedRequest(dict):
    def __init__(self, user, body):
        super().__init__(hass_user=user)
        self.query = {'slot':str(body.get('slot', 1)), 'compact':'1'} if body.get('compact', True) else {}
        self.content = Content(json.dumps(body, separators=(',', ':')).encode())

class SecureView(HomeAssistantView):
    url = '/api/dialtarokeyx1/secure/{panel_id}/{serial}'
    name = 'api:dialtarokeyx1:secure'
    # Authentication is exclusively the per-device GCM tag, never a caller-
    # supplied HA user. All decrypted operations use the live bound HA user.
    requires_auth = False
    def __init__(self, hass): self.hass = hass
    def state(self, panel_id, serial):
        if not PANEL.fullmatch(panel_id) or not SERIAL.fullmatch(serial): return None
        panel = self.hass.data.get(DOMAIN, {}).get('entries', {}).get(panel_id)
        return panel.get('secure_links') if panel else None
    async def get(self, request, panel_id, serial):
        state = self.state(panel_id, serial)
        if not state or serial not in state.links: return web.Response(status=404)
        try: return web.Response(body=state.issue(serial), content_type='application/octet-stream', headers={'Cache-Control':'no-store'})
        except ValueError: return web.Response(status=429)
    async def post(self, request, panel_id, serial):
        state = self.state(panel_id, serial)
        if not state: return web.Response(status=404)
        try:
            packet = await bounded(request, 4096)
            link, challenge, nonce = state.consume(serial, packet)
            cipher = AESGCM(bytes.fromhex(link['key']))
            body = json.loads(cipher.decrypt(nonce, packet[45:], aad(b'Q', panel_id, serial, challenge, nonce)))
            if not isinstance(body, dict) or body.get('op') not in ('read', 'control'): raise ValueError('Operation')
        except (ValueError, TypeError, KeyError, InvalidTag): return web.Response(status=401)
        user = await self.hass.auth.async_get_user(link['user_id'])
        if not user or not user.is_active or state.links.get(serial) is not link: result = web.Response(status=403, text='User or link disabled')
        else:
            from . import KeyboardPanelView
            view = KeyboardPanelView(self.hass)
            decoded = DecodedRequest(user, body)
            result = await (view.get(decoded, panel_id) if body['op'] == 'read' else view.post(decoded, panel_id))
        raw = result.status.to_bytes(2, 'big') + (result.body or b'null')
        response_nonce = secrets.token_bytes(12)
        encrypted = cipher.encrypt(response_nonce, raw, aad(b'R', panel_id, serial, challenge, nonce))
        return web.Response(body=response_nonce+encrypted, content_type='application/octet-stream', headers={'Cache-Control':'no-store'})
