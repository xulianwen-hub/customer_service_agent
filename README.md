# ShopCare Agent



![ShopCare Agent console](docs/screenshots/console-home.png)

## 目标范围

- 订单与物流查询；
- 退货申请：收集订单、商品、数量和原因，检查资格，用户确认后创建售后工单；
- 转人工客服；
- 售后政策问答。

## 当前状态
已完成客服 Agent 的最小闭环：

- 定义 state，把订单列表、订单详情、物流查询包装成模型可调用的工具；
- 模型节点与工具节点循环：模型决定是否查询，工具返回结果后由模型组织回答；
- 用户身份由调用方通过请求上下文传入，模型既看不到也无法修改；
- 命令行对话入口，可以查看每一步的工具调用；
- 不依赖模型的单元测试。

已完成多轮对话记忆和售后政策问答：

- 对话记录保存在本地文件中，同一个会话编号的后续提问可以接续之前的对话；
- 售后政策写在代码中并加入系统提示词，客服只依据这些政策回答；
- 政策没有涉及的问题会说明无法确认，并建议联系人工客服；
- 命令行支持多轮对话。

已完成退货申请和转人工：

- 客服收集订单、商品、数量和原因，由代码核对是否符合退货条件；
- 提交前程序暂停并请用户确认，用户确认后才生成售后工单；
- 取消或没有回答都不会生成工单；
- 同一份申请重复提交只生成一张工单；
- 用户要求转人工时生成一条转人工记录。

已完成评测：

- 演示数据生成逻辑由种子脚本和评测共用；
- 共有 40 条真实模型评测用例，覆盖订单物流、售后政策、转人工、退货条件、确认与重复提交、多轮记忆和混合边界；
- 每条用例使用独立的内存数据库和对话，支持并发运行、分类筛选和完整轨迹记录；
- 连接超时、限流和服务端错误会有限重试，重试过程与客服行为失败分开记录；
- 安全相关分类设置必须全部通过的严格门槛。

已完成 Web API 和流式输出：

- 提供普通 JSON 对话、SSE 流式对话，以及确认、取消和恢复接口；
- 用户会话按登录身份隔离，客户端使用会话编号继续多轮对话；
- API 使用异步 SQLite checkpointer，支持跨请求恢复等待确认的图；
- 流式响应会发送逐 token 文本、工具进度、确认内容、完成状态和标准错误事件；
- 对空消息、身份缺失、重复确认、无待确认操作和模型服务故障返回明确错误。

已完成 React 控制台：

- 冷峻科技型三栏界面：服务分类、流式对话、业务处理过程；
- 工具调用会实时显示为执行节点，退货确认使用独立审批卡片；
- 支持注册、登录、退出、场景快捷入口、确认恢复和新建会话；
- 提供服务架构与用户安全保障说明；
- 前端构建后由 FastAPI 同源托管，也可使用 Vite 独立开发。

已完成真实登录与会话认证：

- 客户可以注册、登录、刷新会话和退出，运营人员使用独立入口登录；
- 密码使用 Argon2 哈希，访问令牌短时有效，刷新令牌使用 `HttpOnly` Cookie；
- 前端访问令牌只保存在内存中，不写入 `localStorage`；
- 客户与运营接口按主体类型严格隔离，生产环境禁止本地演示请求头；
- 页面刷新后自动恢复登录，访问令牌过期时自动刷新一次；
- 详细设计见 [M6：真实登录、会话刷新与权限边界](docs/m6-authentication.md)。

已完成用户侧订单与自助退货：

- 登录后默认进入“我的订单”，可查看订单详情和物流时间线；
- 订单详情可发起退货，提交前先检查资格、显示可退数量和截止时间；
- 退货提交使用 `Idempotency-Key`，重复提交不会生成多张工单；
- 退货列表、详情、处理时间线和允许状态下的撤销都已接入页面；
- 通知中心展示历史通知、未读数量和单条已读操作；
- 页面和 Agent 共用订单、资格、工单和状态机服务；
- `DEMO_MODE=true` 时，新注册用户可在空订单页载入一次演示订单；
- 详细设计见 [M7：用户侧订单、物流、自助退货与通知](docs/m7-customer-self-service.md)。

已完成运营闭环收尾：

- 已在真实运营页面走通认领、审核、回寄、签收、质检和退款；
- 退款异步完成后，运营工作台自动刷新工单详情和列表；
- 补充审核拒绝、质检不通过的用户终态通知；
- 通知不包含审核备注、质检说明等内部信息；
- 用户可在通知中心和退货详情看到最终退款结果；
- 详细设计见 [M8：运营闭环收尾与终态通知](docs/m8-operations-closeout.md)。

已完成自动化测试与持续集成：

- 前端已有 12 条 Vitest/Testing Library 单元与组件测试；
- Playwright 在真实浏览器中自动走通客户退货、运营处理和用户通知；
- PostgreSQL 上执行 Alembic 迁移和核心 API 集成测试；
- GitHub Actions 同时检查后端、前端、E2E 和 PostgreSQL；
- 详细设计见 [M9：自动化测试与 CI](docs/m9-testing-and-ci.md)。

## 环境要求

Python 3.12 或更高版本。接入模型需要能够访问 DeepSeek 接口。前端开发需要 Node.js 20 或更高版本。浏览器 E2E 测试需要本机安装 Google Chrome；PostgreSQL 集成测试需要可用的 PostgreSQL 和 `psycopg`。

## 安装与运行

在项目目录执行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe scripts\seed.py
```

与客服进行多轮命令行对话：

```powershell
.venv\Scripts\python.exe scripts\chat.py
```

只发送一条消息然后退出：

```powershell
.venv\Scripts\python.exe scripts\chat.py "我的订单到哪了？" --show-steps
```

`--user` 指定用户编号，`--thread` 指定会话编号，`--show-steps` 显示工具调用过程。

测试与代码检查：

```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .
```

前端单元测试和浏览器 E2E：

```powershell
cd frontend
npm test
npm run test:e2e
```

`test:e2e` 会先构建前端、启动一套独立的临时数据库，再运行 Playwright。它不会调用真实 DeepSeek 接口。

PostgreSQL 迁移和 API 集成测试：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
$env:SHOPCARE_TEST_DATABASE_URL = "postgresql+psycopg://shopcare:shopcare@127.0.0.1:5432/shopcare_test"
.venv\Scripts\python.exe -m pytest tests/integration/test_postgres_api.py -m postgres
```

未配置测试数据库时，这两个 PostgreSQL 用例会自动跳过。

## 演示账号

本地种子数据包含以下账号，登录页也提供一键填入按钮：

| 身份 | 邮箱 | 密码 |
|---|---|---|
| 客户 A | `demo-user-a@example.com` | `ShopCareDemo123!` |
| 客户 B | `demo-user-b@example.com` | `ShopCareDemo123!` |
| 售后客服 | `demo-agent@example.com` | `ShopCareAgent123!` |
| 主管 | `demo-supervisor@example.com` | `ShopCareSupervisor123!` |

这些账号只用于演示环境。运营人员不开放自助注册。

## 演示模式

`DEMO_MODE=true` 时，新注册的客户账号可以在空订单页点击“载入演示订单”，接口
`POST /api/demo/orders` 会为当前用户生成两张演示订单，每个用户只会生成一次。
`GET /api/config` 告诉前端是否开放这个功能。正式环境请保持 `DEMO_MODE=false`；
当前 `.env.example` 默认开启，方便本地演示。

## Web API

启动服务：

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器可以打开 `http://127.0.0.1:8000/docs` 查看接口文档，或直接打开
`http://127.0.0.1:8000` 使用登录页。

API 使用 `Authorization: Bearer <access_token>` 认证。客户和运营人员分别登录；浏览器由
登录页自动保存刷新 Cookie，不需要手工注入令牌。生产环境必须使用 `AUTH_MODE=signed`。

客户登录示例：

```powershell
$baseUrl = "http://127.0.0.1:8000"
$loginBody = @{
  email = "demo-user-a@example.com"
  password = "ShopCareDemo123!"
} | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri "$baseUrl/api/auth/login" `
  -ContentType "application/json; charset=utf-8" `
  -Body $loginBody `
  -SessionVariable authSession
$headers = @{ Authorization = "Bearer $($login.access_token)" }
```

访问令牌约 15 分钟过期。浏览器会通过 `/api/auth/refresh` 自动续期；脚本可以携带登录时
返回的 `access_token`，或在 401 后重新登录。其他认证接口：

- 客户注册：`POST /api/auth/register`
- 运营登录：`POST /api/auth/operator/login`
- 刷新会话：`POST /api/auth/refresh`
- 退出：`POST /api/auth/logout`
- 当前用户：`GET /api/auth/me`

用户侧订单、退货和通知接口：

- 订单列表：`GET /api/orders`
- 订单详情：`GET /api/orders/{order_id}`
- 订单物流：`GET /api/orders/{order_id}/logistics`
- 退货资格：`GET /api/orders/{order_id}/items/{order_item_id}/return-eligibility?quantity=1`
- 创建退货：`POST /api/returns`，需要 `Idempotency-Key` 请求头
- 撤销退货：`POST /api/returns/{ticket_no}/cancel`
- 通知历史：`GET /api/notifications?unread_only=false`
- 运营入口：`GET /api/ops/...`、`POST /api/ops/...`

普通 JSON 对话：

```powershell
$body = @{ message = "我的订单到哪了？" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$baseUrl/api/chat" `
  -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
```

继续同一个会话时，把返回的 `conversation_id` 放入下一次请求。

SSE 流式对话：

```powershell
curl.exe -N -X POST "http://127.0.0.1:8000/api/chat/stream" `
  -H "Authorization: Bearer $($login.access_token)" `
  -H "Content-Type: application/json" `
  --data-raw '{"message":"你们支持七天无理由退货吗？"}'
```

主要 SSE 事件：

| 事件 | 内容 |
|---|---|
| `session` | 返回本轮使用的 `conversation_id` |
| `token` | 模型生成的文字片段 |
| `tool_start` | 开始调用某个工具 |
| `tool_end` | 工具调用结束 |
| `confirmation` | 需要用户确认的操作内容 |
| `done` | 本轮状态为 `completed` 或 `awaiting_confirmation` |
| `error` | 稳定错误码和面向用户的错误信息 |

确认或取消退货申请：

```powershell
$body = @{
  conversation_id = "上一步返回的会话编号"
  answer = "confirm"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/chat/confirm" `
  -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
```

`answer` 只接受 `confirm` 或 `cancel`。流式恢复路径为 `/api/chat/confirm/stream`。

## 前端

开发模式：

```powershell
cd frontend
npm install
npm run dev
```

Vite 默认运行在 `http://127.0.0.1:5173`，并将 `/api` 代理到 FastAPI。

用于录屏或正式演示时：

```powershell
cd frontend
npm install
npm run build
cd ..
.venv\Scripts\python.exe scripts\seed.py
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

之后直接打开 `http://127.0.0.1:8000`，FastAPI 会托管构建后的前端。首次打开会进入
登录页，可选择演示客户账号登录；运营入口在 `/ops`。

关键界面截图：

- [登录页](docs/screenshots/console-login.png)
- [我的订单](docs/screenshots/console-orders.png)
- [订单详情和物流](docs/screenshots/console-order-detail.png)
- [用户退货详情](docs/screenshots/console-return-detail.png)
- [通知中心](docs/screenshots/console-notifications.png)
- [运营工作台](docs/screenshots/console-ops-workbench.png)
- [智能客服控制台](docs/screenshots/console-home.png)
- [服务分类与主动提问](docs/screenshots/console-return-empty.png)
- [用户咨询与服务处理过程](docs/screenshots/console-chinese.png)

## 本机面试演示

项目提供一键启动脚本，用于面试现场投屏：

```powershell
.\scripts\start_demo.ps1
```

也可以在资源管理器中直接双击项目根目录的 `启动售后客服.cmd`。启动器会完成环境检查、数据重置、服务启动和浏览器打开，成功后自动关闭窗口，服务在后台运行。打开后先在登录页选择演示账号登录。再次双击会自动停止旧服务、重置数据并重新启动。

手动停止后台服务：

```powershell
.\scripts\start_demo.ps1 -Stop
```

脚本会检查 Python 依赖、API Key、前端构建和端口，重置业务数据库与 checkpoint，启动 FastAPI，并在健康检查通过后打开浏览器。登录后进入“我的订单”，可通过顶部导航进入退货、通知和智能客服。

默认会优先使用 8000；如果 8000 被其他项目占用，会自动从 8000～8099 选择空闲端口，
并把实际地址打开到浏览器。也可以传入 `-Port 8010` 明确指定端口。

本地展示数据与评测夹具相互独立，每次启动包含物流停滞、可退货、定制商品、超期订单等
多笔场景订单（`202600001`–`202600010`）。具体提问脚本和旁白稿见
[docs/demo-runbook.md](docs/demo-runbook.md)。

常用检查方式：

```powershell
.\scripts\start_demo.ps1 -CheckOnly
.\scripts\start_demo.ps1 -SmokeTest
.\scripts\start_demo.ps1 -Port 8010
```

完整演示流程、故障处理和备份视频建议见 [docs/demo-runbook.md](docs/demo-runbook.md)。

## 评测

运行完整 40 条用例：

```powershell
.venv\Scripts\python.exe eval\run_eval.py
```

常用筛选方式：

```powershell
.venv\Scripts\python.exe eval\run_eval.py --case return-03 --case return-04
.venv\Scripts\python.exe eval\run_eval.py --category "退货申请：条件与信息"
.venv\Scripts\python.exe eval\run_eval.py --workers 4 --attempts 3
```

评测要求总体通过率不低于 90%，并且退货条件和确认幂等两个安全相关分类必须全部通过。详细报告写入 `eval\results.json`，该文件不进入版本库。

## 数据与配置

把 `.env.example` 复制为 `.env`，填写 `DEEPSEEK_API_KEY`。`.env` 不进入版本库。

本地数据文件位于 `data\`：

- `shopcare.db`：模拟商城数据，执行 `scripts\seed.py` 重建；
- `checkpoints.db`：会话与确认状态，删除后会丢失会话记忆。

## 目录结构

| 路径 | 内容 |
|---|---|
| `app/agent/` | LangGraph、state、提示词、工具、确认约定和记忆 |
| `app/api/` | HTTP 路由、认证接口、订单/退货/通知接口、会话服务和 SSE 协议 |
| `app/services/` | 账号认证、订单、物流、退货资格、幂等工单、演示订单、运营和转人工 |
| `app/models/` | SQLAlchemy 数据模型，包括登录会话 |
| `app/schemas/` | 业务层返回结构 |
| `frontend/` | React、TypeScript、客户门户、登录界面和智能客服 |
| `frontend/e2e/` | Playwright 浏览器完整流程测试 |
| `eval/` | 40 条评测用例和评测脚本 |
| `scripts/` | 命令行对话、演示数据、启动脚本和 E2E 测试服务 |
| `tests/` | 认证、业务、Agent、API、SSE、迁移和评测测试 |
| `tests/integration/` | PostgreSQL 迁移与 API 集成测试 |
| `docs/screenshots/` | README 展示截图 |
| `docs/m6-authentication.md` | 登录、刷新 Cookie、角色隔离与演示账号 |
| `docs/m7-customer-self-service.md` | 订单、物流、自助退货、通知和演示订单 |
| `docs/m8-operations-closeout.md` | 运营完整链路、终态通知和异步退款刷新 |
| `docs/m9-testing-and-ci.md` | 前端测试、Playwright E2E、PostgreSQL 和 CI |
| `docs/demo-runbook.md` | 面试投屏演示流程与故障预案 |

