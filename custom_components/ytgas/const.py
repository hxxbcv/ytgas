"""Constants for the 烟台新奥燃气 (Yantai Xinao Gas) integration."""
from __future__ import annotations

DOMAIN = "ytgas"

# --- 云端服务（H5 微营业厅的前端公开常量，非用户凭据） ----------------------
GATEWAY_URL = "https://api.ytgas.com/gateway.do"
# 网页(非微信)环境使用的前端 appId
APP_ID = "2014071800007097"

# 服务端用于加密请求的 SM2 公钥（130 位 hex，04 开头）
# 逆向自公开的 H5 前端 bundle，属于公开常量，不是用户凭据或密钥材料。
SM2_PUBLIC_KEY = "043061b249ab88837250de3a543a263705f565dd525ed54727cab330238564d79c4ae4e524e1ad09f9444159d37e04e63923fcbd93903abeea25526276192e148d"
# 前端 doDecrypt 使用的 SM2 私钥（64 位 hex）：前端用它对响应 content.encryptData
# 做 sm2.doDecrypt 后 base64/JSON 解码。同样来自公开前端 bundle，不是用户凭据。
RESPONSE_SM2_PRIVATE_KEY = "434e1af654c5312303ed02d858ab56ab3741a39b69c419e47c86d9f3e7f17420"

TASK_SOURCE = "h5"
REGISTER_TYPE = "h5"
CARD_TYPE = "2"

# --- 网关方法 ---------------------------------------------------------------
METHOD_SEND_SMS_LOGIN = "bangdao.xinao.sms.sendSmslogin"
METHOD_LOGIN = "bangdao.xinao.user.login"
METHOD_LOGOUT = "bangdao.xinao.user.loginOut"
# 真实网关对 checkLogin 返回 ret_code=5026（后端服务未找到）；仅历史/测试保留，判活改用 METHOD_USER_AUTH
METHOD_CHECK_LOGIN = "bangdao.xinao.user.checkLogin"
# 真实网关上 checkLogin 返回 ret_code=5026（后端服务未找到），改用 userAuth 判活
METHOD_USER_AUTH = "bangdao.xinao.auth.userAuth"
METHOD_USER_INFO = "bangdao.xinao.user.getUserInfo"
METHOD_USER_CARD_INFO = "bangdao.xinao.meter.userCardInfo"
METHOD_USER_CARD_LIST = "bangdao.xinao.usercard.getUserCardList"
METHOD_METER_READING = "bangdao.xinao.meter.meterReading"
METHOD_METER_TREND = "bangdao.xinao.meter.meterTrend"
METHOD_BILL_DETAIL = "bangdao.xinao.meter.meterOrderTrend"
METHOD_PAYMENT_RECORD = "bangdao.xinao.meter.paymentRecording"
METHOD_VERSION = "bangdao.xinao.version.getVersionNum"

# --- 网关返回码（rtnFlag） ---------------------------------------------------
RTN_SUCCESS = "9999"
RTN_NOT_LOGGED_IN = ("7011", "7016")
# "0000" 业务错误：落入默认分支，不单列常量
RTN_NEED_AGREEMENT = "0001"
# "500" 需要微信授权：H5 集成无法满足，按普通业务错误处理
RTN_ACCOUNT_DISABLED = "7005"
# sendSmslogin 的响应：验证码已发送
RTN_SMS_SENT = "11"

# --- 配置项 -----------------------------------------------------------------
CONF_MOBILE = "mobile"
CONF_SMS_CODE = "sms_code"
CONF_ACCESS_TOKEN = "access_token"
CONF_AUTH_TOKEN = "auth_token"
CONF_PLAT_UID = "plat_uid"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_CARD_ID = "card_id"

DEFAULT_UPDATE_INTERVAL = 1800
MIN_UPDATE_INTERVAL = 300
MAX_UPDATE_INTERVAL = 86400

ATTR_RAW_VALUE = "raw_value"
