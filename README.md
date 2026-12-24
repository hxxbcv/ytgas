# 烟台新奥燃气 Home Assistant 集成

集成烟台新奥燃气「微营业厅」H5（`https://api.ytgas.com/h5/pages/index/index`）的只读数据：
燃气余额、欠费金额、最新抄表读数、燃气单价、户号、户主、地址、表号、最近抄表时间等。

## 功能

- 短信验证码登录（两步：手机号 → 验证码）
- 定时轮询用户卡信息、抄表记录
- 实体：燃气余额 / 欠费金额 / 最新抄表读数 / 燃气单价 / 用气状态 / 户号 / 户主姓名 /
  用气地址 / 表号 / 最近抄表时间 / 是否欠费

> ⚠️ 登录链路未在线验证：网关对发送验证码返回 `ret_code=200 SUCCESS`，但测试阶段
> 测试手机号未收到短信，因此短信登录、响应解密和登录后的取数尚未完成端到端确认。
> 安装后如果登录失败，请先参考 `docs/PROTOCOL.md` 核对协议。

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
| 燃气单价 | sensor | 元/m³ |
| 用气状态 | sensor | 卡状态文本 |
| 燃气户号 | sensor | 户号 |
| 户主姓名 | sensor | 户主姓名 |
| 用气地址 | sensor | 用气地址 |
| 表号 | sensor | 燃气表编号 |
| 最近抄表时间 | sensor | 最近一次抄表时间 |
| 是否欠费 | binary_sensor | 欠费金额 > 0 时为 on |

## 诊断信息

集成提供 `diagnostics`，所有 token、手机号、户号、地址、姓名等敏感字段在下载前会被
`**redacted**` 覆盖；配置条目标题只保留尾 4 位，`unique_id` 整体替换为 `**redacted**`，
异常只记录类型名不记录原始消息。

## 状态与风险

- 版本 0.1.0 属于**实验性 / 未验证**集成：网关请求（SM2 加密 + SM3 签名）与响应结构按 H5
  前端 bundle 复刻，但短信登录与登录后的取数尚未完成一次真实的端到端验证。
- 集成只读，不包含缴费、开阀等任何写操作。
- 轮询间隔默认 1800 秒（选项里可调，30 分钟 ~ 24 小时）。

## 开发与测试

```bash
python3 tests/test_offline.py
```

离线测试使用 `.stub/homeassistant` 的最小桩，不依赖 Home Assistant 运行时，也不联网。

## 技术文档

协议细节见 [docs/PROTOCOL.md](docs/PROTOCOL.md)。

## 许可

MIT，见 [LICENSE](LICENSE)。
