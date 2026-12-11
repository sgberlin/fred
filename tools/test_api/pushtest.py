# makes a browser-like subscription, has PHP encrypt and sign, then decrypts and verifies here (RFC 8291 / 8292)
import base64, json, os, subprocess, struct
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
b64u = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
d64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
ua = ec.generate_private_key(ec.SECP256R1()); ua_pub = ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
auth = os.urandom(16)
API = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "site", "api")
php = r'''<?php require "API/lib.php"; require "API/push.php";
$b = push_encrypt($argv[1], $argv[2], $argv[3]); echo json_encode(["body" => base64_encode($b), "hdr" => vapid_header("https://fcm.googleapis.com/fcm/send/abc"), "pub" => vapid()["pub"]]);'''
open("/tmp/pushtest.php", "w").write(php.replace("API", API))
r = json.loads(subprocess.check_output(["php", "/tmp/pushtest.php", "Hello Keel ✓", b64u(ua_pub), b64u(auth)], env={**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php"}))
body = base64.b64decode(r["body"])
salt, rs, idlen = body[:16], struct.unpack(">I", body[16:20])[0], body[20]; as_pub = body[21:21 + idlen]; ct = body[21 + idlen:]
shared = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\0" + ua_pub + as_pub).derive(shared)
cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(ikm)
nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(ikm)
pt = AESGCM(cek).decrypt(nonce, ct, None)
print("decrypted:", pt[:-1].decode(), "| padding ok:", pt[-1] == 2, "| rs", rs)
t = r["hdr"].split("t=")[1].split(",")[0]; h, c, s = t.split(".")
pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), d64(r["pub"]))
sig = d64(s); pub.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")), f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))
print("VAPID JWT signature valid; claims:", json.loads(d64(c)))
