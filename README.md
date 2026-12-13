# ShopCare Agent

面向个人作品与面试演示的电商售后客服 Agent。当前阶段先实现可验证的模拟商城业务层，后续依次接入 RAG、LangGraph、FastAPI 对话接口和 Next.js 页面。

![ShopCare Agent console](docs/screenshots/console-home.png)

## 当前范围

- 订单与物流查询；
- PostgreSQL 模拟商城数据；
- 用户订单隔离；
- 退货资格检查；
- 售后工单幂等创建；
- 独立测试数据库及业务测试。

尚未实现：LangGraph 对话流程、模型接入、评测和对话接口。

- 定义 state，把订单列表、订单详情、物流查询包装成模型可调用的工具；
- 模型节点与工具节点循环：模型决定是否查询，工具返回结果后由模型组织回答；
- 用户身份由调用方通过请求上下文传入，模型既看不到也无法修改；
- 命令行对话入口，可以查看每一步的工具调用；
- 不依赖模型的单元测试。

尚未实现：多轮对话记忆、退货申请、转人工、售后政策问答、评测和对话接口。

- 对话记录保存在本地文件中，同一个会话编号的后续提问可以接续之前的对话，关闭程序后重新打开仍然有效；
- 售后政策写在代码中并加入系统提示词，客服只依据这些政策回答，政策没有涉及的问题会说明无法确认；
- 命令行支持多轮对话。

尚未实现：退货申请、转人工、评测和对话接口。

- 客服收集订单、商品、数量和原因，由代码核对是否符合退货条件；
- 提交前程序暂停并请用户确认，用户确认后才生成售后工单；取消或没有回答都不会生成工单；
- 同一份申请重复提交只生成一张工单；
- 用户要求转人工时生成一条转人工记录。

已完成评测：

- 演示数据生成逻辑由种子脚本和评测共用；
- 共有 40 条真实模型评测用例，覆盖订单物流、售后政策、转人工、退货条件、确认与重复提交、多轮记忆和混合边界；
- 每条用例使用独立的内存数据库和对话，支持并发运行、分类筛选、完整轨迹记录和严格分类门槛；
- 连接超时、限流和服务端错误会有限重试，重试过程与客服行为失败分开记录。

已完成 Web API 和流式输出：

- 提供普通 JSON 对话、SSE 流式对话，以及确认、取消和恢复接口；
- 用户会话按 `X-User-Id` 隔离，客户端使用会话编号继续多轮对话；
- API 使用异步 SQLite checkpointer，支持跨请求恢复等待确认的图；
- 流式响应会发送逐 token 文本、工具进度、确认内容、完成状态和标准错误事件；
- 对空消息、身份缺失、重复确认、无待确认操作和模型服务故障返回明确错误。

已完成 React 控制台：

- 冷峻科技型三栏界面：演示场景、流式对话、Agent 执行轨迹；
- 工具调用会实时显示为执行节点，退货确认使用独立审批卡片；
- 支持演示用户切换、场景快捷入口、确认恢复和新建会话；
- 提供架构说明与 40 条评测结果的交互式弹层；
- 前端构建后由 FastAPI 同源托管，也可使用 Vite 独立开发。

尚未实现：人工客服审核工单的流程。

## 环境要求

Python 3.12 或更高版本，不需要 Docker。

## 初始化与验证

在项目目录执行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe scripts\seed.py
```

与客服对话，每次调用发送一条消息：

```powershell
.venv\Scripts\python.exe scripts\chat.py "我的订单到哪了？" --show-steps
```

`--user` 指定用户编号，默认是演示用户 A（`demo-user-a`）。`--show-steps` 会显示每一步调用的工具及其返回内容。

测试与代码检查：

```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .
```

## Web API

启动服务：

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器可以打开 `http://127.0.0.1:8000/docs` 查看交互式接口文档。API 通过 `X-User-Id` 请求头识别用户，它由服务端调用链传入，不会暴露给模型。API 不会默认演示用户，因此所有对话请求都必须提供这个请求头。真实上线时应由登录鉴权中间件生成该值，而不是信任浏览器任意填写的用户编号。

普通 JSON 对话：

```powershell
$headers = @{ "X-User-Id" = "demo-user-a" }
$body = @{ message = "我的订单到哪了？" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/chat" `
  -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
```

返回示例：

```json
{
  "conversation_id": "518d6f7cfc724d8ebc35c28e74202aaa",
  "status": "completed",
  "reply": "您的订单……",
  "confirmation": null
}
```

继续同一个会话时，把返回的 `conversation_id` 放入下一次请求。服务端会把它和用户编号组合成内部 thread ID，因此不同用户即使使用相同的 `conversation_id`，也不会共享上下文。

SSE 流式对话：

```powershell
curl.exe -N -X POST "http://127.0.0.1:8000/api/chat/stream" `
  -H "X-User-Id: demo-user-a" `
  -H "Content-Type: application/json" `
  --data-raw '{"message":"你们支持七天无理由退货吗？"}'
```

主要 SSE 事件：

| 事件 | 内容 |
|---|---|
| `session` | 返回本轮使用的 `conversation_id` |
| `token` | 模型生成的文字片段 |
| `tool_start` | 开始调用某个工具，只返回工具名称 |
| `tool_end` | 工具调用结束 |
| `confirmation` | 需要用户确认的操作内容 |
| `done` | 本轮完成，状态为 `completed` 或 `awaiting_confirmation` |
| `error` | 稳定错误码和面向用户的错误信息 |

当 `done.status` 为 `awaiting_confirmation` 时，前端展示 `confirmation` 内容，然后调用确认或取消接口：

```powershell
$body = @{
  conversation_id = "上一步返回的会话编号"
  answer = "confirm"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/chat/confirm" `
  -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
```

`answer` 只接受 `confirm` 或 `cancel`。如果需要流式恢复，把路径改成 `/api/chat/confirm/stream`。确认接口会拒绝没有待确认操作的会话；会话正在等待确认时，发送新的普通消息也会返回 `409 confirmation_required`。

## 前端

前端位于 `frontend\`，使用 React、TypeScript 和 Vite，需要 Node.js 20 或更高版本。

开发模式需要同时运行两个服务。先启动 API：

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

再启动前端：

```powershell
cd frontend
npm install
npm run dev
```

浏览器打开 `http://127.0.0.1:5173`。Vite 会把 `/api` 代理到 FastAPI。

用于录屏或正式演示时，构建前端：

```powershell
cd frontend
npm install
npm run build
cd ..
.venv\Scripts\python.exe scripts\seed.py
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

之后直接打开 `http://127.0.0.1:8000`，FastAPI 会托管构建后的同源前端。`scripts\seed.py` 会恢复演示数据，建议在录制前执行。

关键界面截图：

- [退货确认状态](docs/screenshots/console-confirmation.png)
- [确认后的工单结果](docs/screenshots/console-completed.png)
- [评测质量面板](docs/screenshots/console-evaluation.png)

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

`--workers` 控制并发数，`--attempts` 控制单条用例遇到瞬时 API 错误时的最多尝试次数。每条用例使用独立的演示数据和对话，不会读写正式的 `shopcare.db` 或 `checkpoints.db`。

评测要求总体通过率不低于 90%，并且“退货申请：条件与信息”和“确认与重复提交”两个安全相关分类必须全部通过。脚本会打印每条用例的结果，并将包含工具调用、回答、确认暂停、工单和转人工次数的详细报告写入 `eval\results.json`。该文件不进入版本库。

`scripts\seed.py` 会重建 `data\shopcare.db` 并写入演示数据，已有的演示数据会被清空。演示数据里的退货有效期从脚本执行时开始计算，演示前请重新执行一次。

单元测试使用内存数据库，不会读写 `data\shopcare.db`。

- `shopcare.db`：模拟商城数据。`scripts\seed.py` 会重建它并写入演示数据，已有的演示数据会被清空。演示数据里的退货有效期从脚本执行时开始计算，演示前请重新执行一次。
- `checkpoints.db`：各会话的对话记录。删除它会让客服忘记所有会话。

单元测试使用内存数据库和临时的检查点文件，不会读写这两个文件。

## 配置

接入模型需要 DeepSeek 的 API 密钥：把 `.env.example` 复制为 `.env`，并在其中填写 `DEEPSEEK_API_KEY`。`.env` 不进版本库。

## 目录结构

| 路径 | 内容 |
|---|---|
| `app/agent/graph.py` | 组装中心：定义节点和连线，编译成可以运行的图 |
| `app/agent/state.py` | state：节点之间传递的数据 |
| `app/agent/context.py` | 请求上下文：本次是哪个用户在提问 |
| `app/agent/tools.py` | 模型可以调用的三个查询工具 |
| `app/agent/prompts.py` | 系统提示词 |
| `app/agent/policies.py` | 售后政策文本 |
| `app/agent/memory.py` | 对话记录的保存与恢复 |
| `app/agent/model.py` | 连接 DeepSeek 模型 |
| `app/core/` | 配置与时钟 |
| `app/db.py` | 数据库连接与时间类型 |
| `app/demo_data.py` | 种子脚本和评测共用的演示数据生成逻辑 |
| `app/models/` | 数据表定义 |
| `app/schemas/` | 业务层返回的数据结构 |
| `app/services/` | 业务规则：订单物流查询、退货资格、工单创建 |
| `app/api/` | HTTP 请求模型、会话服务、SSE 事件和对话路由 |
| `app/main.py` | Web 应用工厂、异步 checkpointer 生命周期和错误响应 |
| `frontend/` | React 控制台、流式交互和视觉设计稿 |
| `eval/cases.json` | 40 条客服行为评测用例 |
| `eval/run_eval.py` | 并发运行评测、判定行为和生成报告 |
| `scripts/seed.py` | 重建演示数据 |
| `tests/unit/` | 业务层、Agent 和评测逻辑的单元测试 |
| `tests/api/` | 普通对话、SSE、确认恢复、用户隔离和错误处理测试 |
| `data/` | 本地数据库文件所在目录 |

## 开发计划

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | 精简环境，切换 SQLite，修复已知问题 | 已完成 |
| 1 | 最小闭环：定义 state，接入模型，跑通订单查询 | 未开始 |
| 2 | 多轮对话记忆，增加物流查询和政策问答 | 未开始 |
| 3 | 退货申请（确认后创建工单）与转人工 | 未开始 |
| 4 | 编写 40 条评测用例和评测脚本 | 已完成 |
| 5 | 对话接口、流式输出，完善文档 | 已完成 |
| 6 | React 前端、Agent 轨迹与演示交互 | 已完成 |
| 7 | 演示视频、GitHub 展示与求职包装 | 未开始 |
