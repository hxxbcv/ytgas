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

import base64
import json
import logging
import re
import urllib.parse
from datetime import date
from typing import Any

try:  # aiohttp is provided by Home Assistant at runtime
    import aiohttp
except ImportError:  # pragma: no cover - offline unit tests
    aiohttp = None

try:
    from .const import (
        APP_ID,
        CARD_TYPE,
        GAS_TIER1_LIMIT,
        GAS_TIER1_PRICE,
        GAS_TIER2_LIMIT,
        GAS_TIER2_PRICE,
        GAS_TIER3_PRICE,
        GATEWAY_URL,
        METHOD_BILL_DETAIL,
        METHOD_LOGIN,
        METHOD_LOGOUT,
        METHOD_METER_READING,
        METHOD_METER_TREND,
        METHOD_PAYMENT_RECORD,
        METHOD_SEND_SMS_LOGIN,
        METHOD_USER_AUTH,
        METHOD_USER_CARD_INFO,
        METHOD_USER_CARD_LIST,
        METHOD_USER_INFO,
        METHOD_VERSION,
        REGISTER_TYPE,
        RESPONSE_SM2_PRIVATE_KEY,
        RTN_ACCOUNT_DISABLED,
        RTN_NEED_AGREEMENT,
        RTN_NOT_LOGGED_IN,
        RTN_SMS_SENT,
        RTN_SUCCESS,
        SM2_PUBLIC_KEY,
        TASK_SOURCE,
    )
    from .crypto import sm2_decrypt, sm2_encrypt, sm3
except ImportError:  # pragma: no cover - standalone scripts
    from const import (  # type: ignore[no-redef]
        APP_ID,
        CARD_TYPE,
        GAS_TIER1_LIMIT,
        GAS_TIER1_PRICE,
        GAS_TIER2_LIMIT,
        GAS_TIER2_PRICE,
        GAS_TIER3_PRICE,
        GATEWAY_URL,
        METHOD_BILL_DETAIL,
        METHOD_LOGIN,
        METHOD_LOGOUT,
        METHOD_METER_READING,
        METHOD_METER_TREND,
        METHOD_PAYMENT_RECORD,
        METHOD_SEND_SMS_LOGIN,
        METHOD_USER_AUTH,
        METHOD_USER_CARD_INFO,
        METHOD_USER_CARD_LIST,
        METHOD_USER_INFO,
        METHOD_VERSION,
        REGISTER_TYPE,
        RESPONSE_SM2_PRIVATE_KEY,
        RTN_ACCOUNT_DISABLED,
        RTN_NEED_AGREEMENT,
        RTN_NOT_LOGGED_IN,
        RTN_SMS_SENT,
        RTN_SUCCESS,
        SM2_PUBLIC_KEY,
        TASK_SOURCE,
    )
    from crypto import sm2_decrypt, sm2_encrypt, sm3  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)


async def _read_error_body(resp: Any) -> str:
    """Redact an error body before it reaches logs/exceptions."""
    try:
        text = await resp.text()
    except Exception:  # noqa: BLE001 - best-effort only
        return ""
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


def decrypt_content(encrypt_data: str) -> dict[str, Any] | None:
    """Decrypt ``content.encryptData`` like the H5 front end.

    The front end calls ``sm2.doDecrypt(encryptData.substr(2), priv, 0)``
    (base64 text -> JSON) with a private key that ships inside the public
    bundle.  We mirror that with :func:`crypto.sm2_decrypt`; failures return
    ``None`` so the caller keeps the raw envelope.
    """
    if not encrypt_data:
        return None
    try:
        plain = sm2_decrypt(encrypt_data, RESPONSE_SM2_PRIVATE_KEY)
    except (ValueError, TypeError):
        return None
    try:
        text = plain.decode("utf-8")
        if not text.lstrip().startswith("{"):
            text = base64.b64decode(text).decode("utf-8")
        parsed = json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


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
        # The H5 front end (BaseService.post) always adds the stored tokens to
        # biz_content, even when empty, and puts app_id at the *outer* level:
        # {"biz_content": {...biz, "auth_token": "", "access_token": ""}, "app_id": ...}.
        biz.setdefault("auth_token", self.auth_token or "")
        biz.setdefault("access_token", self.access_token or "")
        payload = {"biz_content": biz, "app_id": APP_ID}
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
        """Return True when the stored session is still valid.

        ``bangdao.xinao.user.checkLogin`` 在真实网关返回 ``ret_code=5026``
        （后端服务未找到），因此改用 ``getAuthToken``（auth.userAuth）判活：
        带上当前 accessToken 调一次，能拿到 9999 即会话有效。

        注意：判活成功后服务端可能轮换 ``accessToken``，本方法只会更新
        内存里的 ``self.access_token``；集成目前不调用它（轮询直接调数据
        接口按 401/7011/7016 判失效），如需启用请自行把新 token 写回
        ``entry.data``。
        """
        try:
            data = await self.call_data(
                METHOD_USER_AUTH,
                {
                    "access_token": self.access_token,
                    "auth_code": "",
                    "app_id": APP_ID,
                    "register_type": REGISTER_TYPE,
                },
            )
        except YtGasAuthError:
            return False
        except YtGasApiError:
            return False
        if isinstance(data, dict):
            self._apply_login_tokens(data)
        return True

    # ------------------------------- data --------------------------------- #
    async def async_user_info(self) -> dict[str, Any]:
        """Card details; ``if_details="T"`` adds balance/owe/gas price/..."""
        data = await self.call_data(
            METHOD_USER_INFO, {"task_source": TASK_SOURCE, "if_details": "T"}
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
            for key in ("rows", "list", "cardList", "userCardList", "listData"):
                value = data.get(key)
                if isinstance(value, list):
                    return value
        return []

    async def async_meter_reading(self) -> list[dict[str, Any]]:
        """Meter reading history (newest first).

        The live gateway returns ``rtnData`` as a list of CSV strings::

            ["抄表日期,表底数,用气量,气费,抄表方式",
             "2026年12月15日,156,12方,39.36元,远程抄表", ...]

        i.e. a header row followed by one row per monthly reading, newest
        first.  The list can cover multiple years of history on a live account,
        which is what makes the year-to-date usage
        calculation possible.  A plain dict or a list of dicts is also
        accepted so the normaliser stays tolerant of API drift.
        """
        data = await self.call_data(
            METHOD_METER_READING, {"task_source": TASK_SOURCE}
        )
        if isinstance(data, list):
            return rows_from_table(data)
        if isinstance(data, dict):
            for key in ("listData", "list", "records", "rows"):
                value = data.get(key)
                if isinstance(value, list):
                    return rows_from_table(value)
            return [data]
        return []

    async def async_meter_trend(self) -> list[dict[str, Any]]:
        """Recent meter trend (``meterTrend``), reserved / not used.

        ``rtnData`` is a CSV table (newest first)::

            ["抄表日期,燃气量,燃气费",
             "20261215,12,39.36", ...]

        On the live gateway this only returns the most recent months, not
        the whole year, so year usage is computed from the
        ``meterReading`` history instead.  Kept as a reserved helper.
        """
        data = await self.call_data(
            METHOD_METER_TREND, {"task_source": TASK_SOURCE}
        )
        if isinstance(data, list):
            return rows_from_table(data)
        if isinstance(data, dict):
            for key in ("rows", "list", "listData", "records"):
                value = data.get(key)
                if isinstance(value, list):
                    return rows_from_table(value)
        return []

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


def _split_table_line(line: str) -> list[str]:
    """Split one CSV line of the H5 tables on ascii or full-width commas."""
    text = line.replace("，", ",")
    return [part.strip() for part in text.split(",")]


def rows_from_table(data: list[Any]) -> list[dict[str, Any]]:
    """Normalise a CSV table (list of strings) or list of dicts to rows.

    The live API returns ``rtnData`` as ``["表头,列2,...", "值1,值2,...", ...]``
    (e.g. meterReading, paymentRecording, meterTrend).  The first line is the
    header; every following line becomes a dict keyed by the header columns.
    """
    if not isinstance(data, list) or not data:
        return []
    if all(isinstance(item, dict) for item in data):
        return [dict(item) for item in data]
    lines = [item for item in data if isinstance(item, str) and item.strip()]
    if not lines:
        return []
    header = _split_table_line(lines[0])
    rows: list[dict[str, Any]] = []
    for line in lines[1:]:
        cells = _split_table_line(line)
        if not cells or all(cell == "" for cell in cells):
            continue
        # pad short rows; columns beyond the header length are dropped
        cells += [""] * (len(header) - len(cells))
        row: dict[str, Any] = {}
        for index, (name, value) in enumerate(zip(header, cells)):
            # duplicate header columns must not overwrite each other
            key = name if name not in row else f"{name}_{index + 1}"
            row[key] = value
        rows.append(row)
    return rows


def key_value_pairs(data: list[Any]) -> dict[str, str]:
    """Parse ``["键,值", ...]`` (``cardInfo``) into a flat dict.

    Live example: ``"余额,88元"`` -> ``{"余额": "88元"}``.  Items without a
    comma (or non-strings) are ignored; the first occurrence of a key wins.
    """
    out: dict[str, str] = {}
    if not isinstance(data, list):
        return out
    for item in data:
        if not isinstance(item, str):
            continue
        key, sep, value = item.partition(",")
        if not sep:
            key, sep, value = item.partition("，")
        if not sep:
            continue
        key = key.strip()
        if not key or key in out:
            continue
        out[key] = value.strip()
    return out


def parse_number(value: Any) -> float | None:
    """Extract the first number from strings like ``"88元"`` / ``"12方"``."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        # tolerate thousands separators such as "1,234.5"
        cleaned = value.replace(",", "")
        match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if match:
            return float(match.group(0))
    return None


def format_reading_date(value: str) -> str:
    """Normalise ``2026年12月15日`` / ``20261215`` to ``2026-12-15``."""
    text = value.strip()
    match = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", text)
    if match:
        year, month, day = match.groups()
    else:
        match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text)
        if not match:
            return text
        year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def year_of_date(value: Any) -> int | None:
    """Extract the year from ``20261215`` / ``2026年12月15日`` / ``2026-12-15``."""
    if not isinstance(value, str):
        return None
    normalised = format_reading_date(value)
    match = re.match(r"(\d{4})-\d{2}-\d{2}$", normalised)
    return int(match.group(1)) if match else None


def year_usage_from_readings(
    rows: list[dict[str, Any]], year: int | None = None
) -> float | None:
    """Compute year-to-date gas usage from the meterReading history.

    Primary method (the user's own suggestion): latest meter reading
    (``表底数``) of ``year`` minus the last reading before ``year`` (usually
    December of the previous year).  This is a cumulative meter totalizer, so
    it is immune to duplicate rows for the same date and to a missing month.

    Fallback: sum the ``用气量`` column of the rows in ``year``.  Used when
    there is no baseline reading (new account) or when the reading totalizer
    went backwards (meter replaced/reset).

    Returns ``None`` when ``rows`` has no data for ``year``.
    """
    year = date.today().year if year is None else year
    parsed: list[tuple[str, int, float | None, float | None]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_date = row.get("抄表日期") or row.get("日期") or row.get("lastReadingTime")
        row_year = year_of_date(raw_date)
        if row_year is None:
            continue
        normalised = format_reading_date(str(raw_date))
        reading_raw = row.get("表底数")
        if reading_raw is None:
            reading_raw = row.get("lastReading")
        reading = parse_number(reading_raw)
        usage = None
        for name in ("用气量", "燃气量", "气量"):
            if row.get(name) is not None:
                usage = parse_number(row.get(name))
                break
        parsed.append((normalised, row_year, reading, usage))

    current = [item for item in parsed if item[1] == year]
    if not current:
        return None
    previous = [item for item in parsed if item[1] < year]
    previous_readings = [item for item in previous if item[2] is not None]
    current_readings = [item[2] for item in current if item[2] is not None]
    if previous_readings and current_readings:
        baseline = max(previous_readings, key=lambda item: item[0])[2]
        # all current readings must be >= baseline; otherwise the meter was
        # replaced or reset and the difference is not meaningful
        if min(current_readings) >= baseline:
            latest = max(
                current,
                key=lambda item: (
                    item[0],
                    item[2] if item[2] is not None else float("-inf"),
                ),
            )[2]
            if latest is not None:
                return latest - baseline

    usage_total = 0.0
    seen = False
    for item in current:
        if item[3] is not None:
            usage_total += item[3]
            seen = True
    return usage_total if seen else None


def year_fee_from_usage(usage: Any) -> float | None:
    """Estimate the year-to-date gas fee from annual cumulative usage.

    Progressive (累进) tier pricing: the first 300 m³ at 3.28 CNY/m³, the
    next 120 m³ at 3.88, and everything above 420 m³ at 4.77.  Returns
    ``None`` for a missing/invalid/negative usage.
    """
    num = parse_number(usage)
    if num is None or num < 0:
        return None
    tier1 = min(num, GAS_TIER1_LIMIT)
    tier2 = min(max(num - GAS_TIER1_LIMIT, 0.0), GAS_TIER2_LIMIT - GAS_TIER1_LIMIT)
    tier3 = max(num - GAS_TIER2_LIMIT, 0.0)
    fee = tier1 * GAS_TIER1_PRICE + tier2 * GAS_TIER2_PRICE + tier3 * GAS_TIER3_PRICE
    return round(fee, 2)


def _meter_rows(meter: Any) -> list[dict[str, Any]]:
    """Normalise a single meter dict or a list of rows to a list of dicts."""
    if isinstance(meter, list):
        return [row for row in meter if isinstance(row, dict)]
    if isinstance(meter, dict):
        return [meter]
    return []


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


def _detail_lookup(details: dict[str, str], *names: str) -> str:
    """Return the first non-empty value among the known aliases of a label."""
    for name in names:
        value = details.get(name)
        if value not in (None, ""):
            return value
    return ""


def summary_from_payloads(
    card: dict[str, Any] | None,
    user_info: dict[str, Any] | None = None,
    meter: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Flatten the nested payloads into the values the entities read.

    The live ``getUserInfo`` (``if_details="T"``) returns
    ``rtnData.cardInfo`` as a list of ``"键,值"`` strings; a plain dict is
    still accepted for forward/backward compatibility.  ``meter`` is the
    meterReading history (list of rows, newest first) returned by
    :meth:`YtGasApiClient.async_meter_reading`; a single row dict is still
    accepted.  The latest row feeds the "latest reading" entities and the
    whole history feeds ``year_usage``.
    """
    card = card or {}
    user_info = user_info or {}
    meter_rows = _meter_rows(meter)
    meter_latest = meter_rows[0] if meter_rows else {}

    details_raw = user_info.get("cardInfo")
    if isinstance(details_raw, list):
        details = key_value_pairs(details_raw)
    elif isinstance(details_raw, dict):
        details = {str(k): str(v) for k, v in details_raw.items()}
    else:
        details = {}

    out: dict[str, Any] = {}
    for target, source, keys in (
        ("card_no", card, ("cardNo", "card_no")),
        ("balance", card, ("balance",)),
        ("owe", card, ("owe", "arrears", "oweMoney")),
        ("user_name", card, ("userName", "user_name")),
        ("address", card, ("address",)),
        ("metadata", card, ("statusInfo",)),
        ("phone", user_info, ("phone",)),
        ("gas_price", card, ("price",)),
        ("last_reading", meter_latest, ("lastReading",)),
        ("last_reading_period", meter_latest, ("readingTime", "lastReadingTime")),
    ):
        for key in keys:
            value = source.get(key)
            if value not in (None, ""):
                out[target] = value
                break

    # --- cardInfo "键,值" details (live API, with if_details="T") --------- #
    detail_fields = (
        ("card_no", ("卡号",)),
        ("balance", ("余额",)),
        ("owe", ("欠费",)),
        ("user_name", ("姓名",)),
        ("address", ("地址",)),
        ("phone", ("联系方式",)),
        ("last_reading", ("表底数",)),
        ("last_reading_period", ("上次抄表日期",)),
        ("gas_price", ("当前气价",)),
        ("average_usage", ("上次抄表月均气量",)),
        ("branch", ("所属营业厅",)),
        ("lighter_date", ("点火日期",)),
        ("reading_mode", ("抄表方式",)),
        ("reading_month", ("抄表月份",)),
        ("insurance", ("是否代收保险费",)),
    )
    for target, names in detail_fields:
        if out.get(target) not in (None, ""):
            continue
        value = _detail_lookup(details, *names)
        if value:
            out[target] = value

    # --- meterReading CSV first row --------------------------------------- #
    if meter_latest:
        for target, names in (
            ("last_reading", ("表底数",)),
            ("last_reading_period", ("抄表日期",)),
            ("last_usage", ("用气量",)),
            ("last_fee", ("气费",)),
            ("reading_mode", ("抄表方式",)),
        ):
            if out.get(target) not in (None, ""):
                continue
            value = _detail_lookup(meter_latest, *names)
            if value:
                out[target] = value

    # --- meterReading history -> year_usage ------------------------------- #
    year_usage = year_usage_from_readings(meter_rows)
    if year_usage is not None:
        out["year_usage"] = year_usage
        year_fee = year_fee_from_usage(year_usage)
        if year_fee is not None:
            out["year_fee"] = year_fee

    for key in (
        "balance",
        "owe",
        "gas_price",
        "last_reading",
        "last_usage",
        "last_fee",
        "average_usage",
        "year_usage",
        "year_fee",
    ):
        if key in out:
            num = parse_number(out[key])
            out[key] = num if num is not None else out[key]
    if out.get("last_reading_period"):
        out["last_reading_period"] = format_reading_date(str(out["last_reading_period"]))
    if "isBindCard" in user_info:
        out["is_bind_card"] = user_info.get("isBindCard")
    return out
