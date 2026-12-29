# M5：试点生产化基础

M5 补齐进入内部或小范围试点前的身份、租户、滥用控制、可观测性和策略版本基线。
它使用可替换的本地实现，不伪装成已接入真实企业 SSO、Redis 或监控平台。

## 身份与权限

支持两种模式：

- `AUTH_MODE=signed`：默认模式，只接受 `Authorization: Bearer <token>`；
- `AUTH_MODE=local`：开发模式，接受 `X-User-Id` / `X-Operator-Id`；当请求带有
  Bearer 时也会校验令牌，不用于生产。

M6 已在此之上增加账号、密码登录、刷新 Cookie 和浏览器会话恢复，见
[M6 文档](m6-authentication.md)。

签名令牌包含：

- 主体 ID；
- 主体类型 `USER` 或 `OPERATOR`；
- 租户 ID；
- 角色；
- 签发和过期时间。

令牌使用 HMAC-SHA256 签名并校验过期时间和主体类型。它是项目内部的可替换身份协议，
不是第三方 OIDC/JWT 接入。生产部署应把 `PrincipalAuthenticator` 替换为 SSO 或平台
JWT 验签器，API 和业务服务无需改变。

认证依赖还会读取业务数据库，确认主体属于令牌中的启用租户。运营人员角色和权限仍由
业务服务从数据库重新读取，不信任令牌中声明的角色。

## 租户边界

迁移 `0005_production_readiness` 新增：

- `tenants`；
- 用户、运营人员、工单、转人工请求和 Outbox 的 `tenant_id`；
- 工单创建时固化 `policy_version`；
- 租户和状态索引。

运营查询、详情、认领、审核和可靠性操作全部按操作员所属租户过滤。其他租户工单按
不存在处理，不返回“存在但无权查看”。

用户 ID 和操作员 ID 仍是全局主键；多租户隔离通过在业务查询中同时绑定租户实现。

## 限流

用户和操作的固定窗口限流由依赖层执行：

```dotenv
USER_RATE_LIMIT=60
OPERATOR_RATE_LIMIT=180
RATE_LIMIT_WINDOW_SECONDS=60
```

超限返回 `429 rate_limit_exceeded` 和 `Retry-After`。

当前是单进程内存实现，多实例部署需要替换为 Redis 或网关限流器。限流键包含主体类型、
租户和主体 ID。

## 可观测性

HTTP 中间件为每次请求：

- 接受或生成 `X-Request-ID`；
- 记录方法、路由模板、状态码和响应准备耗时；
- 返回 `X-Request-ID`；
- 输出带关联 ID 的结构化 JSON 访问日志。

指标入口：

```http
GET /metrics
```

指标包含：

- HTTP 请求数和累计耗时；
- 每种工单状态数量；
- Outbox 每种投递状态数量；
- 人工转接请求状态数量。

当前指标只保存在进程内存，Prometheus 多实例采集需要外部存储和网关聚合。

## 日志脱敏

日志写入前通过递归脱敏工具处理：

- 手机号；
- 邮箱；
- 包含电话、地址、密钥、令牌、密码等关键字的字段。

当前数据模型没有保存收货地址、手机号和支付卡数据，体现的是数据最小化原则。
真实接入 PII 字段后仍需增加字段级加密和保留期限策略。

## 策略版本

当前政策版本为：

```text
returns-2026.1
```

版本号会：

- 写入系统提示词；
- 固化在每张新创建的退货工单；
- 保留在工单数据库记录中，便于后续按政策版本统计与复盘。

## 人工兜底边界

现有方案支持：

- 用户确认后登记人工受理请求；
- 工作台通过死信告警处理无法完成的外部投递；
- 指标中统计转人工请求。

仍未实现实时坐席聊天接管、消息路由和坐席回复通道。不要把工单认领或人工受理记录
理解为完整的实时人工客服系统。

## 本地配置

`.env.example` 已包含：

```dotenv
APP_ENV=development
AUTH_MODE=signed
PRINCIPAL_SIGNING_SECRET=
ACCESS_TOKEN_TTL_SECONDS=900
REFRESH_TOKEN_TTL_DAYS=7
REFRESH_COOKIE_SECURE=false
LOCAL_TENANT_ID=demo
PAYMENT_CALLBACK_SECRET=
USER_RATE_LIMIT=60
OPERATOR_RATE_LIMIT=180
AUTH_RATE_LIMIT=30
RATE_LIMIT_WINDOW_SECONDS=60
```

M6 起浏览器不再从本地存储手工读取令牌。登录接口返回短期访问令牌，刷新令牌保存在
`HttpOnly` Cookie 中；页面刷新时前端自动调用刷新接口。生产环境会拒绝缺少签名密钥、
非 `signed` 模式或未启用安全 Cookie 的配置。
