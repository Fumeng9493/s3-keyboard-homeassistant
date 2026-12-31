"""Public verification of manufacturer device certificates and nonce proofs."""
import base64, hashlib, json, re
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, utils
from cryptography.exceptions import InvalidSignature

CERT_DOMAIN=b'DialtaroKeyX1/device-certificate/v1\x00'
PROOF_DOMAIN=b'DialtaroKeyX1/device-proof/v1\x00'
SERIAL=re.compile(r'DialtaroKeyX1-[0-9A-F]{12}\Z')

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')

def decode64(value,limit):
    if not isinstance(value,str) or len(value)>4*((limit+2)//3):raise ValueError('Invalid encoded field')
    raw=base64.b64decode(value,validate=True)
    if len(raw)>limit:raise ValueError('Encoded field too large')
    return raw

def verify_certificate(certificate, root_pem, serial=None):
    if not isinstance(certificate,dict) or set(certificate)!={'body','signature'}:raise ValueError('Invalid device certificate')
    body=decode64(certificate['body'],512);signature=decode64(certificate['signature'],384)
    if len(signature)!=384:raise ValueError('Invalid certificate signature')
    root=serialization.load_pem_public_key(root_pem)
    root.verify(signature,CERT_DOMAIN+body,padding.PSS(mgf=padding.MGF1(hashes.SHA256()),salt_length=32),hashes.SHA256())
    payload=json.loads(body)
    if not isinstance(payload,dict) or canonical(payload)!=body:raise ValueError('Noncanonical device certificate')
    if set(payload)!={'v','serial','model','hw','sign','update'} or payload['v']!=1 or payload['model']!='DialtaroKeyX1':raise ValueError('Wrong certificate type')
    if not isinstance(payload['serial'],str) or not SERIAL.fullmatch(payload['serial']) or serial is not None and serial!=payload['serial']:raise ValueError('Device serial mismatch')
    if not isinstance(payload['hw'],str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,16}',payload['hw']):raise ValueError('Hardware revision missing')
    for field in ('sign','update'):
        point=decode64(payload[field],65)
        if len(point)!=65:raise ValueError('Invalid device public key')
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),point)
    return payload,hashlib.sha256(body).hexdigest()

def verify_proof(proof, root_pem, serial, nonce):
    if not isinstance(proof,dict) or set(proof)!={'certificate','signature'} or len(nonce)!=32:raise ValueError('Invalid device proof')
    payload,fingerprint=verify_certificate(proof['certificate'],root_pem,serial)
    signature=decode64(proof['signature'],64)
    if len(signature)!=64:raise ValueError('Invalid proof signature')
    key=ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),decode64(payload['sign'],65))
    der=utils.encode_dss_signature(int.from_bytes(signature[:32],'big'),int.from_bytes(signature[32:],'big'))
    key.verify(der,PROOF_DOMAIN+nonce,ec.ECDSA(hashes.SHA256()))
    return fingerprint
