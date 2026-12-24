# 烟台新奥燃气 Home Assistant 集成

集成烟台新奥燃气「微营业厅」H5（`https://api.ytgas.com/h5/pages/index/index`）的只读数据：
燃气余额、欠费金额、最新抄表读数、燃气单价、本期用气量/气费、月均气量、户号、户主、地址、
本年度用气量（按阶梯价）、最近抄表时间等。

## 功能

- 短信验证码登录（两步：手机号 → 验证码）
- 定时轮询用户卡信息与抄表历史
- 实体：燃气余额 / 欠费金额 / 最新抄表读数 / 燃气单价 / 本期用气量 / 本期气费 / 月均气量 /
  户号 / 户主姓名 / 用气地址 / 本年度用气量 / 最近抄表时间 / 所属营业厅 / 抄表方式 / 点火日期 /
  是否欠费

> 短信登录、响应解密与登录后的取数（`getUserInfo` / `getUserCardList` / `meterReading`）
> 已在真机完成端到端验证，协议细节见 `docs/PROTOCOL.md`。

## 安装

### HACS

1. HACS → Integrations → 右上角三个点 → Custom repositories
2. 填入 `https://github.com/hxxbcv/ytgas`，类别选择 Integration
3. 安装「烟台新奥燃气」，重启 Home Assistant

### 手动

把 `custom_components/ytgas` 复制到 Home Assistant 配置目录的 `custom_components/` 下，
重启 Home Assistant。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索「烟台新奥燃气」：

1. 输入手机号，提交后系统发送短信验证码
2. 输入短信验证码，完成登录

登录成功后集成会创建条目并开始轮询。若登录态失效，Home Assistant 会提示重新认证。

### 选项

- 刷新间隔（秒）：默认 1800，最小 300，最大 86400
- 燃气户号 ID（可选）：留空使用默认卡

## 实体

| 实体 | 类型 | 说明 |
| --- | --- | --- |
| 燃气余额 | sensor | 元，来自用户卡信息 |
| 欠费金额 | sensor | 元，来自用户卡信息 |
| 最新抄表读数 | sensor | m³，来自抄表记录 |
| 燃气单价 | sensor | 元/m³，取自“当前气价”首个价格 |
| 本期用气量 | sensor | m³，来自最近一次抄表 |
| 本期气费 | sensor | 元，来自最近一次抄表 |
| 月均气量 | sensor | m³，来自“上次抄表月均气量” |
| 燃气户号 | sensor | 户号 |
| 户主姓名 | sensor | 户主姓名（服务端已星号脱敏） |
| 用气地址 | sensor | 用气地址（服务端已星号脱敏） |
| 本年度用气量 | sensor | m³，当年最新「表底数」减上一年最后一条「表底数」（如 212 - 116 = 96 m³）；无基线或换表时退回当年「用气量」求和（来自 `meterReading` 全历史） |
| 最近抄表时间 | sensor | 最近一次抄表日期（YYYY-MM-DD） |
| 所属营业厅 | sensor | 所属营业厅 |
| 抄表方式 | sensor | 远程抄表 / 抄表员实抄 |
| 点火日期 | sensor | 点火日期 |
| 是否欠费 | binary_sensor | 欠费金额 > 0 时为 on |

## 诊断信息

集成提供 `diagnostics`，所有 token、手机号、户号、地址、姓名等敏感字段在下载前会被
`**redacted**` 覆盖；配置条目标题只保留尾 4 位，`unique_id` 整体替换为 `**redacted**`，
异常只记录类型名不记录原始消息。

## 状态与风险

- 网关请求（SM2 加密 + SM3 签名）与响应解密按 H5 前端 bundle 复刻，并已用真实账号在线
  验证短信登录与取数。
- 集成只读，不包含缴费、开阀等任何写操作。
- 轮询间隔默认 1800 秒（选项里可调，5 分钟 ~ 24 小时）。
- 登录态失效时通过 `bangdao.xinao.auth.userAuth` 判活（`checkLogin` 在真实网关返回 5026）。
- 「本年度用气量」用 `meterReading` 全历史：当年最新「表底数」减上一年最后一条「表底数」，跨年自动归零重算；`meterTrend` 实测只有最近若干个月，不用于年度统计。
- 实体名「表号 / 用气状态」因真实接口不返回相应字段已移除，旧版本留下的注册表实体会在
  首次加载时自动清理。

## 开发与测试

```bash
python3 tests/test_offline.py
```

离线测试使用 `.stub/homeassistant` 的最小桩，不依赖 Home Assistant 运行时，也不联网。

## 技术文档

协议细节见 [docs/PROTOCOL.md](docs/PROTOCOL.md)。

## 许可

MIT，见 [LICENSE](LICENSE)。
