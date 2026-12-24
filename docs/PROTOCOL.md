# 烟台新奥燃气 微营业厅 H5 协议记录

本文件记录从 `https://api.ytgas.com/h5/pages/index/index` 的 H5 前端 bundle 中逆向
得到的网关协议。**短信登录链路已在真机在线验证通过**（2026-12）：手机号收到短信
验证码 → `login` 返回 `rtnFlag=9999` 与 `accessToken` → 带 `accessToken` 调用
`getUserInfo` / `getUserCardList` / `meterReading` 均返回真实数据。

## 1. 网关

- URL: `POST https://api.ytgas.com/gateway.do`
- Content-Type: `application/x-www-form-urlencoded`

表单字段：

| 字段 | 值 |
| --- | --- |
| `app_id` | `2014071800007097`（H5 环境；微信环境另有 `wx557c72e1650a5568`） |
| `method` | 见下表 |
| `sign_type` | `token` |
| `encryptData` | SM2 加密后的 JSON 十六进制（C1 + C2 + C3，**无 `04` 前缀**） |
| `sign` | `SM3(encryptData)` 的小写 hex |

加密前的明文 JSON（**`app_id` 在外层**，`biz_content` 内固定带两个 token 字段，
未登录时为空串）：

```json
{"biz_content": {"task_source": "h5", "auth_token": "", "access_token": "", "...": "method-specific"}, "app_id": "2014071800007097"}
```

请求头：`accessToken`、`authToken`（登录后服务端下发，登录接口不需要这两个头）。

SM2 加密实现必须与 `sm-crypto` 的 `doEncrypt(plain, pub, 0)` 一致：

- KDF 计数器从 **1** 开始（`ceil(len/256)` 字节拼接 `SM3(x2‖y2‖ct)`）；
- 输出 `C1‖C2‖C3`，**不能带 `04` 前缀**（服务端解带前缀的密文会返回
  `rtnFlag=500 NullPointerException`）。

## 2. 响应

正常响应：

```json
{"content": {"encryptData": "<hex>"}, "ret_code": 200, "ret_msg": "SUCCESS"}
```

`content` 偶尔是**字符串**（例如 `checkLogin` 返回 5026 时），集成里 `_unwrap_body`
同时处理对象与字符串两种形态。

响应 `encryptData`（带 `04` 前缀）用前端 bundle 里的 SM2 私钥
（`const.RESPONSE_SM2_PRIVATE_KEY`，公开常量，非用户凭据）解密，得到的是
**base64 文本**，再 base64 解码为 JSON，例如：

```json
{"rtnFlag": "9999", "rtnMsg": "接口调用成功", "rtnData": {"accessToken": "...", "phone": "138****0000", "type": "F"}}
```

`ret_code != 200` 视为 HTTP 层错误；解析后的 `content` 中 `rtnFlag`：

| rtnFlag | 含义 |
| --- | --- |
| `9999` | 成功 |
| `7011` / `7016` | 未登录/会话失效 |
| `7005` | 账号被禁用 |
| `0000` | 业务错误（如"请输入正确的手机号码"、"业务参数不全"） |
| `0001` | 需要签署协议 |
| `500` | 需要微信授权（或服务端 NPE） |
| `11` | 短信已发送（`sendSmslogin` 的响应） |

## 3. 方法（已核对真实方法名）

| method | biz_content 字段 | 响应 rtnData 形状 |
| --- | --- | --- |
| `bangdao.xinao.sms.sendSmslogin` | `telnumber`, `task_source` | `rtnFlag="11"` 表示已发送 |
| `bangdao.xinao.user.login` | `phone`, `code`, `auth_code=""`, `app_id`, `register_type=h5`, `plat_uid`, `card=2` | `{"accessToken","phone","type"}`（无 authToken/platUid/lStatus） |
| `bangdao.xinao.auth.userAuth` | `access_token`, `auth_code=""`, `app_id`, `register_type` | `{"accessToken","lStatus","phone"}`，用于判活 |
| `bangdao.xinao.user.loginOut` | `register_type`, `app_id`, `auth_code` | — |
| `bangdao.xinao.user.getUserInfo` | `task_source`, `if_details="T"` | `{"cardInfo": ["键,值", ...], "isBindCard": "T"}` |
| `bangdao.xinao.meter.userCardInfo` | `task_source` | 9999 无 rtnData |
| `bangdao.xinao.usercard.getUserCardList` | `task_source`, `query_type=1` | `{"rows": [{"cardNo","isDefault","userCardId"}], "total"}` |
| `bangdao.xinao.meter.meterReading` | `task_source` | CSV 字符串数组：首行表头，其后每行一次抄表 |
| `bangdao.xinao.meter.meterTrend` | `task_source` | CSV 字符串数组（抄表日期,燃气量,燃气费），实测仅返回最近若干个月，未接入（预留） |
| `bangdao.xinao.meter.meterOrderTrend` | `task_source` | 预留 |
| `bangdao.xinao.meter.paymentRecording` | `task_source` | CSV 字符串数组（过账日期,金额,备注） |
| `bangdao.xinao.homePage.cardList` | （空） | `rtnData: []` |
| `bangdao.xinao.version.getVersionNum` | （空） | `{"versionNum": "1.3", ...}` |

注意：`bangdao.xinao.user.checkLogin` **在真实网关返回 `ret_code=5026`（后端服务未找到）**，
集成改用 `bangdao.xinao.auth.userAuth` 判活。

### 3.1 `getUserInfo` 的 `cardInfo`（`if_details="T"`）

返回 15 行 `"键,值"` 字符串，例如：

```
卡号,0000000001
姓名,*某
地址,烟台市**区**路**栋**单元-0000号
联系方式,138****0000
所属营业厅,示例营业厅
表底数,156
余额,88元
欠费,0元
抄表方式,远程抄表
抄表月份,每月
当前气价,烟台天然气民用户价格 3.28/3.88/4.77 元/方（阶梯价规则示例）
是否代收保险费,是
点火日期,2015年3月10日
上次抄表日期,2026年12月15日
上次抄表月均气量,12方
```

不带 `if_details` 时只返回前 5 行（卡号/姓名/地址/抄表方式/抄表月份）。
`summary_from_payloads` 用 `api.key_value_pairs` 把该数组转成 dict 后按字段名取数，
数值用 `parse_number` 去掉"元/方"后缀，日期用 `format_reading_date` 规整为
`YYYY-MM-DD`。

### 3.2 `getUserCardList`

必须带 `query_type`（`1`/`2`/`3`/`all` 均可），否则返回 `rtnFlag="0000"`、
`rtnMsg="业务参数不全"`。返回 `rows` 中每项为
`{"cardNo": "0000000001", "isDefault": "T", "userCardId": "..."}`。

### 3.3 `meterReading`

`rtnData` 是 CSV 字符串数组（首行表头）：

```
抄表日期,表底数,用气量,气费,抄表方式
2026年12月15日,156,12方,39.36元,远程抄表
2026年11月15日,144,14方,45.92元,远程抄表
...
```

`api.rows_from_table` 把表头与数据行配对成 dict 列表，`async_meter_reading`
返回**全部历史行**（新→旧，实测返回网关保存的全部历史行，按年分页由前端完成，
接口一次返回全部；前端账单页 `getMeterRecord` 也是取全量后按年份筛选）。

「本年度用气量」由 `api.year_usage_from_readings` 基于该历史计算：

1. 首选：当年最新一条的「表底数」减去上一年最后一条的「表底数」（例如 2026 年
   `212 - 116 = 96 m³`）。表底数是累计读数，天然不受同一天重复行、缺月份影响；
   若当年任一条读数小于基线（换表/归零），则退回第 2 步；
2. 兜底：把当年各行「用气量」相加。

「本年度燃气费」（`year_fee`）不来自网关字段，由 `api.year_fee_from_usage` 按本年度
用气量做阶梯累进估算（烟台市区居民阶梯气价：≤300 m³ 3.28 元/m³、300–420 m³ 3.88 元/m³、
>420 m³ 4.77 元/m³，年度累计、周期之间不结转）。该价格政策为外部规则、非接口数据，
以 4 口人及以下户籍为基准；人口超过 4 人的气量基数政策未纳入。来源参考：
[烟台市发改委通知](https://www.yantai.gov.cn/art/2025/10/9/art_99956_75017.html)、
[烟台新奥燃气价格表](https://www.ytgas.com/newsdetail-194show.html)（2026-12 检索），
以燃气公司实际结算为准。此处 `year_usage` 按日历年累计表底差值，燃气公司的结算年度
（抄表年度）边界可能不同，年初/结算日附近 `year_fee` 仅为估算。

### 3.4 `meterTrend`

`rtnData` 同样是 CSV 字符串数组（新→旧），列名与 `meterReading` 不同：

```
抄表日期,燃气量,燃气费
20261215,12,39.36
20261115,14,45.92
...
```

实测该接口只返回最近若干个月，**不是完整年度**，因此
不再用于 `year_usage`，保留为未接入的预留方法（`async_meter_trend`）。
`year_usage` 改由 3.3 的 `meterReading` 全历史按表底数差值计算；
`year_fee` 由 `year_usage` 按阶梯气价累进估算（见 3.3）；
`gas_price` 若缺失则用 `当前气价` 文本里的首个价格兜底。

## 4. 前端常量（非用户凭据）

- SM2 请求加密公钥：见 `const.py` 的 `SM2_PUBLIC_KEY`
- 响应解密 SM2 私钥：见 `const.py` 的 `RESPONSE_SM2_PRIVATE_KEY`
- `task_source`：`h5`（`sendSmslogin` 前端硬编码 `wechat`，但 H5 环境用 `h5` 可用）

## 5. 已确认 / 待确认

已在线确认：

- 短信验证码发送（`sendSmslogin` → `rtnFlag=11`）与登录（`login` → `9999` + `accessToken`）；
- `getUserInfo`（`if_details="T"`）、`getUserCardList`（`query_type`）、`meterReading`
  的真实返回形状与字段名；
- 响应解密链路（SM2 私钥 + base64 + JSON）。
- `meterReading` 全历史可用；`meterTrend` 只返回最近若干个月，
  不够一个年度，仅作预留。

待确认：

- `checkLogin` 的 5026 是方法名不存在还是权限问题，集成已改用 `userAuth` 判活；
- 会话失效时的 `rtnFlag` 具体取值（`7011`/`7016` 来自前端推断，实测未触发）；
- `meterOrderTrend` / `paymentRecording` 暂时未接入实体（只保留 API 方法）；
- `content` 不是合法 JSON 时按错误处理（`rtnFlag` 为空不视为成功）。
