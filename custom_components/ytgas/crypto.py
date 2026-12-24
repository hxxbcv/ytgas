"""SM2 / SM3 helpers for the 烟台新奥燃气 gateway.

Pure standard library (no third-party deps, no ``cryptography``), because Home
Assistant's runtime has no SM crypto build and the gateway requires SM2 for
request encryption plus SM3 for the request signature.

The implementation follows the public GM/T 0003 / GM/T 0004 standards.  The
client uses :func:`sm2_encrypt` for requests, :func:`sm3` for signatures and
:func:`sm2_decrypt` for gateway responses (the response key is a public
front-end constant, see ``const.RESPONSE_SM2_PRIVATE_KEY``).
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
