# M6：真实登录、会话刷新与权限边界

## 目标

在原有工单和 Agent 能力之上，补齐普通用户可以实际使用的身份体系：

- 客户注册、登录、刷新会话、退出；
- 运营人员独立登录、刷新会话、退出；
- 客户与运营接口按登录身份隔离；
- 浏览器不需要手工写入请求头或 `localStorage` 令牌。

这一阶段没有实现邮箱验证码、找回密码、第三方 OAuth、运营自助注册和双因素认证。

## 数据模型

迁移 `0007_authentication` 增加：

- `users.email`、`operators.email`；
- `users.password_hash`、`operators.password_hash`；
- `auth_sessions`，保存刷新会话的哈希、主体、租户、过期时间与撤销时间。

邮箱和密码列允许为空，以兼容尚未配置登录凭据的历史数据。新注册用户和种子演示账号
会写入规范化邮箱与 Argon2 密码哈希。密码和哈希不会出现在 API 响应中。

## 令牌与 Cookie

| 项目 | 设计 |
|---|---|
| 登录凭证 | 邮箱 + 密码，服务端使用 Argon2 校验 |
| 访问令牌 | 沿用现有 HMAC-SHA256 签名令牌，有效期 15 分钟 |
| 刷新令牌 | 随机不透明值，服务端只保存 SHA-256 哈希，有效期 7 天 |
| 浏览器存储 | 访问令牌仅在内存；刷新令牌使用 `HttpOnly` Cookie |
| Cookie 路径 | `/api/auth` |
| 刷新行为 | 刷新时撤销旧会话并轮换新令牌 |
| 退出行为 | 撤销当前刷新会话并清除 Cookie |

客户和运营使用不同的刷新 Cookie：

```text
shopcare_user_refresh
shopcare_operator_refresh
```

刷新 Cookie 开发环境不要求 HTTPS；生产环境要求 `REFRESH_COOKIE_SECURE=true`，同时要求
`APP_ENV=production`、`AUTH_MODE=signed` 和非空的 `PRINCIPAL_SIGNING_SECRET`。

## 接口

| 接口 | 作用 |
|---|---|
| `POST /api/auth/register` | 客户注册并登录 |
| `POST /api/auth/login` | 客户登录 |
| `POST /api/auth/operator/login` | 运营登录 |
| `POST /api/auth/refresh` | 客户刷新会话 |
| `POST /api/auth/operator/refresh` | 运营刷新会话 |
| `POST /api/auth/logout` | 客户退出 |
| `POST /api/auth/operator/logout` | 运营退出 |
| `GET /api/auth/me` | 获取客户身份 |
| `GET /api/auth/operator/me` | 获取运营身份 |

`/api/chat`、`/api/returns`、`/api/notifications` 只接受客户身份；`/api/ops` 和
`/api/ops/reliability` 只接受运营身份。支付回调继续使用回调签名，不依赖登录 Cookie。

## 前端行为

- 未登录时显示登录或注册界面；
- 登录成功后显示原聊天台或运营工作台；
- 页面刷新时，后台使用刷新 Cookie 自动恢复登录；
- 请求遇到 401 时刷新一次并重试，刷新失败后回到登录界面；
- 退出登录会调用服务端撤销刷新会话；
- 登录页提供演示账号填入按钮；
- 原先的演示用户切换、操作员 ID 输入框、手工 token 注入逻辑已移除。

## 演示账号

| 身份 | 邮箱 | 密码 |
|---|---|---|
| 客户 A | `demo-user-a@example.com` | `ShopCareDemo123!` |
| 客户 B | `demo-user-b@example.com` | `ShopCareDemo123!` |
| 售后客服 | `demo-agent@example.com` | `ShopCareAgent123!` |
| 主管 | `demo-supervisor@example.com` | `ShopCareSupervisor123!` |

这些账号仅用于演示环境。正式部署时应替换凭据，并关闭公开演示入口。

## 测试与验证

后端测试覆盖：

- 注册、邮箱规范化和重复邮箱；
- 密码哈希与错误密码；
- 刷新令牌轮换、过期、撤销和主体类型绑定；
- 客户与运营接口互相隔离；
- 停用运营不能登录；
- 签名模式下伪造 `X-User-Id` 请求头被拒绝；
- 生产配置缺少签名密钥或安全 Cookie 时拒绝启动；
- `0007_authentication` 迁移和旧数据库升级。

前端已通过 TypeScript 类型检查和生产构建；使用无头浏览器验证了：

- 登录页渲染；
- 演示客户登录后进入客服台；
- `localStorage` 中没有访问令牌；
- 刷新 Cookie 为 `HttpOnly`、路径为 `/api/auth`；
- 页面刷新后自动恢复登录；
- 退出后刷新 Cookie 被清除；
- 运营账号登录后进入工作台。

## 当前边界

- 刷新会话仍由单进程内存限流和普通数据库表承载；
- 运营账号目前由种子数据创建，没有运营管理后台；
- 浏览器侧的 `HttpOnly` Cookie 依赖同源部署和 HTTPS；
- 实时人工客服、邮箱验证和密码找回不在本阶段范围。
