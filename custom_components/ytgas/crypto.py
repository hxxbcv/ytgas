"""SM2 / SM3 / SM4 helpers for the 烟台新奥燃气 gateway.

Pure standard library (no third-party deps, no ``cryptography``), because Home
Assistant's runtime has no SM crypto build and the gateway requires SM2 for
request encryption plus SM3 for the request signature.

The implementation is copied from the public GM/T 0003 / GM/T 0004 standards;
the client only needs *encryption* (request) and SM3 hashing (signature).
Response decryption is not guaranteed to be available (see docs/PROTOCOL.md).
"""
from __future__ import annotations

# ---- SM2 curve parameters (GM/T 0003-2012) ----------------------------------
SM2_P = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFF
SM2_A = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFC
SM2_B = 0x28E9FA9E9D9F5E344D5A9E4BCF6509A7F39789F515AB8F92DDBCBD414D940E93
SM2_N = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFF7203DF6B21C6052B53BBF40939D54123
SM2_G = (
    0x32C4AE2C1F1981195F9904466A39C9948FE30BBFF2660BE1715A4589334C74C7,
    0xBC3736A2F4F6779C59BDCEE36B692153D0A9877CC62A474002DF32E52139F0A0,
)

_INF = None  # point at infinity sentinel


def _pt_add(p, q):
    if p is _INF:
        return q
    if q is _INF:
        return p
    x1, y1 = p
    x2, y2 = q
    if x1 == x2 and (y1 + y2) % SM2_P == 0:
        return _INF
    if p == q:
        lam = (3 * x1 * x1 + SM2_A) * pow(2 * y1, -1, SM2_P) % SM2_P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, SM2_P) % SM2_P
    x3 = (lam * lam - x1 - x2) % SM2_P
    y3 = (lam * (x1 - x3) - y1) % SM2_P
    return (x3, y3)


def _pt_mul(p, k: int):
    r = _INF
    while k:
        if k & 1:
            r = _pt_add(r, p)
        p = _pt_add(p, p)
        k >>= 1
    return r


def _decode_point(hexstr: str):
    h = hexstr[2:] if hexstr.startswith("04") else hexstr
    if len(h) != 128:
        raise ValueError("invalid SM2 public key")
    return (int(h[:64], 16), int(h[64:], 16))


def sm3(data: bytes) -> str:
    """SM3 hash of ``data``; returns lowercase hex."""
    def rol(x: int, n: int) -> int:
        n &= 31
        return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF if n else x & 0xFFFFFFFF

    def p0(x: int) -> int:
        return x ^ rol(x, 9) ^ rol(x, 17)

    def p1(x: int) -> int:
        return x ^ rol(x, 15) ^ rol(x, 23)

    msg = bytearray(data)
    bit_len = len(msg) * 8
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += bit_len.to_bytes(8, "big")

    v = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
         0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]
    for off in range(0, len(msg), 64):
        block = msg[off:off + 64]
        w = [0] * 68
        for i in range(16):
            w[i] = int.from_bytes(block[4 * i:4 * i + 4], "big")
        for j in range(16, 68):
            w[j] = p1(w[j - 16] ^ w[j - 9] ^ rol(w[j - 3], 15)) ^ rol(w[j - 13], 7) ^ w[j - 6]
        w1 = [w[j] ^ w[j + 4] for j in range(64)]
        a, b, c, d, e, f, g, h = v
        for j in range(64):
            if j < 16:
                ff = a ^ b ^ c
                gg = e ^ f ^ g
                tj = 0x79CC4519
            else:
                ff = (a & b) | (a & c) | (b & c)
                gg = (e & f) | (~e & g)
                tj = 0x7A879D8A
            ss1 = rol((rol(a, 12) + e + rol(tj, j)) & 0xFFFFFFFF, 7)
            ss2 = ss1 ^ rol(a, 12)
            tt1 = (ff + d + ss2 + w1[j]) & 0xFFFFFFFF
            tt2 = (gg + h + ss1 + w[j]) & 0xFFFFFFFF
            d = c
            c = rol(b, 9)
            b = a
            a = tt1
            h = g
            g = rol(f, 19)
            f = e
            e = p0(tt2)
        v = [(x ^ y) & 0xFFFFFFFF for x, y in zip(v, [a, b, c, d, e, f, g, h])]
    return "".join(f"{x:08x}" for x in v)


def sm2_encrypt(plaintext: bytes, public_key_hex: str) -> str:
    """Encrypt with SM2 (C1C2C3), matching sm-crypto's ``doEncrypt(mode=0)``.

    The output is lowercase hex **without** the ``04`` point prefix: the
    gateway rejects a prefixed value with ``rtnFlag 500`` (the server decrypts
    the raw ``C1 || C2 || C3`` layout).
    """
    import secrets

    pub = _decode_point(public_key_hex)
    while True:
        k = secrets.randbelow(SM2_N - 1) + 1
        c1 = _pt_mul(SM2_G, k)
        s = _pt_mul(pub, k)
        x2 = s[0].to_bytes(32, "big")
        y2 = s[1].to_bytes(32, "big")
        x2y2 = x2 + y2
        t = b""
        ct = 1
        while len(t) < len(plaintext):
            t += bytes.fromhex(sm3(x2y2 + ct.to_bytes(4, "big")))
            ct += 1
        c2 = bytes(a ^ b for a, b in zip(plaintext, t))
        c3 = bytes.fromhex(sm3(x2 + plaintext + y2))
        return (
            c1[0].to_bytes(32, "big").hex()
            + c1[1].to_bytes(32, "big").hex()
            + c2.hex()
            + c3.hex()
        )


def sm2_decrypt(cipher_hex: str, private_key_hex: str) -> bytes:
    """Decrypt SM2 ciphertext produced by sm-crypto / the gateway.

    Layout is ``04`` + C1(64) + C3(32) + C2(n); the legacy C1C2C3 layout is
    accepted as a fallback.
    """
    raw = bytes.fromhex((cipher_hex or "").strip())
    if raw[:1] == b"\x04":
        raw = raw[1:]
    if len(raw) < 96:
        raise ValueError("invalid SM2 ciphertext")
    c1 = _decode_point("04" + raw[:64].hex())
    d = int(private_key_hex, 16)
    point = _pt_mul(c1, d)
    if point is _INF:
        raise ValueError("invalid SM2 point")
    x2 = point[0].to_bytes(32, "big")
    y2 = point[1].to_bytes(32, "big")
    x2y2 = x2 + y2
    body = raw[64:]
    layouts = ((body[32:], body[:32]), (body[:-32], body[-32:]))
    for c2, c3 in layouts:
        t = b""
        ct = 1
        while len(t) < len(c2):
            t += bytes.fromhex(sm3(x2y2 + ct.to_bytes(4, "big")))
            ct += 1
        plain = bytes(a ^ b for a, b in zip(c2, t))
        if bytes.fromhex(sm3(x2 + plain + y2)) == c3:
            return plain
    raise ValueError("SM2 digest mismatch")


class _Sm4:
    """Minimal SM4 (ECB/CBC, PKCS#7) used only to try response decryption."""

    _SBOX = (
        214, 144, 233, 254, 204, 225, 61, 183, 22, 182, 20, 194, 40, 251, 44, 5,
        43, 103, 154, 118, 42, 190, 4, 195, 170, 68, 19, 38, 73, 134, 6, 153,
        156, 66, 80, 244, 145, 239, 152, 122, 51, 84, 11, 67, 237, 207, 172, 98,
        228, 179, 28, 169, 201, 8, 232, 149, 128, 223, 148, 250, 117, 143, 63, 166,
        71, 7, 167, 252, 243, 115, 23, 186, 131, 89, 60, 25, 230, 133, 79, 168,
        104, 107, 129, 178, 113, 100, 218, 139, 248, 235, 15, 75, 112, 86, 157, 53,
        30, 36, 14, 94, 99, 88, 209, 162, 37, 34, 124, 59, 1, 33, 120, 135,
        212, 0, 70, 87, 159, 211, 39, 82, 76, 54, 2, 231, 160, 196, 200, 158,
        234, 191, 138, 210, 64, 199, 56, 181, 163, 247, 242, 206, 249, 97, 21, 161,
        224, 174, 93, 164, 155, 52, 26, 85, 173, 147, 50, 48, 245, 140, 177, 227,
        29, 246, 226, 46, 130, 102, 202, 96, 192, 41, 35, 171, 13, 83, 78, 111,
        213, 219, 55, 69, 222, 253, 142, 47, 3, 255, 106, 114, 109, 108, 91, 81,
        141, 27, 175, 146, 187, 221, 188, 127, 17, 217, 92, 65, 31, 16, 90, 216,
        10, 193, 49, 136, 165, 205, 123, 189, 45, 116, 208, 18, 184, 229, 180, 176,
        137, 105, 151, 74, 12, 150, 119, 126, 101, 185, 241, 9, 197, 110, 198, 132,
        24, 240, 125, 236, 58, 220, 77, 32, 121, 238, 95, 62, 215, 203, 57, 72,
    )
    _FK = (0xA3B1BAC6, 0x56AA3350, 0x677D9197, 0xB27022DC)

    @staticmethod
    def _rol(x: int, n: int) -> int:
        n &= 31
        return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF if n else x & 0xFFFFFFFF

    @classmethod
    def _sbox(cls, x: int) -> int:
        return (
            cls._SBOX[(x >> 24) & 0xFF] << 24
            | cls._SBOX[(x >> 16) & 0xFF] << 16
            | cls._SBOX[(x >> 8) & 0xFF] << 8
            | cls._SBOX[x & 0xFF]
        )

    @classmethod
    def _ck(cls, i: int) -> int:
        v = 0
        for j in range(4):
            v = (v << 8) | (((4 * i + j) * 7) % 256)
        return v

    @classmethod
    def _key_schedule(cls, key: bytes) -> list[int]:
        if len(key) != 16:
            raise ValueError("sm4 key must be 16 bytes")
        k = [int.from_bytes(key[4 * i:4 * i + 4], "big") ^ cls._FK[i] for i in range(4)]
        rk = []
        for i in range(32):
            t = cls._sbox(k[1] ^ k[2] ^ k[3] ^ cls._ck(i))
            t = t ^ cls._rol(t, 13) ^ cls._rol(t, 23)
            k0 = k[0] ^ t
            k = [k[1], k[2], k[3], k0]
            rk.append(k0)
        return rk

    @classmethod
    def _block(cls, block: bytes, rk: list[int]) -> bytes:
        x = [int.from_bytes(block[4 * i:4 * i + 4], "big") for i in range(4)]
        for i in range(32):
            t = cls._sbox(x[1] ^ x[2] ^ x[3] ^ rk[i])
            t = t ^ cls._rol(t, 2) ^ cls._rol(t, 10) ^ cls._rol(t, 18) ^ cls._rol(t, 24)
            x = [x[1], x[2], x[3], x[0] ^ t]
        return b"".join(int(v).to_bytes(4, "big") for v in reversed(x))

    @classmethod
    def decrypt_ecb(cls, data: bytes, key: bytes) -> bytes:
        rk = cls._key_schedule(key)
        out = bytearray()
        for i in range(0, len(data) - len(data) % 16, 16):
            out += cls._block(data[i:i + 16], rk)
        return bytes(out)

    @classmethod
    def decrypt_cbc(cls, data: bytes, key: bytes, iv: bytes) -> bytes:
        rk = cls._key_schedule(key)
        prev = iv
        out = bytearray()
        for i in range(0, len(data) - len(data) % 16, 16):
            block = data[i:i + 16]
            plain = bytes(a ^ b for a, b in zip(cls._block(block, rk), prev))
            out += plain
            prev = block
        return bytes(out)


def _pkcs7_unpad(data: bytes) -> bytes:
    if not data:
        return data
    n = data[-1]
    if n == 0 or n > 16:
        return data
    return data[:-n]


def sm4_decrypt(data: bytes, key: bytes) -> bytes:
    """Try ECB then CBC(zero IV), removing PKCS#7 padding."""
    for fn in (
        lambda d: _Sm4.decrypt_ecb(d, key),
        lambda d: _Sm4.decrypt_cbc(d, key, b"\x00" * 16),
    ):
        try:
            plain = fn(data)
        except Exception:  # noqa: BLE001 - try the next mode
            continue
        unpadded = _pkcs7_unpad(plain)
        if unpadded:
            return unpadded
    raise ValueError("SM4 decrypt failed")
