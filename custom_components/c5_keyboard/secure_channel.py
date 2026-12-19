"""Per-device AES-256-GCM channel. No bearer token crosses the LAN channel.

Provisioning is restricted to an authenticated HA administrator. Challenges are
one-use, short-lived and bound to a link key generation; HA restart invalidates
all outstanding requests. Entity permissions are checked by the existing view.
"""
from __future__ import annotations
import asyncio, json, re, secrets, time, hashlib
from copy import deepcopy
from aiohttp import web
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag, InvalidSignature
from .vendor_identity import verify_proof
from .vendor_root import PUBLIC_KEY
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
        data = links if isinstance(links, dict) else {}
        self.links = data.get('links', {}) if data.get('schema') == 2 else data
        self.audit = data.get('audit', [])[-128:] if data.get('schema') == 2 else []
        self.encrypted_only = True
        self.identity_only = data.get('identity_only', False) is True if data.get('schema') == 2 else False
        self.sessions = {}
        self.challenges = {}
        self.last = {}
    async def save(self):
        await self.store.async_save({'schema':2, 'links':self.links, 'audit':self.audit, 'encrypted_only':self.encrypted_only,'identity_only':self.identity_only})
    async def commit(self, links, action, serial, user_id, encrypted_only=None,identity_only=None):
        # Persist before publishing a new key or reporting successful revocation.
        audit = (self.audit + [{'time':int(time.time()), 'action':action,
                               'serial':serial, 'actor':user_id}])[-128:]
        policy = True
        identity_policy=self.identity_only if identity_only is None else identity_only
        await self.store.async_save({'schema':2, 'links':links, 'audit':audit, 'encrypted_only':policy,'identity_only':identity_policy})
        self.links, self.audit = links, audit
        self.encrypted_only = policy
        self.identity_only = identity_policy
        self.challenges = {k:v for k,v in self.challenges.items() if v[1] != serial}
        self.last.pop(serial, None)
        self.sessions = {k:v for k,v in self.sessions.items()
                         if v['serial'] != serial and not (identity_policy and not v['verified'])}

    def open_session(self, serial, link, role):
        now = time.monotonic()
        self.sessions = {k:v for k,v in self.sessions.items()
                         if self.live(v) and (v['serial'], v['role']) != (serial, role)}
        if len(self.sessions) >= 64:
            return b''
        sid, key = secrets.token_bytes(32), secrets.token_bytes(32)
        self.sessions[sid] = dict(serial=serial, role=role, link=link, verified=True,
                                  cipher=AESGCM(key), counters=[0,0], born=now, active=now)
        return b'SES2' + sid + key

    def live(self, session):
        now = time.monotonic()
        return (self.links.get(session['serial']) is session['link']
                and now-session['born'] < 900 and now-session['active'] < 120)

    def decrypt_session(self, panel, serial, packet):
        sid, nonce = packet[1:33], packet[33:45]
        session = self.sessions.get(sid)
        if not session or session['serial'] != serial or not self.live(session):
            raise ValueError('Expired')
        lane = 1 if nonce[:4] == b'QMON' else 0
        seq = int.from_bytes(nonce[4:], 'big')
        if nonce[:4] not in (b'QMON', b'QCMD') or seq <= session['counters'][lane]:
            raise ValueError('Sequence')
        cipher = session['cipher']
        body = json.loads(cipher.decrypt(nonce, packet[45:], aad(b'Q', panel, serial, sid, nonce)))
        if not isinstance(body, dict) or body.get('op') not in (('watch',) if lane else ('control','read','close')):
            raise ValueError('Operation')
        session['counters'][lane] = seq
        if not lane:
            session['active'] = time.monotonic()
        if body['op'] == 'close':
            del self.sessions[sid]
        return session, sid, nonce, cipher, body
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
        record = self.challenges.get(challenge)
        link = self.links.get(serial)
        if not record or not link or record[1] != serial or time.monotonic()-record[0] >= 30 or record[2] != link['key']:
            raise ValueError('Challenge')
        return link, challenge, nonce
    def finish(self, challenge, serial, link):
        record = self.challenges.pop(challenge, None)
        if not record or record[1] != serial or self.links.get(serial) is not link:
            raise ValueError('Challenge changed')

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
    async def get(self, request, panel_id):
        if not getattr(request['hass_user'], 'is_admin', False): return web.Response(status=403)
        panel = self.hass.data[DOMAIN]['entries'].get(panel_id)
        if not panel or not PANEL.fullmatch(panel_id): return web.Response(status=404)
        state = panel['secure_links']
        return web.json_response({'encrypted_only':state.encrypted_only,'identity_only':state.identity_only,
            'links':[{'serial':s, 'created_at':v.get('created_at')} for s,v in state.links.items()],
            'audit':state.audit}, headers={'Cache-Control':'no-store'})
    async def post(self, request, panel_id):
        user = request['hass_user']
        if not getattr(user, 'is_admin', False): return web.Response(status=403)
        panel = self.hass.data[DOMAIN]['entries'].get(panel_id)
        if not panel or not PANEL.fullmatch(panel_id): return web.Response(status=404)
        try:
            body = json.loads(await bounded(request, 256))
            if not isinstance(body, dict): raise ValueError('Object required')
            serial = body['serial']
            if not isinstance(serial, str) or not SERIAL.fullmatch(serial): raise ValueError('Serial')
            action = body.get('action', 'create')
            if action not in ('create', 'revoke'): raise ValueError('Action')
            async with panel['lock']:
                state = panel['secure_links']
                if 'expected' in body and body['expected'] is not (serial in state.links):
                    return web.Response(status=409)
                links = deepcopy(state.links)
                if action == 'revoke':
                    links.pop(serial, None)
                    bundle = None
                else:
                    if serial not in state.links and len(state.links) >= 16: raise ValueError('Link limit')
                    key = secrets.token_hex(32)
                    links[serial] = {'key':key, 'user_id':user.id, 'created_at':int(time.time()), 'identity_required':True}
                    bundle = 'DKX2:'+serial+':'+panel_id+':'+key
                await state.commit(links, 'rotate' if action == 'create' and serial in state.links else action, serial, user.id,
                                   True if action=='create' else None,True if action=='create' else None)
            return web.json_response({'bundle':bundle, 'revoked':action == 'revoke'}, headers={'Cache-Control':'no-store'})
        except (ValueError, TypeError, KeyError): return web.Response(status=400)
        except OSError: return web.Response(status=503, text='Security settings could not be persisted')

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
            session = None
            role = None
            if packet[:1] == b'\x02':
                session, challenge, nonce, cipher, body = state.decrypt_session(panel_id, serial, packet)
                link = session['link']
            else:
                link, challenge, nonce = state.consume(serial, packet)
                cipher = AESGCM(bytes.fromhex(link['key']))
                body = json.loads(cipher.decrypt(nonce, packet[45:], aad(b'Q', panel_id, serial, challenge, nonce)))
                verified = False
                if isinstance(body,dict) and set(body)=={'payload','identity'}:
                    payload=body['payload']
                    if not isinstance(payload,str) or len(payload.encode('utf8'))>2048:raise ValueError('Payload')
                    digest=hashlib.sha256(aad(b'Q',panel_id,serial,challenge,nonce)+payload.encode('utf8')).digest()
                    verify_proof(body['identity'],PUBLIC_KEY,serial,digest)
                    verified=True
                    body=json.loads(payload)
                elif link.get('identity_required') or state.identity_only:raise ValueError('Manufacturer identity proof required')
                # Only authenticated packets consume a challenge. No await occurs
                # between authentication and consumption, so concurrent replays lose.
                state.finish(challenge, serial, link)
                if not isinstance(body, dict) or body.get('op') not in (('read','control','labels') if verified else ('read','control')): raise ValueError('Operation')
                requested = body.pop('session', None)
                if verified and requested in ('desktop','keyboard') and body['op'] == 'read':
                    role = requested
        except (ValueError, TypeError, KeyError, InvalidTag, InvalidSignature): return web.Response(status=401)
        watch = body['op'] == 'watch'
        if watch:
            if session.get('watching'):
                return web.Response(status=429)
            session['watching'] = True
            try:
                refresh = session.pop('refresh', False)
                if not body.pop("preload",False) and not refresh:
                    await self.wait_change(panel_id, serial, body, session)
            finally:
                session['watching'] = False
            body['op'] = 'read'
        user = await self.hass.auth.async_get_user(link['user_id'])
        if self.state(panel_id, serial) is not state or (session and body['op'] != 'close' and
                (state.sessions.get(challenge) is not session or not state.live(session))):
            return web.Response(status=401)
        if not user or not user.is_active or state.links.get(serial) is not link: result = web.Response(status=403, text='User or link disabled')
        else:
            from . import KeyboardPanelView
            view = KeyboardPanelView(self.hass)
            decoded = DecodedRequest(user, body)
            decoded.keyboard_serial = serial
            if body['op']=='close': result=web.json_response({})
            elif body['op']=='labels':
                from . import KeyboardNamesView
                result=await KeyboardNamesView(self.hass).post(decoded,panel_id)
            else: result = await (view.get(decoded, panel_id) if body['op'] == 'read' else view.post(decoded, panel_id))
        if session and body['op'] == 'control':
            # Clients discard a watch started before a command. Wake it now,
            # even if HA has not emitted a state event or the call failed.
            session['refresh'] = True
            if 'watch_event' in session:
                session['watch_event'].set()
        elif watch and result.status == 200:
            session['watch_snapshot'] = hashlib.sha256(result.body).digest()
        prefix = state.open_session(serial,link,role) if role and result.status==200 and state.links.get(serial) is link else b''
        raw = result.status.to_bytes(2, 'big') + prefix + (result.body or b'null')
        response_nonce = b'R'+nonce[1:] if session else secrets.token_bytes(12)
        encrypted = cipher.encrypt(response_nonce, raw, aad(b'R', panel_id, serial, challenge, nonce))
        return web.Response(body=response_nonce+encrypted, content_type='application/octet-stream', headers={'Cache-Control':'no-store'})

    async def wait_change(self, panel_id, serial, body, session):
        # One outstanding long poll per session. Controls have their own connection.
        from homeassistant.helpers.event import async_track_state_change_event
        from homeassistant.core import callback
        from . import KeyboardPanelView, layout, mapped_entities, media_actions, POLICY_READ
        user = await self.hass.auth.async_get_user(session['link']['user_id'])
        panel = self.hass.data[DOMAIN]['entries'].get(panel_id)
        if not panel or not user or not user.is_active or session.get('refresh'):
            return
        if not panel['secure_links'].live(session):
            return
        values = layout(panel['entry'], serial)
        decoded = DecodedRequest(user, body)
        decoded.keyboard_serial = serial
        entities = set()
        mapped = set()
        for i in range(1,7):
            if decoded.query and decoded.query['slot'] != str(i):
                continue
            name = str(i)
            if values.get('custom_'+name):
                targets = mapped_entities(values['custom_'+name])
                if all(user.permissions.check_entity(e, POLICY_READ) for e in targets):
                    mapped.add((serial, 'custom_'+name))
                    entities.update(targets)
            elif values.get('device_'+name):
                targets = {values['device_'+name], *media_actions.entities(values.get('media_'+name, {}))}
                if all(user.permissions.check_entity(e, POLICY_READ) for e in targets):
                    entities.update(targets)
        changed = asyncio.Event()
        @callback
        def notify(event):
            changed.set()
        cancel = async_track_state_change_event(self.hass, list(entities), notify) if entities else None
        session['watch_event'] = changed
        try:
            # Subscribe before comparing the authorized view. Changes between
            # two long polls, including a changed slot, return immediately.
            now = time.monotonic()
            current = await KeyboardPanelView(self.hass).get(decoded, panel_id)
            if current.status != 200 or hashlib.sha256(current.body).digest() != session.get('watch_snapshot'):
                return
            # A timed-out target may never emit an HA state change.
            deadline = now + 4
            for key,record in panel['pending'].items():
                if record['expires'] > now and (key[0] in entities or key[:2] in mapped):
                    deadline = min(deadline, record['expires'])
            # Some event loops fire timers up to one clock tick early.
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    await asyncio.wait_for(changed.wait(), remaining)
                    break
                except TimeoutError:
                    continue
        finally:
            session.pop('watch_event', None)
            if cancel:
                cancel()
