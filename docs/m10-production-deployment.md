# M10：容器化与生产部署

## 目标

把项目从“本机能运行”推进到“单实例可部署”：

- 一个镜像同时包含前端构建产物和后端；
- 线上业务数据库使用 PostgreSQL；
- 容器启动时自动执行迁移；
- 演示数据只在空库初始化时写入，重启不会重复创建；
- 生产环境拒绝弱配置；
- 未配置模型密钥时，手工业务链路仍可运行；
- 提供可复用的 Docker Compose 和部署检查清单。

## 部署架构

```text
浏览器
  │ HTTPS
  ▼
平台反向代理（TLS）
  │
  ▼
App 容器（FastAPI + 内置前端 + 单一 Uvicorn 进程）
  ├── 认证、订单、退货、通知、运营接口
  ├── LangGraph Agent（配置了 DeepSeek 密钥时启用）
  ├── Outbox Worker（同进程）
  └── SQLAlchemy → PostgreSQL
                      （业务数据）
  └── /var/lib/shopcare/checkpoints.db
                      （聊天检查点，建议挂持久化卷）
```

当前按**单实例**设计。不要把同一个数据库接到多个 App 副本上，除非先完成“独立 Outbox Worker、共享限流、PostgreSQL 聊天检查点”等改造。

## 镜像与启动

关键文件：

- `Dockerfile`：多阶段构建，Node 构建前端，Python 运行后端；
- `docker-compose.yml`：PostgreSQL 16 + App + 两个命名卷；
- `.dockerignore`：排除本地虚拟环境、测试产物和任何 `.env`；
- `scripts/docker_entrypoint.py`：迁移、可选种子、启动单个 Uvicorn；
- `scripts/bootstrap_db.py`：安全数据库初始化；
- `.env.docker.example`：兼容本地演示的容器环境变量模板。

容器启动顺序：

1. 等待数据库可用；
2. 执行 Alembic 升级；
3. 检查是否为空业务库；
4. 如果 `SEED_DEMO_DATA=true` 且数据库没有任何用户、运营、商品、订单或工单，写入演示数据；
5. 启动 Uvicorn。

因此容器重启不会重置数据库，也不会重复写入演示账号。

## 本地 Docker 演示

复制环境模板并替换数据库密码和签名密钥。签名密钥至少 32 位：

```powershell
Copy-Item .env.docker.example .env.docker
# 编辑 .env.docker 中的 POSTGRES_PASSWORD 和 PRINCIPAL_SIGNING_SECRET
docker compose --env-file .env.docker up --build
```

打开：

- 用户端：`http://127.0.0.1:8000`
- 运营端：`http://127.0.0.1:8000/ops`
- 健康检查：`http://127.0.0.1:8000/health`

本地实例默认：

- `APP_ENV=development`
- `REFRESH_COOKIE_SECURE=false`
- `DEMO_MODE=true`
- `SEED_DEMO_DATA=true`
- `DEEPSEEK_API_KEY` 留空时，订单、退货、运营和通知仍然可用，智能客服返回安全的模型不可用提示。

停止服务：

```powershell
docker compose --env-file .env.docker down
```

清空本地演示数据并重新初始化：

```powershell
docker compose --env-file .env.docker down -v
docker compose --env-file .env.docker up --build
```

## Render Blueprint

仓库根目录的 `render.yaml` 提供 Render 一键部署配置：

- Web Service 使用 Docker 运行时、免费计划、新加坡区域；
- PostgreSQL 16 使用免费计划、仅内部网络访问；
- `DATABASE_URL` 通过 `fromDatabase.connectionString` 自动注入；
- `PRINCIPAL_SIGNING_SECRET` 由 Render 生成；
- `APP_ENV=production`、`REFRESH_COOKIE_SECURE=true`；
- `DEMO_MODE=true`、`SEED_DEMO_DATA=true`；
- 部署触发条件为 GitHub CI 检查通过（`autoDeployTrigger: checksPass`）。

部署步骤：

1. 推送包含 `render.yaml` 的 `main` 分支并等待 CI 通过；
2. 打开 [Deploy to Render](https://render.com/deploy?repo=https://github.com/xulianwen-hub/customer_service_agent)；
3. 用 Render 账号登录并授权 GitHub 仓库；
4. 确认 Blueprint 中的 Web Service 和 PostgreSQL，创建资源；
5. 等待构建完成，记录生成的 `onrender.com` 地址；
6. 在 `/health` 和客户门户各访问一次，验证冷启动、登录和订单列表。

可选环境变量：

- 启用智能客服：在 Render Dashboard 添加 `DEEPSEEK_API_KEY`，然后手动重新部署；
- 启用支付回调：添加 `PAYMENT_CALLBACK_SECRET`。

免费计划限制：

- 免费 Web Service 15 分钟无请求后休眠，首次访问约需一分钟唤醒；
- 免费 PostgreSQL 30 天后过期，长期使用需要升级数据库计划或改用外部 PostgreSQL；
- 免费 Web Service 不支持持久化磁盘，聊天检查点会在实例重启后丢失；
- 这些限制不影响订单、退货、运营和通知数据，因为它们存放在 PostgreSQL 中。

## 生产环境变量

必须设置：

| 变量 | 要求 |
|---|---|
| `DATABASE_URL` | PostgreSQL URL，例如 `postgresql+psycopg://user:pass@host:5432/db` |
| `APP_ENV` | `production` |
| `AUTH_MODE` | `signed` |
| `PRINCIPAL_SIGNING_SECRET` | 至少 32 位的随机值，不能使用开发默认值 |
| `REFRESH_COOKIE_SECURE` | `true` |
| `SEED_DEMO_DATA` | 公网演示可为 `true`；正式业务应为 `false` |

建议/可选设置：

| 变量 | 作用 |
|---|---|
| `DEMO_MODE` | 是否允许新注册用户载入演示订单 |
| `DEEPSEEK_API_KEY` | 启用 Agent；不填则手工门户仍可用 |
| `PAYMENT_CALLBACK_SECRET` | 启用支付回调签名校验 |
| `CHECKPOINT_DATABASE_PATH` | 聊天检查点文件路径，建议放在持久化卷中 |
| `PORT` | 平台注入的监听端口；容器默认 8000 |
| `FORWARDED_ALLOW_IPS` | 反向代理信任范围，平台部署默认 `*` |
| `OUTBOX_POLL_INTERVAL_SECONDS` | 异步退款轮询间隔 |

数据库 URL 会自动兼容平台常见的 `postgres://` 和 `postgresql://` 写法；应用会使用镜像内安装的 `psycopg` 驱动。

## 公网部署检查清单

- 使用 HTTPS，并确认 `REFRESH_COOKIE_SECURE=true`；
- 数据库对外不可直接访问，只允许 App 访问；
- `PRINCIPAL_SIGNING_SECRET` 和数据库密码由平台密钥管理，不进入 Git；
- 如果启用 Agent，使用单独的演示 API Key，并在平台设置消费限制；
- 为应用配置持久化磁盘挂载到 `/var/lib/shopcare`，否则容器重启会丢失聊天检查点；
- 公网演示不要使用真实客户数据；
- 部署后检查 `/health`、登录、订单列表、退货申请和运营工作台；
- 如果平台对空闲实例自动休眠，首次访问可能有冷启动延迟。

演示账号是公开的，只用于展示，不应视为正式业务账号。

## 验证记录

已在本地 Docker Desktop 上完成：

- 构建多阶段镜像；
- 在容器中启动 PostgreSQL 16；
- 自动迁移到 `0007_authentication`；
- 首次启动写入 2 个用户、2 个运营人员、10 笔订单；
- 重启后跳过重复种子；
- 用户登录、订单查询、创建退货；
- 运营认领、审核通过；
- 用户收到审核通过通知；
- 未配置 DeepSeek 密钥时，聊天接口返回 `model_unavailable` 安全错误；
- Docker 健康检查通过。

CI 中新增了 `Container build and smoke test` 任务，使用 PostgreSQL 服务验证镜像启动、登录和订单查询。
