# 烟台新奥燃气 微营业厅 H5 协议记录

本文件记录从 `https://api.ytgas.com/h5/pages/index/index` 的 H5 前端 bundle 中逆向得到的
网关协议，供后续维护参考。**登录链路（短信验证码）尚未在线完成验证**：发包结构正确、
网关返回 `ret_code=200 SUCCESS`，但测试手机号未收到短信，因此无法端到端确认响应解密
与登录取据。请以实际抓包结果为准修正。

## 1. 网关

- URL: `POST https://api.ytgas.com/gateway.do`
- Content-Type: `application/x-www-form-urlencoded`

表单字段：

| 字段 | 值 |
| --- | --- |
| `app_id` | `2014071800007097`（H5 环境；微信环境另有 `wx557c72e1650a5568`） |
| `method` | 见下表 |
| `sign_type` | `token` |
| `encryptData` | SM2 加密后的 JSON 十六进制（`04` + C1 + C2 + C3） |
| `sign` | `SM3(encryptData)` 的小写 hex |

加密前的明文 JSON：

```json
{"biz_content": {"task_source": "h5", "...": "method-specific", "app_id": "2014071800007097"}}
```

请求头：`accessToken`、`authToken`（登录后服务端下发，登录接口不需要这两个头）。

## 2. 响应

正常响应：

```json
{"content": {"encryptData": "<hex>"}, "ret_code": 200, "ret_msg": "SUCCESS"}
```

`content` 偶尔是**字符串**（例如 `checkLogin` 在会话过期返回 5026 时），集成里
`_unwrap_body` 同时处理对象与字符串两种形态。

响应 `encryptData` 的解密：前端 `doDecrypt` 使用一个并非可用 SM2 私钥的常量，实测无法
按 SM2 还原；集成仅做 best-effort 的 SM4（ECB / CBC zero-IV）尝试，解不出来时保留原始
`encryptData` 并将该次调用视为已接受（不当作失败）。真实设备上需要按其实际密钥修正。

`ret_code != 200` 视为 HTTP 层错误；解析后的 `content` 中 `rtnFlag`：

| rtnFlag | 含义 |
| --- | --- |
| `9999` | 成功 |
| `7011` / `7016` | 未登录/会话失效 |
| `7005` | 账号被禁用 |
| `0000` | 业务错误 |
| `0001` | 需要签署协议 |
| `500` | 需要微信授权 |
| `11` | 短信已发送（给 `sendSmslogin` 的响应） |

## 3. 方法

| method | biz_content 字段 |
| --- | --- |
| `bangdao.xinao.sms.sendSmslogin` | `telnumber`, `task_source` |
| `bangdao.xinao.user.login` | `phone`, `code`, `auth_code`, `app_id`, `register_type=h5`, `plat_uid`, `card=2` |
| `bangdao.xinao.user.loginOut` | `register_type`, `app_id`, `auth_code` |
| `bangdao.xinao.user.checkLogin` | `register_type`, `app_id`, `auth_code` |
| `bangdao.xinao.user.getUserInfo` | `task_source` |
| `bangdao.xinao.meter.userCardInfo` | `task_source` |
| `bangdao.xinao.usercard.getUserCardList` | `task_source`, `query_type=1` |
| `bangdao.xinao.meter.meterReading` | `task_source` |
| `bangdao.xinao.meter.meterTrend` | `task_source` |
| `bangdao.xinao.meter.meterOrderTrend` | `task_source` |
| `bangdao.xinao.meter.paymentRecording` | `task_source` |
| `bangdao.xinao.version.getVersionNum` | （空 biz） |

登录成功后服务端在 `rtnData` 中返回 `accessToken`、`authToken`（以及可能的 `platUid`），
集成保存到配置条目并在后续请求头中携带。

## 4. 前端常量（非用户凭据）

- SM2 公钥：见 `custom_components/ytgas/const.py` 的 `SM2_PUBLIC_KEY`
- 响应对称密钥常量：见 `const.py` 的 `RESPONSE_SM4_KEY`
- `task_source`：`h5`（`sendSmslogin` 前端硬编码 `wechat`，但 H5 环境用 `h5`）

## 5. 未验证 / 待确认

- **短信登录链路**：`sendSmslogin` 返回 `ret_code=200`，但测试手机号未收到短信，无法确认真实
  用户是否可达；`rtnFlag="11"` 按"已发送"处理（另有 `9999` 也视为成功）。
- **响应解密**：`content.encryptData` 的明文尚未确认可解，集成做 best-effort 尝试，解不出时
  保留原始密文。若真实设备返回的解密结果字段名不同，需要按真实抓包修正 `summary_from_payloads`
  的字段映射。
- **字段名**：`cardNo/balance/owe/userName/address/status/meterNo/price/lastReading/readingTime`
  等映射键来自前端页面渲染字段的推断，真实字段名以抓包为准。
- `content` 不是合法 JSON 时按错误处理（`rtnFlag` 为空不再视为成功）。
