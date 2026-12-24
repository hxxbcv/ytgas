"""Cloud API client for 烟台新奥燃气 (Yantai Xinao Gas) H5 微营业厅.

The gateway (``https://api.ytgas.com/gateway.do``) speaks its own envelope:

* request: form POST with ``app_id`` / ``method`` / ``sign_type=token`` /
  ``encryptData`` (SM2-encrypted JSON) / ``sign`` (SM3 hex of encryptData);
  the SM-encrypted body also carries ``biz_content`` + ``app_id``;
* response: JSON, usually ``{"content": {"encryptData": "<hex>"}, "ret_code":
  200, "ret_msg": "SUCCESS"}``.  ``content`` is occasionally a JSON *string*
  (e.g. the 5026 "后端服务未找到" error); both shapes are handled.

Response decryption is best-effort (see docs/PROTOCOL.md): the front end calls
``doDecrypt`` with a value that is not a usable SM2 private key, so a plaintext
response body may not be recoverable in every situation.  The client therefore
degrades gracefully: when decryption fails the raw ``encryptData`` is kept and
the call is treated as "accepted" rather than "failed".
"""
from __future__ import annotations

import json
import logging
import urllib.parse
from typing import Any

try:  # aiohttp is provided by Home Assistant at runtime
    import aiohttp
except ImportError:  # pragma: no cover - offline unit tests
    aiohttp = None

try:
    from .const import (
        APP_ID,
        CARD_TYPE,
        GATEWAY_URL,
        METHOD_BILL_DETAIL,
        METHOD_CHECK_LOGIN,
        METHOD_LOGIN,
        METHOD_LOGOUT,
        METHOD_METER_READING,
        METHOD_METER_TREND,
        METHOD_PAYMENT_RECORD,
        METHOD_SEND_SMS_LOGIN,
        METHOD_USER_CARD_INFO,
        METHOD_USER_CARD_LIST,
        METHOD_USER_INFO,
        METHOD_VERSION,
        REGISTER_TYPE,
        RESPONSE_SM4_KEY,
        RTN_ACCOUNT_DISABLED,
        RTN_NEED_AGREEMENT,
        RTN_NOT_LOGGED_IN,
        RTN_SMS_SENT,
        RTN_SUCCESS,
        SM2_PUBLIC_KEY,
        TASK_SOURCE,
    )
    from .crypto import sm2_encrypt, sm3, sm4_decrypt
except ImportError:  # pragma: no cover - standalone scripts
    from const import (  # type: ignore[no-redef]
        APP_ID,
        CARD_TYPE,
        GATEWAY_URL,
        METHOD_BILL_DETAIL,
        METHOD_CHECK_LOGIN,
        METHOD_LOGIN,
        METHOD_LOGOUT,
        METHOD_METER_READING,
        METHOD_METER_TREND,
        METHOD_PAYMENT_RECORD,
        METHOD_SEND_SMS_LOGIN,
        METHOD_USER_CARD_INFO,
        METHOD_USER_CARD_LIST,
        METHOD_USER_INFO,
        METHOD_VERSION,
        REGISTER_TYPE,
        RESPONSE_SM4_KEY,
        RTN_ACCOUNT_DISABLED,
        RTN_NEED_AGREEMENT,
        RTN_NOT_LOGGED_IN,
        RTN_SMS_SENT,
        RTN_SUCCESS,
        SM2_PUBLIC_KEY,
        TASK_SOURCE,
    )
    from crypto import sm2_encrypt, sm3, sm4_decrypt  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)


async def _read_error_body(resp: Any) -> str:
    """Redact an error body before it reaches logs/exceptions."""
    try:
        text = await resp.text()
    except Exception:  # noqa: BLE001 - best-effort only
        return ""
    import re

    text = re.sub(r"1\d{10}", "1**********", text)
    for key in ("accessToken", "authToken", "token", "phone", "mobile"):
        text = re.sub(
            rf'("{key}"\s*:\s*")[^"]*(")',
            r"\1**redacted**\2",
            text,
            flags=re.IGNORECASE,
        )
    return text[:600]


class YtGasError(Exception):
    """Base error."""


class YtGasAuthError(YtGasError):
    """Token invalid / expired / account disabled."""


class YtGasApiError(YtGasError):
    """Remote returned a business error (ret_code or rtnFlag)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _sm4_key() -> bytes | None:
    """16-byte SM4 key derived from the front-end symmetric key constant."""
    raw = (RESPONSE_SM4_KEY or "")[:32]
    if len(raw) != 32:
        return None
    try:
        return bytes.fromhex(raw)
    except ValueError:
        return None


def decrypt_content(encrypt_data: str) -> dict[str, Any] | None:
    """Best-effort response decryption.

    The front end does ``doDecrypt(encryptData.substr(2))`` with an SM4-like
    key.  We try SM4 (ECB, then CBC/zero IV) and return ``None`` when the
    ciphertext cannot be decoded — callers keep the raw value instead.
    """
    if not encrypt_data:
        return None
    key = _sm4_key()
    if key is None:
        return None
    candidates = [encrypt_data]
    if encrypt_data.startswith("04") and len(encrypt_data) > 2:
        candidates.append(encrypt_data[2:])
    for cand in candidates:
        try:
            raw = bytes.fromhex(cand)
        except ValueError:
            continue
        if len(raw) < 16 or len(raw) % 16:
            continue
        try:
            plain = sm4_decrypt(raw, key)
            parsed = json.loads(plain.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def parse_rtn(body: dict[str, Any]) -> tuple[str, str, Any]:
    """Extract ``(rtnFlag, rtnMsg, rtnData)`` from a decoded content dict."""
    if not isinstance(body, dict):
        return "", "", None
    flag = str(body.get("rtnFlag") or "")
    msg = str(body.get("rtnMsg") or "")
    return flag, msg, body.get("rtnData")


def _unwrap_body(data: dict[str, Any]) -> dict[str, Any]:
    """Decode the ``content`` field (dict with encryptData, or JSON string)."""
    content = data.get("content")
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            return {"raw": content, "parseFailed": True}
    if not isinstance(content, dict):
        return {}
    enc = content.get("encryptData")
    if isinstance(enc, str) and enc:
        decrypted = decrypt_content(enc)
        if decrypted is not None:
            content = decrypted
    return content


def _as_int(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class YtGasApi:
    """Read-mostly client for the YtGas H5 gateway."""

    def __init__(
        self,
        session: Any,
        access_token: str = "",
        auth_token: str = "",
        plat_uid: str = "",
    ) -> None:
        self._session = session
        self.access_token = access_token
        self.auth_token = auth_token
        self.plat_uid = plat_uid
        self.last_raw: dict[str, Any] | None = None

    # ------------------------------ transport ----------------------------- #
    def build_request(
        self, method: str, biz: dict[str, Any] | None = None
    ) -> dict[str, str]:
        """Build the form-encoded gateway request body (pure, unit-testable)."""
        biz = dict(biz or {})
        biz.setdefault("task_source", TASK_SOURCE)
        payload = {"biz_content": {**biz, "app_id": APP_ID}}
        plaintext = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        encrypt_data = sm2_encrypt(plaintext, SM2_PUBLIC_KEY)
        sign = sm3(encrypt_data.encode("utf-8"))
        return {
            "app_id": APP_ID,
            "method": method,
            "sign_type": "token",
            "encryptData": encrypt_data,
            "sign": sign,
        }

    def request_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/x-www-form-urlencoded",
            "accessToken": self.access_token,
            "authToken": self.auth_token,
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 MiniProgram",
        }

    async def call(self, method: str, biz: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send one gateway call and return the decoded response envelope."""
        if aiohttp is None:
            raise YtGasError("aiohttp is required")
        body = self.build_request(method, biz)
        async with self._session.post(
            GATEWAY_URL,
            data=urllib.parse.urlencode(body),
            headers=self.request_headers(),
            timeout=20,
        ) as resp:
            if resp.status in (401, 403):
                raise YtGasAuthError(f"HTTP {resp.status}")
            if resp.status >= 400:
                raise YtGasApiError(
                    str(resp.status), await _read_error_body(resp)
                )
            try:
                data = await resp.json(content_type=None)
            except ValueError as err:
                raise YtGasApiError("invalid", "gateway returned non-JSON") from err
        if not isinstance(data, dict):
            raise YtGasApiError("invalid", "gateway returned unexpected payload")
        self.last_raw = data
        ret_code = str(data.get("ret_code", ""))
        if ret_code not in ("", "200"):
            raise YtGasApiError(ret_code, str(data.get("ret_msg", "")))
        content = _unwrap_body(data)
        if content.get("parseFailed"):
            raise YtGasApiError(
                "parse", f"content 不是合法 JSON: {str(content.get('raw', ''))[:120]}"
            )
        flag, msg, rtn_data = parse_rtn(content)
        if flag in RTN_NOT_LOGGED_IN or flag == RTN_ACCOUNT_DISABLED:
            raise YtGasAuthError(f"{flag}: {msg}")
        if flag == RTN_NEED_AGREEMENT:
            raise YtGasApiError(flag, msg)
        if flag == RTN_SMS_SENT and method == METHOD_SEND_SMS_LOGIN:
            # sendSmslogin reports "code sent" with rtnFlag=11 (not 9999).
            return {"flag": flag, "msg": msg, "data": rtn_data, "content": content}
        if flag and flag != RTN_SUCCESS:
            raise YtGasApiError(flag, msg)
        return {"flag": flag, "msg": msg, "data": rtn_data, "content": content}

    async def call_data(self, method: str, biz: dict[str, Any] | None = None) -> Any:
        """Like :meth:`call` but return only ``rtnData``."""
        result = await self.call(method, biz)
        return result.get("data")

    # ------------------------------- auth --------------------------------- #
    async def async_send_login_code(self, mobile: str) -> bool:
        """Ask the server to SMS a login code (``sendSmslogin``)."""
        await self.call(
            METHOD_SEND_SMS_LOGIN,
            {"telnumber": mobile, "task_source": TASK_SOURCE},
        )
        return True

    async def async_login(self, mobile: str, code: str) -> dict[str, Any]:
        """Complete SMS login; updates the client tokens from ``rtnData``."""
        data = await self.call_data(
            METHOD_LOGIN,
            {
                "phone": mobile,
                "code": code,
                "auth_code": "",
                "app_id": APP_ID,
                "register_type": REGISTER_TYPE,
                "plat_uid": self.plat_uid,
                "card": CARD_TYPE,
            },
        )
        if isinstance(data, dict):
            self._apply_login_tokens(data)
        return data if isinstance(data, dict) else {}

    def _apply_login_tokens(self, data: dict[str, Any]) -> None:
        access = data.get("accessToken") or data.get("access_token")
        auth = data.get("authToken") or data.get("auth_token")
        if isinstance(access, str) and access:
            self.access_token = access
        if isinstance(auth, str) and auth:
            self.auth_token = auth
        uid = data.get("platUid") or data.get("plat_uid")
        if uid not in (None, ""):
            self.plat_uid = str(uid)

    async def async_logout(self) -> None:
        await self.call(
            METHOD_LOGOUT,
            {
                "register_type": REGISTER_TYPE,
                "app_id": APP_ID,
                "auth_code": "",
            },
        )

    async def async_check_login(self) -> bool:
        """Return True when the stored session is still valid."""
        try:
            await self.call(
                METHOD_CHECK_LOGIN,
                {
                    "register_type": REGISTER_TYPE,
                    "app_id": APP_ID,
                    "auth_code": "",
                },
            )
        except YtGasAuthError:
            return False
        return True

    # ------------------------------- data --------------------------------- #
    async def async_user_info(self) -> dict[str, Any]:
        data = await self.call_data(
            METHOD_USER_INFO, {"task_source": TASK_SOURCE}
        )
        return data if isinstance(data, dict) else {}

    async def async_user_card_info(self) -> dict[str, Any]:
        data = await self.call_data(
            METHOD_USER_CARD_INFO, {"task_source": TASK_SOURCE}
        )
        return data if isinstance(data, dict) else {}

    async def async_card_list(self) -> list[dict[str, Any]]:
        data = await self.call_data(
            METHOD_USER_CARD_LIST, {"task_source": TASK_SOURCE, "query_type": "1"}
        )
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ("list", "cardList", "userCardList", "listData"):
                value = data.get(key)
                if isinstance(value, list):
                    return value
        return []

    async def async_meter_reading(self) -> dict[str, Any]:
        """Latest meter reading.

        The gateway may return the reading as a plain dict or wrap it in a
        list (``listData`` / ``list`` / ``records`` / ``rows``); both shapes
        are normalised to the first record so ``lastReading`` is not lost.
        """
        data = await self.call_data(
            METHOD_METER_READING, {"task_source": TASK_SOURCE}
        )
        if isinstance(data, list):
            return next((item for item in data if isinstance(item, dict)), {})
        if isinstance(data, dict):
            for key in ("listData", "list", "records", "rows"):
                value = data.get(key)
                if isinstance(value, list):
                    return next((item for item in value if isinstance(item, dict)), data)
            return data
        return {}

    async def async_meter_trend(self) -> Any:
        """Reserved for future use; not called by the coordinator (unverified)."""
        return await self.call_data(METHOD_METER_TREND, {"task_source": TASK_SOURCE})

    async def async_bill_details(self) -> Any:
        """Reserved for future use; not called by the coordinator (unverified)."""
        return await self.call_data(METHOD_BILL_DETAIL, {"task_source": TASK_SOURCE})

    async def async_payment_records(self) -> Any:
        """Reserved for future use; not called by the coordinator (unverified)."""
        return await self.call_data(
            METHOD_PAYMENT_RECORD, {"task_source": TASK_SOURCE}
        )

    async def async_version(self) -> Any:
        """Reserved for future use; not called by the coordinator (unverified)."""
        return await self.call_data(METHOD_VERSION, {})


# --------------------------------------------------------------------------- #
# Pure payload helpers (offline unit-testable)
# --------------------------------------------------------------------------- #
CARD_ID_KEYS = ("cardId", "card_id", "id", "userCardId", "userId")


def pick_card(cards: list[dict[str, Any]], card_id: str | None) -> dict[str, Any] | None:
    """Pick the configured card, else the first/default one."""
    if not cards:
        return None
    if card_id:
        for card in cards:
            if card_id_of(card) == card_id:
                return card
    for card in cards:
        if card.get("isDefault") in (True, 1, "1", "true"):
            return card
    return cards[0]


def card_id_of(card: dict[str, Any] | None) -> str:
    """Stable id of a card entry (same key set as :func:`pick_card`)."""
    if not isinstance(card, dict):
        return ""
    for key in CARD_ID_KEYS:
        value = card.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def summary_from_payloads(
    card: dict[str, Any] | None,
    user_info: dict[str, Any] | None = None,
    meter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Flatten the nested payloads into the values the entities read."""
    card = card or {}
    user_info = user_info or {}
    meter = meter or {}
    out: dict[str, Any] = {}
    for target, source, keys in (
        ("card_no", card, ("cardNo", "card_no")),
        ("balance", card, ("balance",)),
        ("owe", card, ("owe", "arrears", "oweMoney")),
        ("user_name", card, ("userName", "user_name")),
        ("address", card, ("address",)),
        ("status", card, ("status", "cardStatus")),
        ("metadata", card, ("statusInfo",)),
        ("meter_no", card, ("meterNo", "meter_no")),
        ("phone", user_info, ("phone",)),
        ("gas_price", card, ("price",)),
        ("last_reading", meter, ("lastReading",)),
        ("last_reading_period", meter, ("readingTime", "lastReadingTime")),
    ):
        for key in keys:
            value = source.get(key)
            if value not in (None, ""):
                out[target] = value
                break
    for key in ("balance", "owe", "gas_price", "last_reading"):
        if key in out:
            num = _as_int(out[key])
            out[key] = num if num is not None else out[key]
    return out
