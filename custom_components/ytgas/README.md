# 烟台新奥燃气 · Home Assistant 只读集成

这是 Home Assistant 自定义集成 `ytgas` 的组件目录。

- 完整文档、安装步骤、实体清单、协议说明见仓库根目录 [README](../../README.md)
- 协议与加密细节见 [docs/PROTOCOL.md](../../docs/PROTOCOL.md)
- 本组件**只读**，仅查询余额、欠费、抄表读数等信息，不含任何缴费或业务操作
- 短信登录、响应解密与登录后取数已在线端到端验证，协议细节见 docs/PROTOCOL.md

```
custom_components/ytgas/
├── __init__.py        # 入口、设备信息、平台转发、卸载时登出
├── api.py             # 网关调用、SM2/SM3 签名、载荷展平
├── crypto.py          # 纯标准库 SM2/SM3 实现
├── config_flow.py     # 短信验证码配置流 / reauth / 选项
├── const.py           # 网关地址、方法名、返回码、配置键
├── coordinator.py     # DataUpdateCoordinator（轮询 + 退避）
├── mapping.py         # 实体定义与状态映射
├── entity.py          # 实体基类
├── sensor.py          # sensor 平台
├── binary_sensor.py   # 是否欠费
└── diagnostics.py     # 脱敏诊断
```

## 离线测试

```
python3 tests/test_offline.py
```

测试不依赖真实 Home Assistant：`.stub/` 提供 `homeassistant`、`aiohttp`、`voluptuous` 的极简桩，
覆盖 SM3/SM2 向量、请求签名、响应解析与真实数据形状（cardInfo 键值数组、meterReading CSV 表）、
实体映射、配置流（含 reauth 与选项流）、协调器退避、诊断脱敏以及 `async_setup_entry` /
`async_unload_entry` / `async_remove_entry` 生命周期。

`.stub/` 保留在仓库中是刻意为之：去掉它测试就无法运行（`.github/workflows/tests.yml` 在 CI
里直接 `python3 tests/test_offline.py`）。该目录只包含空壳接口，没有任何用户数据。
