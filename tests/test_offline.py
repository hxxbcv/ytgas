#!/usr/bin/env python3
"""Offline tests for the 烟台新奥燃气 integration.

No network, no real Home Assistant: the ``.stub`` directory provides tiny
``homeassistant`` / ``aiohttp`` / ``voluptuous`` stubs so every integration
module (api, config_flow, coordinator, diagnostics, entity, sensor, ...) can be
imported and exercised directly.  Run with ``python3 tests/test_offline.py``.
"""
from __future__ import annotations

import asyncio
import os
import sys
import types
import unittest
import urllib.parse
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUB = os.path.join(ROOT, ".stub")
PKG = os.path.join(ROOT, "custom_components", "ytgas")
for path in (STUB, PKG):
    if path not in sys.path:
        sys.path.insert(0, path)

# Register the package under its dotted name so relative imports work.
pkg = types.ModuleType("custom_components")
pkg.__path__ = [os.path.dirname(PKG)]
sys.modules.setdefault("custom_components", pkg)
ytgas = types.ModuleType("custom_components.ytgas")
ytgas.__path__ = [PKG]
sys.modules["custom_components.ytgas"] = ytgas

import importlib  # noqa: E402

_PKG = "custom_components.ytgas"
const = importlib.import_module(f"{_PKG}.const")
crypto = importlib.import_module(f"{_PKG}.crypto")
api = importlib.import_module(f"{_PKG}.api")
mapping = importlib.import_module(f"{_PKG}.mapping")
config_flow = importlib.import_module(f"{_PKG}.config_flow")
coordinator = importlib.import_module(f"{_PKG}.coordinator")
diagnostics = importlib.import_module(f"{_PKG}.diagnostics")
entity = importlib.import_module(f"{_PKG}.entity")
sensor = importlib.import_module(f"{_PKG}.sensor")
binary_sensor = importlib.import_module(f"{_PKG}.binary_sensor")

coordinator_mod = coordinator
entity_mod = entity
sensor_mod = sensor
binary_sensor_mod = binary_sensor

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")  # noqa: F841


class TestCrypto(unittest.TestCase):
    def test_sm3_vectors(self):
        self.assertEqual(
            crypto.sm3(b"abc"),
            "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0",
        )
        self.assertEqual(
            crypto.sm3(b"abcd" * 16),
            "debe9ff92275b8a138604889c18e5a4d6fdb70e5387e5765293dcba39c0c5732",
        )

    def test_sm2_encrypt_shape(self):
        # sm-crypto mode 0 output is C1C2C3 *without* an "04" prefix; the
        # gateway rejects a prefixed ciphertext, so assert the opposite.
        ct = crypto.sm2_encrypt(b"hello", const.SM2_PUBLIC_KEY)
        self.assertRegex(ct, r"^[0-9a-f]+$")
        self.assertFalse(ct.startswith("04"))
        self.assertEqual(len(ct) % 2, 0)
        self.assertGreater(len(ct), 128)

    def test_sm2_decrypt_accepts_04_prefix_and_base64_plaintext(self):
        import base64 as _b64

        # A throwaway key pair: d=1 is a valid private scalar, its public
        # point is the curve generator G.  Response ciphertexts arriving
        # from the gateway carry the "04" prefix and a base64-JSON payload;
        # both are exercised here without depending on the real service key.
        plain = _b64.b64encode(b'{"rtnFlag":"9999","rtnMsg":"ok"}')
        pub = "04" + "%064x%064x" % crypto._pt_mul(crypto.SM2_G, 1)
        cipher = "04" + crypto.sm2_encrypt(plain, pub)
        self.assertEqual(crypto.sm2_decrypt(cipher, "%064x" % 1), plain)
        self.assertEqual(crypto.sm2_decrypt(cipher[2:], "%064x" % 1), plain)

    def test_sm2_decrypt_rejects_garbage(self):
        with self.assertRaises(ValueError):
            crypto.sm2_decrypt("00" * 100, "%064x" % 1)


class TestApi(unittest.TestCase):
    def test_build_request(self):
        client = api.YtGasApi(None)
        body = client.build_request(const.METHOD_CHECK_LOGIN, {"app_id": "x"})
        self.assertEqual(body["method"], const.METHOD_CHECK_LOGIN)
        self.assertEqual(body["app_id"], const.APP_ID)
        self.assertEqual(body["sign_type"], "token")
        self.assertEqual(body["sign"], crypto.sm3(body["encryptData"].encode()))
        self.assertRegex(body["encryptData"], r"^[0-9a-f]+$")

    def test_build_request_defaults_task_source(self):
        body = api.YtGasApi(None).build_request(const.METHOD_METER_READING)
        self.assertRegex(body["encryptData"], r"^[0-9a-f]+$")

    def test_parse_rtn(self):
        self.assertEqual(
            api.parse_rtn({"rtnFlag": "9999", "rtnMsg": "ok", "rtnData": {"a": 1}}),
            ("9999", "ok", {"a": 1}),
        )

    def test_unwrap_body_string_content(self):
        self.assertEqual(api._unwrap_body({"content": '{"ret_code":5026}'}), {"ret_code": 5026})

    def test_unwrap_body_non_json_content_marks_parse_failed(self):
        body = api._unwrap_body({"content": "plain text error"})
        self.assertTrue(body.get("parseFailed"))
        self.assertEqual(body["raw"], "plain text error")

    def test_pick_card(self):
        cards = [
            {"cardId": "1", "isDefault": False},
            {"cardId": "2", "isDefault": True},
        ]
        self.assertEqual(api.pick_card(cards, None)["cardId"], "2")
        self.assertEqual(api.pick_card(cards, "1")["cardId"], "1")
        self.assertIsNone(api.pick_card([], None))

    def test_pick_card_accepts_alternative_id_keys(self):
        cards = [{"userCardId": "77"}, {"cardId": "88"}]
        self.assertEqual(api.pick_card(cards, "77")["userCardId"], "77")
        self.assertEqual(api.card_id_of(cards[0]), "77")
        self.assertEqual(api.card_id_of({"userId": 5}), "5")
        self.assertEqual(api.card_id_of(None), "")

    def test_summary(self):
        card = {
            "cardNo": "123456",
            "balance": "88.5",
            "owe": "0",
            "userName": "张三",
            "address": "烟台市",
            "status": "正常",
            "meterNo": "M001",
        }
        summary = api.summary_from_payloads(card, {"phone": "13800000000"}, {"lastReading": "120"})
        self.assertEqual(summary["card_no"], "123456")
        self.assertEqual(summary["balance"], 88.5)
        self.assertEqual(summary["last_reading"], 120.0)
        self.assertEqual(summary["phone"], "13800000000")

    def test_rows_from_table_parses_csv_strings(self):
        table = [
            "抄表日期,表底数,用气量,气费,抄表方式",
            "2026年12月15日,156,12方,39.36元,远程抄表",
            "2026年11月15日,144,14方,45.92元,远程抄表",
        ]
        rows = api.rows_from_table(table)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["表底数"], "156")
        self.assertEqual(rows[0]["抄表方式"], "远程抄表")
        self.assertEqual(rows[1]["用气量"], "14方")

    def test_rows_from_table_accepts_dict_rows_and_ignores_blank_lines(self):
        rows = api.rows_from_table(["a,b", "", "1"])
        self.assertEqual(rows, [{"a": "1", "b": ""}])
        dict_rows = api.rows_from_table([{"a": "1"}])
        self.assertEqual(dict_rows, [{"a": "1"}])
        self.assertEqual(api.rows_from_table([]), [])

    def test_rows_from_table_handles_fullwidth_comma(self):
        rows = api.rows_from_table(["键，值", "余额，88元"])
        self.assertEqual(rows, [{"键": "余额", "值": "88元"}])

    def test_key_value_pairs_card_info(self):
        card_info = [
            "卡号,0000000001",
            "姓名,*某",
            "地址,烟台市**区**路**栋**单元-0000号",
            "余额,88元",
            "欠费,0元",
            "当前气价,烟台天然气民用户价格 3.28/3.88/4.77 元/方（阶梯价规则示例）",
        ]
        details = api.key_value_pairs(card_info)
        self.assertEqual(details["卡号"], "0000000001")
        self.assertEqual(details["余额"], "88元")
        # a value containing commas must keep everything after the first comma
        self.assertIn("3.28/3.88", details["当前气价"])
        self.assertEqual(api.key_value_pairs(["no-comma", 123]), {})

    def test_rows_from_table_duplicate_header_columns(self):
        rows = api.rows_from_table(["a,b,b", "1,2,3"])
        self.assertEqual(rows, [{"a": "1", "b": "2", "b_3": "3"}])

    def test_parse_number_tolerates_thousands_separator(self):
        self.assertEqual(api.parse_number("1,234.5"), 1234.5)
        self.assertIsNone(api.parse_number(True))

    def test_format_reading_date_edge_cases(self):
        self.assertEqual(api.format_reading_date("2026/1/5 00:00:00"), "2026-01-05")
        self.assertEqual(api.format_reading_date("无"), "无")

    def test_parse_number_and_date(self):
        self.assertEqual(api.parse_number("88元"), 88.0)
        self.assertEqual(api.parse_number("12方"), 12.0)
        self.assertEqual(api.parse_number("3.28/3.88"), 3.28)
        self.assertIsNone(api.parse_number(""))
        self.assertIsNone(api.parse_number(None))
        self.assertEqual(api.format_reading_date("2026年12月15日"), "2026-12-15")
        self.assertEqual(api.format_reading_date("20261215"), "2026-12-15")
        self.assertEqual(api.format_reading_date("无"), "无")

    def test_summary_from_real_card_info_shape(self):
        card_info = [
            "卡号,0000000001",
            "姓名,*某",
            "地址,烟台市**区**路**栋**单元-0000号",
            "联系方式,138****0000",
            "所属营业厅,示例营业厅",
            "表底数,156",
            "余额,88元",
            "欠费,0元",
            "抄表方式,远程抄表",
            "抄表月份,每月",
            "当前气价,烟台天然气民用户价格 3.28/3.88/4.77 元/方（阶梯价规则示例）",
            "是否代收保险费,是",
            "点火日期,2015年3月10日",
            "上次抄表日期,2026年12月15日",
            "上次抄表月均气量,12方",
        ]
        user_info = {"cardInfo": card_info, "isBindCard": "T"}
        card = {"cardNo": "0000000001", "isDefault": "T", "userCardId": "u1"}
        meter = {"抄表日期": "2026年12月15日", "表底数": "156", "用气量": "12方", "气费": "39.36元", "抄表方式": "远程抄表"}
        summary = api.summary_from_payloads(card, user_info, meter)
        self.assertEqual(summary["card_no"], "0000000001")
        self.assertEqual(summary["balance"], 88.0)
        self.assertEqual(summary["owe"], 0.0)
        self.assertEqual(summary["gas_price"], 3.28)
        self.assertEqual(summary["last_reading"], 156.0)
        self.assertEqual(summary["last_usage"], 12.0)
        self.assertEqual(summary["last_fee"], 39.36)
        self.assertEqual(summary["average_usage"], 12.0)
        self.assertEqual(summary["last_reading_period"], "2026-12-15")
        self.assertEqual(summary["branch"], "示例营业厅")
        self.assertEqual(summary["reading_mode"], "远程抄表")
        self.assertEqual(summary["is_bind_card"], "T")
        # privacy: the masked phone/name from the server are fine to keep as-is
        self.assertEqual(summary["phone"], "138****0000")
        self.assertEqual(summary["user_name"], "*某")
        # removed entities: status / meter_no are not part of the flattened payload
        self.assertNotIn("status", summary)
        self.assertNotIn("meter_no", summary)

    def test_summary_year_usage_uses_reading_difference(self):
        this_year = date.today().year
        last_year = this_year - 1
        # Missing months and a duplicated October row on purpose: the
        # cumulative meter totalizer difference (296 - 200) is authoritative.
        rows = api.rows_from_table(
            [
                "抄表日期,表底数,用气量,气费,抄表方式",
                f"{this_year}年12月15日,296,12方,39.36元,远程抄表",
                f"{this_year}年11月15日,284,14方,45.92元,远程抄表",
                f"{this_year}年10月15日,276,9方,29.52元,远程抄表",
                f"{this_year}年10月15日,276,9方,29.52元,远程抄表",
                f"{last_year}年12月15日,200,9方,29.52元,远程抄表",
            ]
        )
        summary = api.summary_from_payloads({}, {}, rows)
        self.assertEqual(summary["year_usage"], 96.0)

    def test_summary_year_usage_absent_when_no_current_year_rows(self):
        rows = api.rows_from_table(
            ["抄表日期,表底数,用气量,气费,抄表方式", "1999年12月15日,1,1方,3.28元,远程抄表"]
        )
        summary = api.summary_from_payloads({}, {}, rows)
        self.assertNotIn("year_usage", summary)

    def test_year_usage_falls_back_to_usage_sum_without_baseline(self):
        this_year = date.today().year
        rows = api.rows_from_table(
            [
                "抄表日期,表底数,用气量,气费,抄表方式",
                f"{this_year}年12月15日,296,12方,39.36元,远程抄表",
                f"{this_year}年11月15日,284,14方,45.92元,远程抄表",
            ]
        )
        summary = api.summary_from_payloads({}, {}, rows)
        self.assertEqual(summary["year_usage"], 26.0)

    def test_year_usage_falls_back_when_meter_was_reset(self):
        this_year = date.today().year
        last_year = this_year - 1
        rows = [
            {"抄表日期": f"{this_year}年12月15日", "表底数": "15", "用气量": "7方"},
            {"抄表日期": f"{this_year}年11月15日", "表底数": "10", "用气量": "12方"},
            {"抄表日期": f"{last_year}年12月15日", "表底数": "500", "用气量": "8方"},
        ]
        self.assertEqual(api.year_usage_from_readings(rows, this_year), 19.0)

    def test_year_usage_accepts_chinese_date_and_single_row_dict(self):
        this_year = date.today().year
        row = {"抄表日期": f"{this_year}年12月15日", "表底数": "156", "用气量": "12方"}
        summary = api.summary_from_payloads({}, {}, row)
        self.assertEqual(summary["year_usage"], 12.0)

    def test_year_fee_from_usage_is_progressive(self):
        # 第一档 0-300 m³ @3.28；第二档 300-420 m³ @3.88；第三档 >420 m³ @4.77
        self.assertEqual(api.year_fee_from_usage(0), 0.0)
        self.assertEqual(api.year_fee_from_usage(96), 314.88)
        self.assertEqual(api.year_fee_from_usage(300), 984.0)
        self.assertEqual(api.year_fee_from_usage(420), 1449.6)
        self.assertEqual(api.year_fee_from_usage(500), 1831.2)
        self.assertIsNone(api.year_fee_from_usage(None))
        self.assertIsNone(api.year_fee_from_usage(-1))
        self.assertIsNone(api.year_fee_from_usage("abc"))

    def test_summary_year_fee_follows_year_usage(self):
        this_year = date.today().year
        last_year = this_year - 1
        rows = api.rows_from_table(
            [
                "抄表日期,表底数,用气量,气费,抄表方式",
                f"{this_year}年12月15日,296,12方,39.36元,远程抄表",
                f"{last_year}年12月15日,200,9方,29.52元,远程抄表",
            ]
        )
        summary = api.summary_from_payloads({}, {}, rows)
        self.assertEqual(summary["year_usage"], 96.0)
        self.assertEqual(summary["year_fee"], 314.88)

    def test_year_fee_absent_when_no_year_usage(self):
        rows = api.rows_from_table(
            ["抄表日期,表底数,用气量,气费,抄表方式", "1999年12月15日,1,1方,3.28元,远程抄表"]
        )
        summary = api.summary_from_payloads({}, {}, rows)
        self.assertNotIn("year_fee", summary)

    def test_apply_login_tokens_keeps_numeric_plat_uid(self):
        client = api.YtGasApi(None)
        client._apply_login_tokens({"platUid": 12345, "accessToken": "a", "authToken": "b"})
        self.assertEqual(client.plat_uid, "12345")
        self.assertEqual(client.access_token, "a")
        self.assertEqual(client.auth_token, "b")

    def test_apply_login_tokens_empty_does_not_overwrite(self):
        client = api.YtGasApi(None, access_token="old", auth_token="old2", plat_uid="9")
        client._apply_login_tokens({"accessToken": "", "authToken": None, "platUid": ""})
        self.assertEqual(client.access_token, "old")
        self.assertEqual(client.auth_token, "old2")
        self.assertEqual(client.plat_uid, "9")


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        return str(self._payload)


class _FakeSession:
    """Returns queued payloads; records the posted form bodies."""

    def __init__(self, *payloads):
        self._payloads = list(payloads)
        self.calls = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "data": data, "headers": headers})
        payload = self._payloads.pop(0) if self._payloads else {}
        return _FakeResponse(payload)


class TestCall(unittest.TestCase):
    def test_call_success_plain_dict_content(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnMsg": "ok", "rtnData": {"x": 1}}}
        )
        client = api.YtGasApi(session)
        result = asyncio.run(client.call(const.METHOD_USER_INFO))
        self.assertEqual(result["flag"], "9999")
        self.assertEqual(result["data"], {"x": 1})
        self.assertEqual(len(session.calls), 1)
        self.assertIn("encryptData=", session.calls[0]["data"])

    def test_call_sms_sent_flag_11_is_accepted(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "11", "rtnMsg": "短信已发送", "rtnData": None}}
        )
        client = api.YtGasApi(session)
        result = asyncio.run(client.call(const.METHOD_SEND_SMS_LOGIN, {"telnumber": "13800000000"}))
        self.assertEqual(result["flag"], "11")

    def test_call_flag_11_only_special_cased_for_sms_login(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "11", "rtnMsg": "unexpected"}}
        )
        client = api.YtGasApi(session)
        with self.assertRaises(api.YtGasApiError) as ctx:
            asyncio.run(client.call(const.METHOD_USER_INFO))
        self.assertEqual(ctx.exception.code, "11")

    def test_call_not_logged_in_raises_auth_error(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "7011", "rtnMsg": "未登录"}}
        )
        client = api.YtGasApi(session)
        with self.assertRaises(api.YtGasAuthError):
            asyncio.run(client.call(const.METHOD_USER_INFO))

    def test_call_business_error_raises_api_error(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "0000", "rtnMsg": "业务错误"}}
        )
        client = api.YtGasApi(session)
        with self.assertRaises(api.YtGasApiError) as ctx:
            asyncio.run(client.call(const.METHOD_USER_INFO))
        self.assertEqual(ctx.exception.code, "0000")

    def test_call_unparseable_content_raises_api_error(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS", "content": "5026 后端服务未找到"}
        )
        client = api.YtGasApi(session)
        with self.assertRaises(api.YtGasApiError) as ctx:
            asyncio.run(client.call(const.METHOD_CHECK_LOGIN))
        self.assertEqual(ctx.exception.code, "parse")

    def test_call_ret_code_non_200_raises_api_error(self):
        session = _FakeSession({"ret_code": 5026, "ret_msg": "后端服务未找到"})
        client = api.YtGasApi(session)
        with self.assertRaises(api.YtGasApiError) as ctx:
            asyncio.run(client.call(const.METHOD_CHECK_LOGIN))
        self.assertEqual(ctx.exception.code, "5026")

    def test_meter_reading_unwraps_list_data(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": {"listData": [{"lastReading": "9"}]}}}
        )
        client = api.YtGasApi(session)
        self.assertEqual(asyncio.run(client.async_meter_reading()), [{"lastReading": "9"}])

    def test_meter_reading_accepts_plain_dict(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": {"lastReading": "10"}}}
        )
        client = api.YtGasApi(session)
        self.assertEqual(asyncio.run(client.async_meter_reading()), [{"lastReading": "10"}])

    def test_user_info_requests_details(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": {"cardInfo": [], "isBindCard": "T"}}}
        )
        client = api.YtGasApi(session)
        out = asyncio.run(client.async_user_info())
        self.assertEqual(out["isBindCard"], "T")
        body = urllib.parse.parse_qs(session.calls[0]["data"])
        # decrypt is not trivial here; assert the call succeeded and returned
        self.assertIn("method", body)

    def test_card_list_reads_rows(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": {
                 "rows": [{"cardNo": "0000000001", "isDefault": "T", "userCardId": "u1"}],
                 "total": 1}}}
        )
        client = api.YtGasApi(session)
        cards = asyncio.run(client.async_card_list())
        self.assertEqual(cards[0]["cardNo"], "0000000001")
        self.assertEqual(api.pick_card(cards, "u1")["cardNo"], "0000000001")

    def test_meter_reading_parses_csv_table(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": [
                 "抄表日期,表底数,用气量,气费,抄表方式",
                 "2026年12月15日,156,12方,39.36元,远程抄表",
             ]}}
        )
        client = api.YtGasApi(session)
        rows = asyncio.run(client.async_meter_reading())
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["表底数"], "156")
        self.assertEqual(row["抄表日期"], "2026年12月15日")

    def test_check_login_uses_user_auth(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "9999", "rtnData": {"accessToken": "new", "lStatus": "1"}}}
        )
        client = api.YtGasApi(session, access_token="old")
        self.assertTrue(asyncio.run(client.async_check_login()))
        self.assertEqual(client.access_token, "new")

    def test_check_login_false_on_auth_error(self):
        session = _FakeSession(
            {"ret_code": 200, "ret_msg": "SUCCESS",
             "content": {"rtnFlag": "7011", "rtnMsg": "未登录"}}
        )
        client = api.YtGasApi(session)
        self.assertFalse(asyncio.run(client.async_check_login()))

    def test_read_error_body_redacts_mobile_and_tokens(self):
        class _Resp:
            async def text(self):
                return '{"accessToken":"tok","phone":"13800000000","msg":"bad"}'

        out = asyncio.run(api._read_error_body(_Resp()))
        self.assertNotIn("13800000000", out)
        self.assertNotIn("tok", out)
        self.assertIn("**redacted**", out)


class TestMapping(unittest.TestCase):
    def test_entity_unique_keys(self):
        keys = [e["key"] for e in mapping.ENTITIES]
        self.assertEqual(len(keys), len(set(keys)))

    def test_removed_entities_are_gone(self):
        keys = [e["key"] for e in mapping.ENTITIES]
        self.assertNotIn("status", keys)
        self.assertNotIn("meter_no", keys)

    def test_every_entity_has_translation_key(self):
        for ent in mapping.ENTITIES:
            self.assertEqual(ent.get("translation_key"), ent["key"], ent["key"])
            self.assertIn("name", ent)

    def test_gas_price_has_no_monetary_device_class(self):
        ent = next(e for e in mapping.ENTITIES if e["key"] == "gas_price")
        self.assertNotIn("device_class", ent)
        self.assertEqual(ent["unit"], "CNY/m³")

    def test_is_owe(self):
        state, _ = mapping.to_state({"key": "is_owe", "kind": "binary"}, {"owe": 3.2})
        self.assertEqual(state, "on")
        state, _ = mapping.to_state({"key": "is_owe", "kind": "binary"}, {"owe": 0})
        self.assertEqual(state, "off")

    def test_card_no_is_string(self):
        state, _ = mapping.to_state({"key": "card_no", "kind": "sensor"}, {"card_no": "123456"})
        self.assertEqual(state, "123456")

    def test_expected_domains(self):
        domains = mapping.expected_domains()
        self.assertEqual(domains["is_owe"], "binary_sensor")
        self.assertEqual(domains["balance"], "sensor")
        self.assertEqual(set(domains), set(mapping.SENSOR_KEYS) | set(mapping.BINARY_KEYS))


class _FakeHass:
    def __init__(self):
        self.data = {}
        self.session = None
        self.config_entries = types.SimpleNamespace(
            async_get_entry=lambda entry_id: None,
            async_forward_entry_setups=_async_true,
            async_unload_platforms=_async_true,
            async_reload=_async_true,
        )
        self.entity_registry = types.SimpleNamespace(entities={})


async def _async_true(*args, **kwargs):
    return True


def _configured_flow(flow_cls, entries=None):
    """Instantiate a ConfigFlow/OptionsFlow without HA's flow manager."""
    obj = object.__new__(flow_cls)
    for name in ("hass", "context", "unique_id", "source", "_mobile", "_api",
                 "_reauth_entry", "_entry", "config_entry"):
        if hasattr(flow_cls, name) or True:
            try:
                setattr(obj, name, None)
            except AttributeError:
                pass
    obj.hass = _FakeHass()
    obj.context = {}
    obj.unique_id = None
    obj.source = "user"
    if flow_cls is config_flow.YtGasConfigFlow:
        obj._mobile = ""
        obj._api = None
    return obj


class TestConfigFlow(unittest.TestCase):
    def test_invalid_mobile_returns_form_error(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        result = asyncio.run(flow.async_step_user({const.CONF_MOBILE: "12345"}))
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["errors"]["base"], "invalid_mobile")

    def test_valid_mobile_sends_code_and_moves_to_sms_step(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        calls = []

        async def fake_send(mobile):
            calls.append(mobile)

        async def fake_show_form(step_id, **kwargs):  # pragma: no cover - not used
            return {"type": "form", "step_id": step_id}

        flow._send_code = fake_send

        async def fake_step_sms(user_input=None):
            return {"type": "form", "step_id": "sms"}

        flow.async_step_sms = fake_step_sms
        result = asyncio.run(flow.async_step_user({const.CONF_MOBILE: " 13800000000 "}))
        self.assertEqual(result["step_id"], "sms")
        self.assertEqual(calls, ["13800000000"])
        self.assertEqual(flow.unique_id, "13800000000")

    def test_send_code_api_error_becomes_sms_failed(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)

        async def fake_send(mobile):
            raise api.YtGasApiError("0000", "业务错误")

        flow._send_code = fake_send
        result = asyncio.run(flow.async_step_user({const.CONF_MOBILE: "13800000000"}))
        self.assertEqual(result["errors"]["base"], "sms_failed")

    def test_send_code_network_error_becomes_cannot_connect(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)

        async def fake_send(mobile):
            raise api.YtGasError("network down")

        flow._send_code = fake_send
        result = asyncio.run(flow.async_step_user({const.CONF_MOBILE: "13800000000"}))
        self.assertEqual(result["errors"]["base"], "cannot_connect")

    def test_sms_step_invalid_code(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        flow._mobile = "13800000000"

        async def fake_login(mobile, code):
            raise api.YtGasApiError("0001", "验证码错误")

        flow._login = fake_login
        result = asyncio.run(flow.async_step_sms({const.CONF_SMS_CODE: "000000"}))
        self.assertEqual(result["errors"]["base"], "invalid_code")
        self.assertNotIn("13800000000", result["description_placeholders"]["mobile"])

    def test_sms_step_success_creates_entry_with_redacted_title(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        flow._mobile = "13800000000"
        flow._api = api.YtGasApi(None, access_token="a", auth_token="b", plat_uid="1")

        async def fake_login(mobile, code):
            return {}

        flow._login = fake_login
        result = asyncio.run(flow.async_step_sms({const.CONF_SMS_CODE: "123456"}))
        self.assertEqual(result["type"], "create_entry")
        self.assertIn("****", result["title"])
        self.assertNotIn("13800000000", result["title"])
        self.assertEqual(result["data"][const.CONF_ACCESS_TOKEN], "a")

    def test_reauth_does_not_send_sms_before_confirmation(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        flow.source = "reauth"
        flow.context = {"entry_data": {const.CONF_MOBILE: "13800000000"}, "entry_id": "e1"}
        sent = []

        async def fake_send(mobile):  # pragma: no cover - must not run
            sent.append(mobile)

        flow._send_code = fake_send
        result = asyncio.run(flow.async_step_reauth({const.CONF_MOBILE: "13800000000"}))
        self.assertEqual(result["step_id"], "reauth_confirm")
        self.assertEqual(sent, [])
        self.assertNotIn("13800000000", result["description_placeholders"]["mobile"])

    def test_reauth_confirm_uses_entry_data_when_context_empty(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        flow.source = "reauth"
        flow.context = {}
        flow._entry_data = {const.CONF_MOBILE: "13800000000"}
        result = asyncio.run(flow.async_step_reauth_confirm())
        self.assertEqual(result["step_id"], "reauth_confirm")
        self.assertNotIn("13800000000", result["description_placeholders"]["mobile"])
        self.assertEqual(result["description_placeholders"]["mobile"], "138****0000")

    def test_reauth_confirm_sends_code_and_goes_to_sms(self):
        flow = _configured_flow(config_flow.YtGasConfigFlow)
        flow.source = "reauth"
        flow.context = {"entry_data": {const.CONF_MOBILE: "13800000000"}}
        flow._api = api.YtGasApi(None)
        sent = []

        async def fake_send(mobile):
            sent.append(mobile)

        async def fake_step_sms(user_input=None):
            return {"type": "form", "step_id": "sms"}

        flow._send_code = fake_send
        flow.async_step_sms = fake_step_sms
        result = asyncio.run(flow.async_step_reauth_confirm({}))
        self.assertEqual(result["step_id"], "sms")
        self.assertEqual(sent, ["13800000000"])

    def test_options_flow_defaults_and_save(self):
        entry = types.SimpleNamespace(
            entry_id="e1",
            data={const.CONF_CARD_ID: ""},
            options={},
        )
        # HA >= 2024.12 constructs the flow without arguments and injects
        # config_entry itself; the zero-arg construction must work too.
        flow = config_flow.YtGasOptionsFlow()
        flow.config_entry = entry
        form = asyncio.run(flow.async_step_init())
        self.assertEqual(form["step_id"], "init")
        saved = asyncio.run(flow.async_step_init({const.CONF_UPDATE_INTERVAL: 600, const.CONF_CARD_ID: "9"}))
        self.assertEqual(saved["type"], "create_entry")
        self.assertEqual(saved["data"][const.CONF_UPDATE_INTERVAL], 600)
        self.assertEqual(saved["data"][const.CONF_CARD_ID], "9")

    def test_options_flow_reads_config_entry_property_fallback(self):
        entry = types.SimpleNamespace(entry_id="e1", data={}, options={const.CONF_UPDATE_INTERVAL: 1234})
        flow = config_flow.YtGasOptionsFlow(entry)
        self.assertIs(flow.entry, entry)
        flow2 = config_flow.YtGasOptionsFlow()
        flow2.config_entry = entry
        form = asyncio.run(flow2.async_step_init())
        self.assertEqual(form["step_id"], "init")
        self.assertEqual(form["data_schema"], form["data_schema"])


class TestCoordinator(unittest.TestCase):
    def _make(self, options=None, raise_exc=None):
        entry = types.SimpleNamespace(entry_id="e1", data={}, options=options or {})
        calls = []

        class _StubApi:
            async def async_card_list(self):
                calls.append("card_list")
                if raise_exc:
                    raise raise_exc
                return [{"cardId": "1", "cardNo": "123", "balance": "5"}]

            async def async_user_info(self):
                return {"phone": "13800000000"}

            async def async_meter_reading(self):
                return {"lastReading": "7"}

        coord = coordinator_mod.YtGasCoordinator(_FakeHass(), entry, _StubApi())
        return coord, calls

    def test_interval_is_clamped(self):
        coord, _ = self._make({const.CONF_UPDATE_INTERVAL: 999999})
        self.assertEqual(coord._base_interval, const.MAX_UPDATE_INTERVAL)
        coord, _ = self._make({const.CONF_UPDATE_INTERVAL: 1})
        self.assertEqual(coord._base_interval, const.MIN_UPDATE_INTERVAL)
        coord, _ = self._make({const.CONF_UPDATE_INTERVAL: "oops"})
        self.assertEqual(coord._base_interval, const.DEFAULT_UPDATE_INTERVAL)

    def test_update_success(self):
        coord, calls = self._make()
        data = asyncio.run(coord._async_update_data())
        self.assertEqual(calls, ["card_list"])
        self.assertEqual(data["card_no"], "123")
        self.assertEqual(data["last_reading"], 7.0)
        self.assertEqual(coord.failures, 0)

    def test_auth_error_becomes_config_entry_auth_failed(self):
        coord, _ = self._make(raise_exc=api.YtGasAuthError("7011"))
        with self.assertRaises(Exception) as ctx:
            asyncio.run(coord._async_update_data())
        self.assertEqual(type(ctx.exception).__name__, "ConfigEntryAuthFailed")

    def test_api_error_becomes_update_failed_with_backoff(self):
        coord, _ = self._make(raise_exc=api.YtGasApiError("0000", "业务错误"))
        with self.assertRaises(Exception) as ctx:
            asyncio.run(coord._async_update_data())
        self.assertEqual(type(ctx.exception).__name__, "UpdateFailed")
        self.assertEqual(coord.failures, 1)
        self.assertGreaterEqual(coord.update_interval.total_seconds(), coord._base_interval)
        self.assertLessEqual(coord.update_interval.total_seconds(), coordinator_mod.MAX_RETRY_INTERVAL)


class TestDiagnostics(unittest.TestCase):
    def test_redacts_entry_title_unique_id_and_coordinator_data(self):
        hass = _FakeHass()
        entry = types.SimpleNamespace(
            entry_id="e1",
            title="烟台新奥燃气 13800000000",
            unique_id="13800000000",
            data={
                const.CONF_MOBILE: "13800000000",
                const.CONF_ACCESS_TOKEN: "tok",
                const.CONF_AUTH_TOKEN: "tok2",
            },
            options={},
        )
        hass.entity_registry.entities = {
            "sensor.ytgas_balance": types.SimpleNamespace(
                entity_id="sensor.ytgas_balance",
                unique_id="e1_balance",
                platform="ytgas",
                config_entry_id="e1",
                disabled_by=None,
            ),
            "sensor.ytgas_card_no": types.SimpleNamespace(
                entity_id="sensor.ytgas_card_no",
                unique_id="e1_card_no",
                platform="ytgas",
                config_entry_id="e1",
                disabled_by=None,
            ),
        }
        coord = types.SimpleNamespace(
            data={"phone": "13800000000", "card_no": "123", "balance": 5.0},
            last_update_success=True,
            failures=0,
            last_exception=None,
        )
        hass.data[const.DOMAIN] = {"e1": {"coordinator": coord, "api": None}}
        diag = asyncio.run(diagnostics.async_get_config_entry_diagnostics(hass, entry))
        self.assertNotIn("13800000000", repr(diag))
        self.assertEqual(diag["entry"]["unique_id"], "**redacted**")
        self.assertNotIn("13800000000", diag["entry"]["title"])
        self.assertNotIn("13800000000", diag["coordinator"]["data"]["phone"])
        self.assertEqual(diag["coordinator"]["data"]["phone"], "**redacted**")
        card_item = next(i for i in diag["entities"] if i["unique_id"] == "e1_card_no")
        self.assertEqual(card_item["state"], "**redacted**")
        balance_item = next(i for i in diag["entities"] if i["unique_id"] == "e1_balance")
        self.assertNotIn("state", balance_item)

    def test_redact_keys_are_lowercase_and_unique(self):
        keys = list(diagnostics.REDACT_KEYS)
        self.assertEqual(len(keys), len(set(keys)))
        for key in keys:
            self.assertEqual(key, key.lower())


class TestEntity(unittest.TestCase):
    def _entity(self, key, data=None, ok=True):
        coord = types.SimpleNamespace(data=data or {}, last_update_success=ok)
        entry = types.SimpleNamespace(entry_id="e1")
        definition = next(e for e in mapping.ENTITIES if e["key"] == key)
        entity = sensor_mod.YtGasSensor(coord, entry, definition, {"identifiers": set()})
        return entity

    def test_unique_id_and_translation_key(self):
        ent = self._entity("balance", {"balance": 1.5})
        self.assertEqual(ent._attr_unique_id, "e1_balance")
        self.assertEqual(ent._attr_translation_key, "balance")
        self.assertEqual(ent._attr_name, "燃气余额")

    def test_available_tracks_coordinator_not_value_presence(self):
        ent = self._entity("balance", {}, ok=True)
        self.assertTrue(ent.available)
        self.assertIsNone(ent.native_value)
        ent = self._entity("balance", {"balance": 1.5}, ok=False)
        self.assertFalse(ent.available)

    def test_binary_sensor_is_on(self):
        coord = types.SimpleNamespace(data={"owe": 3.0}, last_update_success=True)
        entry = types.SimpleNamespace(entry_id="e1")
        definition = next(e for e in mapping.ENTITIES if e["key"] == "is_owe")
        ent = binary_sensor_mod.YtGasBinarySensor(coord, entry, definition, {"identifiers": set()})
        self.assertTrue(ent.is_on)
        coord.data = {"owe": 0}
        self.assertFalse(ent.is_on)
        coord.data = {}
        self.assertFalse(ent.is_on)

    def test_binary_entity_native_value_is_none(self):
        ent = self._entity("is_owe", {"owe": 3.0})
        self.assertIsNone(ent.native_value)
        self.assertEqual(ent.extra_state_attributes.get("raw_value"), 3.0)

    def test_sensor_value(self):
        ent = self._entity("balance", {"balance": "5.5"})
        self.assertEqual(ent.native_value, 5.5)


class TestEntryLifecycle(unittest.TestCase):
    def test_setup_unload_remove(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "custom_components.ytgas", os.path.join(PKG, "__init__.py")
        )
        entry_mod = importlib.util.module_from_spec(spec)
        sys.modules["custom_components.ytgas"] = entry_mod
        spec.loader.exec_module(entry_mod)
        hass = _FakeHass()
        entry = types.SimpleNamespace(
            entry_id="e1",
            data={const.CONF_MOBILE: "13800000000", const.CONF_ACCESS_TOKEN: "a",
                  const.CONF_AUTH_TOKEN: "b", const.CONF_PLAT_UID: "1"},
            options={},
            async_on_unload=lambda cb: None,
            add_update_listener=lambda cb: cb,
        )
        hass.config_entries.async_get_entry = lambda entry_id: entry
        hass.config_entries.async_unload_platforms = _async_true

        async def fake_first_refresh(self):
            self.data = {"card_no": "123", "balance": 5.0}
            self.last_update_success = True
            return True

        orig = coordinator_mod.YtGasCoordinator.async_config_entry_first_refresh
        coordinator_mod.YtGasCoordinator.async_config_entry_first_refresh = fake_first_refresh
        try:
            ok = asyncio.run(entry_mod.async_setup_entry(hass, entry))
        finally:
            coordinator_mod.YtGasCoordinator.async_config_entry_first_refresh = orig
        self.assertTrue(ok)
        self.assertIn("e1", hass.data[const.DOMAIN])
        device_info = hass.data[const.DOMAIN]["e1"]["device_info"]
        self.assertNotIn("13800000000", repr(device_info))
        self.assertTrue(device_info["identifiers"])
        self.assertTrue(asyncio.run(entry_mod.async_unload_entry(hass, entry)))
        self.assertNotIn("e1", hass.data.get(const.DOMAIN, {}))
        asyncio.run(entry_mod.async_remove_entry(hass, entry))


class TestPlatformSetup(unittest.TestCase):
    def test_sensor_setup_skips_when_data_missing(self):
        hass = _FakeHass()
        entry = types.SimpleNamespace(entry_id="e1")
        added = []

        async def add(entities):
            added.extend(entities)

        asyncio.run(sensor_mod.async_setup_entry(hass, entry, add))
        self.assertEqual(added, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
