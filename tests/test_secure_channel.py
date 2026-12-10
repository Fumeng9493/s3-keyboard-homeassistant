"""Crypto, replay and permission regression tests for the anonymous endpoint."""
import asyncio, importlib, json, secrets, sys, time, types, unittest
from pathlib import Path
from unittest.mock import AsyncMock
sys.path.insert(0,str(Path(__file__).parent))
import test_plugin as fixture
secure=importlib.import_module('c5_keyboard_test.secure_channel')
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

class SecureTests(fixture.HandlerTests):
 async def asyncSetUp(self):
  await super().asyncSetUp()
  self.serial='DialtaroKeyX1-58E6C5744F64';self.panel='panel1';self.key=secrets.token_bytes(32)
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
  self.assertTrue(json.loads(r.body)['bundle'].startswith('DKX1:'+self.serial+':panel1:'))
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
  self.assertEqual(r.status,200)
  self.assertEqual((await self.view.get(fixture.Request(self.user),self.panel)).status,403)
  self.assertEqual((await self.view.post(fixture.Request(self.user,{'slot':2,'option':'power','value':False}),self.panel)).status,403)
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
  self.assertEqual(restored.links[self.serial]['key'],self.key.hex());self.assertFalse(restored.encrypted_only)

if __name__=='__main__':unittest.main(verbosity=2)
