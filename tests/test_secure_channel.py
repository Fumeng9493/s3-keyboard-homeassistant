"""Crypto, replay and permission regression tests for the anonymous endpoint."""
import asyncio, importlib, json, secrets, sys, time, types, unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
import base64,hashlib
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa,ec,padding,utils
sys.path.insert(0,str(Path(__file__).parent))
import test_plugin as fixture
secure=importlib.import_module('c5_keyboard_test.secure_channel')
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

class SecureTests(fixture.HandlerTests):
 @classmethod
 def setUpClass(cls):
  cls.root_key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
  cls.identity_key=ec.generate_private_key(ec.SECP256R1())
  cls.public=cls.root_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
 async def asyncSetUp(self):
  await super().asyncSetUp()
  self.serial='DialtaroKeyX1-0123456789AB';self.panel='panel1';self.key=secrets.token_bytes(32)
  self.user.is_active=True;self.user.is_admin=True
  self.hass.auth=types.SimpleNamespace(async_get_user=AsyncMock(return_value=self.user))
  self.state=self.hass.data['c5_keyboard']['entries'][self.panel]['secure_links']
  self.state.links[self.serial]={'key':self.key.hex(),'user_id':self.user.id}
  self.secure=secure.SecureView(self.hass)
 async def packet(self,body=None):
  response=await self.secure.get(None,self.panel,self.serial);self.assertEqual(response.status,200)
  challenge=response.body;nonce=secrets.token_bytes(12)
  body=body or {'op':'read','slot':1,'compact':True}
  cipher=AESGCM(self.key)
  encrypted=cipher.encrypt(nonce,json.dumps(body).encode(),secure.aad(b'Q',self.panel,self.serial,challenge,nonce))
  return b'\x01'+challenge+nonce+encrypted,challenge,nonce
 def decode(self,response,challenge,nonce):
  plain=AESGCM(self.key).decrypt(response.body[:12],response.body[12:],secure.aad(b'R',self.panel,self.serial,challenge,nonce))
  return int.from_bytes(plain[:2],'big'),json.loads(plain[2:])
 async def test_secure_read(self):
  packet,c,n=await self.packet();response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  status,data=self.decode(response,c,n);self.assertEqual(status,200);self.assertEqual(len(data['slots']),1)
  self.assertNotIn(b'climate.ac',response.body)
 async def test_secure_control_replay(self):
  packet,c,n=await self.packet({'op':'control','slot':2,'option':'brightness','delta':1})
  first=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(self.decode(first,c,n)[0],200)
  second=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(second.status,401);self.assertEqual(self.hass.services.async_call.call_count,1)
 async def test_secure_concurrent_replay(self):
  packet,c,n=await self.packet({'op':'control','slot':2,'option':'brightness','delta':1})
  responses=await asyncio.gather(*(self.secure.post(fixture.Request(None,packet),self.panel,self.serial) for _ in range(3)))
  self.assertEqual(sorted(r.status for r in responses),[200,401,401]);self.assertEqual(self.hass.services.async_call.call_count,1)
 async def test_secure_tamper(self):
  packet,c,n=await self.packet();packet=packet[:-1]+bytes([packet[-1]^1])
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
  self.hass.services.async_call.assert_not_called()
 async def test_secure_expired(self):
  packet,c,n=await self.packet();r=self.state.challenges[c];self.state.challenges[c]=(time.monotonic()-31,*r[1:])
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
 async def test_secure_restart(self):
  packet,c,n=await self.packet();self.state.challenges.clear()
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
 async def test_secure_permission(self):
  self.permissions.check_entity=lambda e,p:p!='control'
  packet,c,n=await self.packet({'op':'control','slot':2,'option':'brightness','delta':1})
  response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(self.decode(response,c,n)[0],403);self.hass.services.async_call.assert_not_called()
 async def test_secure_disabled_user(self):
  self.user.is_active=False;packet,c,n=await self.packet()
  response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(int.from_bytes(AESGCM(self.key).decrypt(response.body[:12],response.body[12:],secure.aad(b'R',self.panel,self.serial,c,n))[:2],'big'),403)
 async def test_secure_wrong_binding(self):
  packet,c,n=await self.packet()
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),'other',self.serial)).status,404)
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,'DialtaroKeyX1-FFFFFFFFFFFF')).status,401)
 async def test_secure_rotation(self):
  packet,c,n=await self.packet();self.state.links[self.serial]={'key':secrets.token_hex(32),'user_id':self.user.id}
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
 async def test_secure_limits(self):
  self.assertEqual((await self.secure.post(fixture.Request(None,b'x'*4097),self.panel,self.serial)).status,401)
  self.assertEqual((await self.secure.get(None,self.panel,self.serial)).status,200)
  responses=[await self.secure.get(None,self.panel,self.serial) for _ in range(10)]
  self.assertIn(429,[r.status for r in responses]);self.assertLessEqual(len(self.state.challenges),2)
 async def test_secure_provision_admin(self):
  self.user.is_admin=False
  r=await secure.ProvisionView(self.hass).post(fixture.Request(self.user,{'serial':self.serial}),self.panel)
  self.assertEqual(r.status,403)
 async def test_secure_provision_revoke(self):
  self.hass.config_entries.async_update_entry=lambda *a,**k:None
  view=secure.ProvisionView(self.hass)
  r=await view.post(fixture.Request(self.user,{'serial':self.serial}),self.panel)
  self.assertTrue(json.loads(r.body)['bundle'].startswith('DKX2:'+self.serial+':panel1:'))
  r=await view.post(fixture.Request(self.user,{'serial':self.serial,'action':'revoke'}),self.panel)
  self.assertTrue(json.loads(r.body)['revoked']);self.assertNotIn(self.serial,self.state.links)
 async def test_forgery_does_not_consume_valid_challenge(self):
  packet,c,n=await self.packet();bad=packet[:-1]+bytes([packet[-1]^1])
  self.assertEqual((await self.secure.post(fixture.Request(None,bad),self.panel,self.serial)).status,401)
  response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(self.decode(response,c,n)[0],200)
 async def test_failed_persistence_preserves_old_key_and_challenge(self):
  packet,c,n=await self.packet();old=self.state.links[self.serial]
  self.state.store.async_save=AsyncMock(side_effect=OSError('disk unavailable'))
  for action in ('create','revoke'):
   response=await secure.ProvisionView(self.hass).post(fixture.Request(self.user,{'serial':self.serial,'action':action}),self.panel)
   self.assertEqual(response.status,503);self.assertIs(self.state.links[self.serial],old)
   self.assertIn(c,self.state.challenges);self.assertEqual(self.state.audit,[])
 async def test_audit_and_list_never_expose_keys(self):
  view=secure.ProvisionView(self.hass)
  response=await view.post(fixture.Request(self.user,{'serial':self.serial}),self.panel)
  key=json.loads(response.body)['bundle'].split(':')[-1]
  listed=await view.get(fixture.Request(self.user),self.panel)
  self.assertNotIn(key,listed.text);self.assertNotIn(self.key.hex(),listed.text)
  self.assertEqual(json.loads(listed.body)['audit'][-1]['action'],'rotate')
  self.user.is_admin=False;self.assertEqual((await view.get(fixture.Request(self.user),self.panel)).status,403)
 async def test_encrypted_only_denies_legacy_but_keeps_secure_channel(self):
  view=secure.ProvisionView(self.hass)
  r=await view.post(fixture.Request(self.user,{'action':'policy','encrypted_only':True}),self.panel)
  self.assertEqual(r.status,400)
  self.assertEqual((await self.view.get({},self.panel)).status,403)
  self.assertEqual((await self.view.post({},self.panel)).status,403)
  packet,c,n=await self.packet();r=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  self.assertEqual(self.decode(r,c,n)[0],200)
 async def test_policy_rejects_invalid_and_missing_pairing(self):
  view=secure.ProvisionView(self.hass)
  for value in ('true',1,None):
   r=await view.post(fixture.Request(self.user,{'action':'policy','encrypted_only':value}),self.panel)
   self.assertEqual(r.status,400)
  self.state.links.clear()
  self.assertEqual((await view.post(fixture.Request(self.user,{'action':'policy','encrypted_only':True}),self.panel)).status,400)
 async def test_old_store_migration_and_audit_limit(self):
  save=AsyncMock();state=secure.LinkState(types.SimpleNamespace(async_save=save),{self.serial:{'key':self.key.hex(),'user_id':'u1'}})
  for i in range(135):await state.commit(state.links,'rotate',self.serial,'u1')
  restored=secure.LinkState(None,save.call_args.args[0]);self.assertEqual(len(restored.audit),128)
  self.assertEqual(restored.links[self.serial]['key'],self.key.hex());self.assertTrue(restored.encrypted_only)
 async def identity_packet(self,payload=None,serial=None):
  payload=json.dumps(payload or {'op':'read','slot':1,'compact':True},separators=(',',':'))
  response=await self.secure.get(None,self.panel,self.serial);challenge=response.body;nonce=secrets.token_bytes(12)
  ad=secure.aad(b'Q',self.panel,self.serial,challenge,nonce)
  point=base64.b64encode(self.identity_key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)).decode()
  record={'v':1,'serial':serial or self.serial,'model':'DialtaroKeyX1','hw':'V1.2','sign':point,'update':point}
  body=json.dumps(record,sort_keys=True,separators=(',',':')).encode()
  cert_signature=self.root_key.sign(b'DialtaroKeyX1/device-certificate/v1\0'+body,padding.PSS(mgf=padding.MGF1(hashes.SHA256()),salt_length=32),hashes.SHA256())
  digest=hashlib.sha256(ad+payload.encode()).digest()
  r,s=utils.decode_dss_signature(self.identity_key.sign(b'DialtaroKeyX1/device-proof/v1\0'+digest,ec.ECDSA(hashes.SHA256())))
  proof={'certificate':{'body':base64.b64encode(body).decode(),'signature':base64.b64encode(cert_signature).decode()},'signature':base64.b64encode(r.to_bytes(32,'big')+s.to_bytes(32,'big')).decode()}
  wrapper={'payload':payload,'identity':proof}
  def encode(value):return b'\x01'+challenge+nonce+AESGCM(self.key).encrypt(nonce,json.dumps(value,separators=(',',':')).encode(),ad)
  return encode(wrapper),challenge,nonce,wrapper,encode
 async def test_manufacturer_required_rejects_key_only(self):
  self.state.links[self.serial]['identity_required']=True
  packet,c,n=await self.packet()
  self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
 async def test_saved_labels(self):
  self.hass.config_entries.async_update_entry=lambda entry,options:setattr(entry,'options',options)
  body={'op':'labels','compact':False,'slot':1,'name':'Room','labels':{'power':'客厅总开关'}}
  packet,c,n,_,_=await self.identity_packet(body)
  with patch.object(secure,'PUBLIC_KEY',self.public):
   response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
   self.assertEqual(self.decode(response,c,n)[0],200)
  self.assertEqual(self.entry.options['keyboard_profiles'][self.serial]['labels_1']['power'],'客厅总开关')
  self.assertNotIn('labels_1',self.entry.options)
  for label in ('Switch','客厅电源开关'):
   packet,c,n,_,_=await self.identity_packet(dict(body,labels={'power':label}))
   with patch.object(secure,'PUBLIC_KEY',self.public):
    response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
    self.assertEqual(self.decode(response,c,n)[0],400)
  for icon,status in [('light',200),('invalid',400)]:
   packet,c,n,_,_=await self.identity_packet({'op':'labels','slot':1,'icon':icon,'compact':False})
   with patch.object(secure,'PUBLIC_KEY',self.public):
    response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
    self.assertEqual(self.decode(response,c,n)[0],status)
  profile=self.entry.options['keyboard_profiles'][self.serial]
  self.assertEqual(profile['alias_1'],'Room')
  self.assertEqual(profile['icon_1'],'light')
  self.assertEqual(profile['labels_1']['power'],'客厅总开关')
  self.assertNotIn('icon_1',self.entry.options)
  self.assertEqual((await self.view.get({},self.panel)).status,403)
  self.assertEqual((await secure.ProvisionView(self.hass).post(fixture.Request(self.user,{'action':'policy','encrypted_only':False}),self.panel)).status,400)
 async def test_manufacturer_proof_and_replay(self):
  self.state.links[self.serial]['identity_required']=True
  packet,c,n,wrapper,encode=await self.identity_packet()
  with patch.object(secure,'PUBLIC_KEY',self.public):
   response=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
   self.assertEqual(self.decode(response,c,n)[0],200)
   self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
 async def test_identity_cannot_sign_one_operation_then_execute_another(self):
  packet,c,n,wrapper,encode=await self.identity_packet()
  wrapper['payload']=json.dumps({'op':'control','slot':2,'option':'power','value':False})
  with patch.object(secure,'PUBLIC_KEY',self.public):self.assertEqual((await self.secure.post(fixture.Request(None,encode(wrapper)),self.panel,self.serial)).status,401)
  self.hass.services.async_call.assert_not_called()
 async def test_wrong_unit_or_wrong_manufacturer_rejected(self):
  for wrong_serial in (None,'DialtaroKeyX1-FFFFFFFFFFFF'):
   packet,c,n,wrapper,encode=await self.identity_packet(serial=wrong_serial)
   if wrong_serial:
    with patch.object(secure,'PUBLIC_KEY',self.public):self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)
   else:self.assertEqual((await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)).status,401)


 async def open_fast(self,role='desktop'):
  packet,c,n,_,_=await self.identity_packet({'op':'read','slot':1,'session':role})
  with patch.object(secure,'PUBLIC_KEY',self.public):
   r=await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
  raw=AESGCM(self.key).decrypt(r.body[:12],r.body[12:],secure.aad(b'R',self.panel,self.serial,c,n))
  self.assertEqual(raw[:6],b'\x00\xc8SES2')
  self.assertTrue(json.loads(raw[70:])['slots'])
  return raw[6:38],AESGCM(raw[38:70])
 def message(self,pair,body,i=1):
  sid,cipher=pair
  nonce=(b'QMON' if body['op']=='watch' else b'QCMD')+i.to_bytes(8,'big')
  return b'\x02'+sid+nonce+cipher.encrypt(nonce,json.dumps(body).encode(),secure.aad(b'Q',self.panel,self.serial,sid,nonce))
 async def send_fast(self,packet):
  return await self.secure.post(fixture.Request(None,packet),self.panel,self.serial)
 async def test_fast_control(self):
  pair=await self.open_fast()
  packet=self.message(pair,{'op':'control','slot':2,'option':'brightness','delta':1})
  self.assertEqual((await self.send_fast(packet[:-1]+bytes([packet[-1]^1]))).status,401)
  response=await self.send_fast(packet)
  raw=pair[1].decrypt(response.body[:12],response.body[12:],secure.aad(b'R',self.panel,self.serial,pair[0],packet[33:45]))
  self.assertTrue(json.loads(raw[2:])['accepted'])
  self.assertEqual((await self.send_fast(packet)).status,401)
  self.assertEqual(self.hass.services.async_call.call_count,1)
 async def test_fast_roles_and_revocation(self):
  pc=await self.open_fast()
  kb=await self.open_fast('keyboard')
  self.assertEqual((await self.send_fast(self.message(pc,{'op':'close'}))).status,200)
  self.assertEqual((await self.send_fast(self.message(pc,{'op':'read'},2))).status,401)
  self.assertEqual((await self.send_fast(self.message(kb,{'op':'read'}))).status,200)
  await self.state.commit({},'revoke',self.serial,self.user.id)
  self.assertFalse(self.state.sessions)
  self.assertEqual((await self.send_fast(self.message(kb,{'op':'read'},2))).status,401)
 async def test_fast_expiry(self):
  for field in ('active','born'):
   pair=await self.open_fast()
   self.state.sessions[pair[0]][field]-=1000
   self.assertEqual((await self.send_fast(self.message(pair,{'op':'read'}))).status,401)
 async def test_fast_watch_independent(self):
  pair=await self.open_fast()
  event=asyncio.Event()
  async def wait(*args):await event.wait()
  with patch.object(self.secure,'wait_change',wait):
   task=asyncio.create_task(self.send_fast(self.message(pair,{'op':'watch','slot':1})))
   await asyncio.sleep(0)
   self.assertFalse(task.done())
   self.assertEqual((await self.send_fast(self.message(pair,{'op':'read'}))).status,200)
   event.set()
   self.assertEqual((await task).status,200)
 async def test_fast_event_subscription(self):
  pair=await self.open_fast()
  helper=types.ModuleType('homeassistant.helpers.event')
  unsub=[]
  def listen(hass,entities,callback):
   self.assertIn('climate.ac',entities)
   callback(None)
   return lambda:unsub.append(True)
  helper.async_track_state_change_event=listen
  with patch.dict(sys.modules,{'homeassistant.helpers.event':helper}),patch.object(sys.modules['homeassistant.core'],'callback',lambda fn:fn,create=True):
   self.assertEqual((await self.send_fast(self.message(pair,{'op':'watch','slot':1,'compact':True}))).status,200)
  self.assertEqual(unsub,[True])
 def listeners(self, active):
  helper=types.ModuleType('homeassistant.helpers.event')
  def listen(hass,entities,callback):
   active[callback]=set(entities)
   return lambda:active.pop(callback)
  helper.async_track_state_change_event=listen
  return patch.dict(sys.modules,{'homeassistant.helpers.event':helper})
 async def watch(self,pair,index,**kwargs):
  packet=self.message(pair,dict(op='watch',slot=2,**kwargs),index)
  response=await self.send_fast(packet)
  self.assertEqual(response.status,200)
  raw=pair[1].decrypt(response.body[:12],response.body[12:],secure.aad(b'R',self.panel,self.serial,pair[0],packet[33:45]))
  self.assertEqual(raw[:2],b'\x00\xc8')
  return json.loads(raw[2:])
 async def test_watch_catches_changes_between_subscriptions(self):
  pair=await self.open_fast('keyboard');listeners={}
  with self.listeners(listeners):
   await self.watch(pair,1,preload=True)
   self.states['light.lamp'].attrs['brightness']=153
   data=await asyncio.wait_for(self.watch(pair,2),1)
   self.assertEqual(data['slots'][0]['controls'][1]['value'],60)
   self.assertFalse(listeners)
   task=asyncio.create_task(self.watch(pair,3))
   await asyncio.sleep(0)
   self.assertFalse(task.done())
   self.assertEqual(list(listeners.values()),[{'light.lamp'}])
   next(iter(listeners))(None)
   await asyncio.wait_for(task,1)
   self.assertFalse(listeners)
 async def test_watch_wakes_on_control_and_expiration_without_events(self):
  pair=await self.open_fast();listeners={}
  with self.listeners(listeners):
   await self.watch(pair,1,preload=True)
   task=asyncio.create_task(self.watch(pair,2))
   await asyncio.sleep(0)
   self.assertTrue(listeners)
   packet=self.message(pair,dict(op='control',slot=2,option='brightness',value=65))
   self.assertEqual((await self.send_fast(packet)).status,200)
   await asyncio.wait_for(task,1)  # Old watch may be discarded by the client.
   data=await asyncio.wait_for(self.watch(pair,3),1)
   self.assertEqual(data['slots'][0]['controls'][1]['requested_value'],65)
   pending=self.hass.data['c5_keyboard']['entries'][self.panel]['pending']
   pending[('light.lamp','brightness')]['expires']=time.monotonic()+.05
   data=await asyncio.wait_for(self.watch(pair,4),1)
   brightness=data['slots'][0]['controls'][1]
   self.assertNotIn('pending',brightness);self.assertEqual(brightness['value'],50)
   self.assertFalse(listeners);self.assertFalse(pending)
 async def test_watch_revoked_entity_permissions_and_cleanup(self):
  pair=await self.open_fast();listeners={}
  with self.listeners(listeners):
   await self.watch(pair,1,preload=True,compact=False)
   self.permissions.check_entity=lambda e,p:e!='climate.ac'
   data=await asyncio.wait_for(self.watch(pair,2,compact=False),1)
   self.assertNotIn('controls',data['slots'][0])
   task=asyncio.create_task(self.watch(pair,3,compact=False))
   await asyncio.sleep(0)
   self.assertEqual(list(listeners.values()),[{'light.lamp'}])
   task.cancel()
   with self.assertRaises(asyncio.CancelledError):
    await task
   self.assertFalse(listeners)
   self.assertNotIn('watch_event',self.state.sessions[pair[0]])
   self.assertFalse(self.state.sessions[pair[0]]['watching'])

if __name__=='__main__':unittest.main(verbosity=2)
