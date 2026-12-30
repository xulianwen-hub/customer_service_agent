# ShopCare 安心售后平台

[![CI](https://github.com/xulianwen-hub/customer_service_agent/actions/workflows/ci.yml/badge.svg)](https://github.com/xulianwen-hub/customer_service_agent/actions/workflows/ci.yml)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/xulianwen-hub/customer_service_agent)

一个可运行、可测试、可容器化部署的售后服务平台：客户可以查看订单与物流、提交和撤销退货、接收处理通知；运营人员可以在工作台完成认领、审核、回寄登记、仓库签收、质检和退款；内置一个受约束的 LangGraph 客服 Agent，把 AI 对话能力接到同一套确定性业务服务上。

## 界面预览

| 客户门户 | 运营工作台 |
|---|---|
| ![客户订单列表](docs/screenshots/console-orders.png) | ![运营工作台](docs/screenshots/console-ops-workbench.png) |

更多截图见 [docs/screenshots](docs/screenshots)。

## 公网演示

点击上方的 Deploy to Render 按钮，用 Render 账号连接本仓库后，会创建 Web Service 和 PostgreSQL 数据库。Blueprint 在 `render.yaml` 中，默认使用新加坡区域、Docker 构建、生产环境签名密钥和自动迁移。

Render 免费计划有几个限制：

- 免费 Web Service 空闲 15 分钟后会休眠，首次访问需要冷启动；
- 免费 PostgreSQL 创建 30 天后过期，长期演示需要升级数据库计划或改用外部 PostgreSQL；
- 免费 Web Service 不能挂载持久化磁盘，聊天检查点会在实例重启后丢失；
- 未配置 `DEEPSEEK_API_KEY` 时，订单、退货、运营和通知功能仍可使用，智能客服返回模型不可用提示。部署后可在 Render 的 Environment 页面添加受限 Key。

## 功能范围

| 角色 | 能力 |
|---|---|
| 客户 | 注册、登录、查看订单/物流、检查退货资格、提交退货、撤销退货、查看进度和通知 |
| 运营客服 | 查询工单、认领/释放、审核、登记回寄物流、签收、质检、发起退款 |
| 主管 | 释放他人工单、重新投递支付死信 |
| 智能客服 | 查询订单/物流、售后政策问答、收集退货信息、生成退货确认卡片 |

页面和 Agent 共用订单、资格、工单和状态机服务。模型只负责理解意图和组织回答；金额、权限、订单归属、退货资格和状态转移都由后端事务和确定性规则控制。

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | React 19、TypeScript、Vite、React Router |
| 后端 | FastAPI、SQLAlchemy 2、Alembic、Pydantic v2 |
| Agent | LangGraph、LangChain、DeepSeek（OpenAI 兼容接口） |
| 认证与安全 | Argon2、短时访问令牌、可撤销刷新会话、HttpOnly Cookie |
| 数据与异步 | PostgreSQL / SQLite、事务性 Outbox、幂等命令 |
| 测试 | pytest、Vitest、Testing Library、Playwright |
| 工程化 | Docker、Docker Compose、GitHub Actions |

## 系统结构

```text
React 客户门户 / 运营工作台
          │ 同源 HTTP + SSE
          ▼
       FastAPI
       ├── 认证 / 订单 / 退货 / 通知 / 运营 API
       ├── LangGraph Agent → 确定性业务工具
       └── SQLAlchemy ──→ PostgreSQL（本地可用 SQLite）
                         └── Outbox Worker → 支付适配器
```

## 关键工程点

- **权限隔离**：客户和运营接口使用不同主体类型与 Cookie，前端令牌只保存在内存。
- **交易与幂等**：退货创建使用 `Idempotency-Key`，重复提交不会重复生成工单。
- **状态机**：审核、回寄、签收、质检、退款和撤销都通过明确的领域状态转移。
- **可靠异步**：退款通过事务性 Outbox 交给后台 Worker，失败可重试，异常会进入死信。
- **用户通知**：审核、质检、退款等关键节点写入持久化通知，支持未读数和历史列表。
- **受控 Agent**：Agent 不能绕过订单归属、退货资格和权限校验。
- **可降级启动**：未配置 DeepSeek 密钥时，订单、退货和运营门户仍可运行，聊天返回安全错误提示。
- **自动化验证**：后端测试、前端组件测试、真实浏览器 E2E、PostgreSQL 集成测试和容器冒烟检查。

## 本地运行

### 方式一：Docker Compose（推荐）

需要 Docker Desktop 或兼容 Docker Engine。

```powershell
Copy-Item .env.docker.example .env.docker
# 编辑 .env.docker，替换 POSTGRES_PASSWORD 和 PRINCIPAL_SIGNING_SECRET
docker compose --env-file .env.docker up --build
```

打开：

- 客户门户：`http://127.0.0.1:8000`
- 运营工作台：`http://127.0.0.1:8000/ops`
- 健康检查：`http://127.0.0.1:8000/health`

容器首次启动会自动执行迁移并在空数据库中写入演示数据；重启不会重复写入。清空演示数据：

```powershell
docker compose --env-file .env.docker down -v
docker compose --env-file .env.docker up --build
```

### 方式二：本机 Python + Vite

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe scripts\seed.py
cd frontend
npm install
npm run build
cd ..
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Windows 投屏演示可以直接运行：

```powershell
.\scripts\start_demo.ps1
```

## 演示账号

| 身份 | 邮箱 | 密码 |
|---|---|---|
| 客户 A | `demo-user-a@example.com` | `ShopCareDemo123!` |
| 客户 B | `demo-user-b@example.com` | `ShopCareDemo123!` |
| 售后客服 | `demo-agent@example.com` | `ShopCareAgent123!` |
| 主管 | `demo-supervisor@example.com` | `ShopCareSupervisor123!` |

这些账号只用于演示环境。

## 测试与 CI

```powershell
# 后端
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .

# 前端组件测试与浏览器 E2E
cd frontend
npm test
npm run test:e2e
```

`npm run test:e2e` 会启动独立临时数据库和测试服务，不调用真实模型。PostgreSQL 测试需要设置：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
$env:SHOPCARE_TEST_DATABASE_URL = "postgresql+psycopg://shopcare:shopcare@127.0.0.1:5432/shopcare_test"
.venv\Scripts\python.exe -m pytest tests/integration/test_postgres_api.py -m postgres
```

GitHub Actions 当前包含五个任务：

1. Backend tests and lint
2. Frontend tests and build
3. Browser E2E
4. PostgreSQL migrations and API
5. Container build and smoke test

详细说明见 [M9：自动化测试与 CI](docs/m9-testing-and-ci.md)。

## 生产部署

项目提供多阶段 `Dockerfile`、PostgreSQL Compose、生产环境变量校验、启动迁移和安全演示数据初始化。核心要求：

- `APP_ENV=production`
- `AUTH_MODE=signed`
- 至少 32 位随机 `PRINCIPAL_SIGNING_SECRET`
- `REFRESH_COOKIE_SECURE=true`
- 业务数据库使用 PostgreSQL

未配置模型密钥也不影响手工业务链路；配置 `DEEPSEEK_API_KEY` 后可以同时启用智能客服。完整部署说明、单实例限制和检查清单见 [M10：容器化与生产部署](docs/m10-production-deployment.md)。

## Agent 评测

项目保留一套 40 条真实模型评测用例，覆盖订单物流、售后政策、转人工、退货条件、确认幂等和多轮记忆：

```powershell
.venv\Scripts\python.exe eval\run_eval.py --workers 4 --attempts 3
```

评测会调用真实模型，结果写入 `eval/results.json`，该文件不进入版本库。

## 主要接口

| 接口 | 作用 |
|---|---|
| `/api/auth/*` | 注册、登录、刷新、退出、当前身份 |
| `/api/orders*` | 当前用户的订单、物流和退货资格 |
| `/api/returns*` | 创建、查看、撤销退货 |
| `/api/notifications*` | 通知历史、未读数和已读操作 |
| `/api/ops/*` | 运营工作台与权限控制 |
| `/api/chat*` | JSON/SSE 对话与确认恢复 |
| `/health` | 健康检查 |

接口文档在运行后可访问 `/docs`。

## 目录结构

| 路径 | 内容 |
|---|---|
| `app/` | FastAPI、SQLAlchemy 模型、业务服务、Agent |
| `frontend/` | React 客户门户与运营工作台 |
| `frontend/e2e/` | Playwright 浏览器流程 |
| `migrations/` | Alembic 数据库迁移 |
| `tests/` | 后端单元、API、迁移和集成测试 |
| `scripts/` | 种子、迁移、演示启动、容器入口和 E2E 服务 |
| `docs/` | 设计、测试、部署和演示文档 |
| `Dockerfile` / `docker-compose.yml` | 容器与本地 PostgreSQL 部署 |
| `render.yaml` | Render Blueprint 公网演示配置 |

## 文档

- [M6：真实登录、会话刷新与权限边界](docs/m6-authentication.md)
- [M7：用户侧订单、物流、自助退货与通知](docs/m7-customer-self-service.md)
- [M8：运营闭环收尾与终态通知](docs/m8-operations-closeout.md)
- [M9：自动化测试与 CI](docs/m9-testing-and-ci.md)
- [M10：容器化与生产部署](docs/m10-production-deployment.md)
- [面试演示流程](docs/demo-runbook.md)

## 项目边界

这是一个围绕“普通退货闭环”展开的完整全栈项目，不是完整电商系统。当前不包含真实支付通道、商品/订单管理后台、图片上传、实时人工客服聊天或多实例水平扩展。单实例限制在 M10 中有明确说明。

## License

见 [LICENSE](LICENSE)。
