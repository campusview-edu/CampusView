"""Field encryption for sensitive staff data (standard library only).

The server must run without extra packages, and the standard library has no AES, so this
uses a well-known construction built from HMAC-SHA256 only:

* keystream  = HMAC-SHA256(enc_key, nonce || counter) blocks, XORed with the plaintext
* tag        = HMAC-SHA256(mac_key, 'cv1' || nonce || ciphertext)  (encrypt-then-MAC)

enc_key and mac_key are derived from one 32-byte master key. Every value gets a fresh
16-byte random nonce, so equal values never look equal in the database.

The master key lives in its own file (runtime/campus.key by default), never inside the
SQLite database, so a copied database or backup alone cannot be read. On Windows the file is
additionally sealed with DPAPI for the Windows account that runs the server. Keep a copy of
the key somewhere safe with tools/key-export.py; without it the sensitive fields cannot be
read again.
"""
import base64
import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

VERSION = b'cv1'
PREFIX = 'cv1:'
NONCE = 16
TAG = 32
FILE_PLAIN = b'CVKEY1\n'
FILE_DPAPI = b'CVKEY1-DPAPI\n'


class VaultError(Exception):
    """The key is missing or wrong, or a value was changed outside CampusView."""


# ------------------------------------------------------------------ DPAPI (Windows only)
def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    entropy_raw = b'CampusView key'
    ebuf = ctypes.create_string_buffer(entropy_raw, len(entropy_raw))
    entropy = Blob(len(entropy_raw), ctypes.cast(ebuf, ctypes.POINTER(ctypes.c_char)))
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    # Both calls take (in, description, entropy, reserved, prompt, flags=UI_FORBIDDEN, out).
    if not fn(ctypes.byref(src), None, ctypes.byref(entropy), None, None, 0x01, ctypes.byref(out)):
        raise VaultError('Windows 보안 저장소(DPAPI)로 키를 처리하지 못했습니다.')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _seal(key):
    if sys.platform == 'win32':
        try:
            return FILE_DPAPI + base64.b64encode(_dpapi(key, True)) + b'\n'
        except (OSError, AttributeError, VaultError):
            pass
    return FILE_PLAIN + base64.b64encode(key) + b'\n'


def _unseal(raw):
    head, _, body = raw.partition(b'\n')
    head += b'\n'
    try:
        data = base64.b64decode(body.strip(), validate=True)
    except ValueError:
        raise VaultError('암호화 키 파일 형식이 올바르지 않습니다.') from None
    if head == FILE_DPAPI:
        if sys.platform != 'win32':
            raise VaultError('이 키 파일은 Windows에서 만든 것이라 이 컴퓨터에서 열 수 없습니다.')
        data = _dpapi(data, False)
    elif head != FILE_PLAIN:
        raise VaultError('암호화 키 파일 형식이 올바르지 않습니다.')
    if len(data) != 32:
        raise VaultError('암호화 키 길이가 올바르지 않습니다.')
    return data


def read_key_file(path):
    return _unseal(Path(path).read_bytes())


def write_key_file(path, key, sealed=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(_seal(key) if sealed else FILE_PLAIN + base64.b64encode(key) + b'\n')
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    os.replace(tmp, path)


# ------------------------------------------------------------------ cipher
class Vault:
    def __init__(self, key):
        if not isinstance(key, bytes) or len(key) != 32:
            raise VaultError('암호화 키 길이가 올바르지 않습니다.')
        self._enc = hmac.new(key, b'campusview enc', hashlib.sha256).digest()
        self._mac = hmac.new(key, b'campusview mac', hashlib.sha256).digest()
        self.fingerprint = hashlib.sha256(b'campusview id' + key).hexdigest()[:16]

    def _stream(self, nonce, n):
        out = bytearray()
        counter = 0
        while len(out) < n:
            out += hmac.new(self._enc, nonce + counter.to_bytes(8, 'big'), hashlib.sha256).digest()
            counter += 1
        return bytes(out[:n])

    def encrypt(self, text):
        if text is None:
            return None
        data = text.encode('utf-8')
        nonce = secrets.token_bytes(NONCE)
        ct = bytes(a ^ b for a, b in zip(data, self._stream(nonce, len(data))))
        tag = hmac.new(self._mac, VERSION + nonce + ct, hashlib.sha256).digest()
        return PREFIX + base64.b64encode(nonce + ct + tag).decode('ascii')

    def decrypt(self, token):
        if token is None:
            return None
        if not isinstance(token, str) or not token.startswith(PREFIX):
            raise VaultError('암호화된 값이 아닙니다.')
        try:
            raw = base64.b64decode(token[len(PREFIX):], validate=True)
        except ValueError:
            raise VaultError('암호화된 값이 손상되었습니다.') from None
        if len(raw) < NONCE + TAG:
            raise VaultError('암호화된 값이 손상되었습니다.')
        nonce, ct, tag = raw[:NONCE], raw[NONCE:-TAG], raw[-TAG:]
        if not hmac.compare_digest(tag, hmac.new(self._mac, VERSION + nonce + ct, hashlib.sha256).digest()):
            raise VaultError('암호화 키가 다르거나 값이 손상되었습니다.')
        return bytes(a ^ b for a, b in zip(ct, self._stream(nonce, len(ct)))).decode('utf-8')


def open_vault(path, has_encrypted_data):
    """Load the key, or create one when nothing has been encrypted yet.

    Returns (vault, problem). A missing key while encrypted data exists is a problem, not a
    reason to make a new key: a new key would make the old values unreadable for good.
    """
    path = Path(path)
    if path.exists():
        try:
            return Vault(read_key_file(path)), None
        except (VaultError, OSError) as e:
            return None, str(e)
    if has_encrypted_data:
        return None, '암호화 키 파일이 없습니다. 따로 보관한 키를 tools/key-import.py로 복원하세요.'
    key = secrets.token_bytes(32)
    write_key_file(path, key)
    return Vault(key), None
