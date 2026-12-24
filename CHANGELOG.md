# Changelog

## 0.1.2

- 复审整改：文档/测试中的真实户号、门牌地址、姓名、手机号替换为虚构占位值
- diagnostics 脱敏键补充 metadata/statusinfo/status_info
- 组件 README 同步为已在线验证状态
- 清理死代码（SM4、_as_int、未用导入）；rows_from_table 处理重复表头；parse_number 容忍千分位逗号

## 0.1.1

- 修复短信登录：SM2 KDF 计数器从 1 开始、密文不带 `04` 前缀、`app_id` 置于外层明文并补空 token 字段
- 响应解密改用前端 bundle 内的 SM2 私钥 + base64 解码（真机验证通过）
- `getUserInfo` 带 `if_details="T"` 解析 `cardInfo` 的"键,值"数组（余额/欠费/气价/表底数等）
- `getUserCardList` 补 `query_type`；`meterReading` 解析 CSV 表头+数据行
- 判活改用 `bangdao.xinao.auth.userAuth`（`checkLogin` 返回 5026）
- 新增实体：本期用气量、本期气费、月均气量、所属营业厅、抄表方式、点火日期
- `docs/PROTOCOL.md` 与 README 更新为已在线验证的协议记录

## 0.1.0

- 首个版本：短信验证码配置流、用户卡/抄表数据轮询、只读实体、诊断信息脱敏、离线测试。
