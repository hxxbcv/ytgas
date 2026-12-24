# Changelog

## 0.1.5

- 新增「本年度燃气费」实体：按本年度累计用气量与居民阶梯气价累进估算（≤300 m³ 3.28 元/m³、300–420 m³ 3.88 元/m³、>420 m³ 4.77 元/m³，年度累计、不结转）
- 阶梯气价常量集中到 `const.py`（`GAS_TIER*`），便于政策调整时修改
- 更换集成 logo：由仓库提供的 `logo.WEBP` 生成 256px 图标与 512px 品牌图（`brand/icon.png`、`brand/dark_icon.png`、`brand/logo.png`、`brand/dark_logo.png`、根 `icon.png`），删除旧占位图与源 WEBP
- 文档与测试同步（README、PROTOCOL 3.3/3.4、77 项离线测试）

## 0.1.4

- 修复「本年度用气量」不准确：`meterTrend` 实测仅返回最近若干个月，不能覆盖全年
- `meterReading` 改为返回全部历史行；年度用气量改用「当年最新表底数 − 上一年最后一条表底数」计算（如 212 - 116 = 96 m³），不受同一天重复行或缺月份影响；无基线或换表/归零时退回当年「用气量」求和
- `summary_from_payloads` 接受 `meter` 为行列表或单行；移除未使用的 `trend` 参数
- 文档与测试同步（PROTOCOL 3.3/3.4、README、74 项离线测试）

## 0.1.3

- 移除「表号」「用气状态」两个实体（真实网关不返回这两个字段，永久显示未知）
- 新增「本年度用气量」实体：按 `meterTrend` 当年抄表记录（`抄表日期,燃气量,燃气费`）累计，
  用于对照阶梯气价（一档 ≤300 m³、二档 300–420 m³、三档 >420 m³），跨年自动归零
- `api.async_meter_trend` 正式接入协调器，失败时只降级该实体不影响其他实体
- 文档与测试同步（PROTOCOL 3.4 meterTrend、72 项离线测试）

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
