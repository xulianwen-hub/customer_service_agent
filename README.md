# ShopCare Agent

面向个人作品与面试演示的电商售后客服 Agent，基于 LangGraph 构建，单机运行。

![ShopCare Agent console](docs/screenshots/console-home.png)

## 目标范围

- 订单与物流查询；
- 退货申请：收集订单、商品、数量和原因，检查资格，用户确认后创建售后工单；
- 转人工客服；
- 售后政策问答。

## 约束

- 个人作品，不以真实商业上线为目标；
- 使用本地模拟商城数据，不接入真实电商平台；
- 不执行自动退款、自动赔偿等高风险操作，有实际后果的操作必须经过确认；
- 不为展示技术引入与目标无关的组件。

## 当前状态

已完成模拟商城业务层：

- 数据模型：用户、商品、订单、订单明细、物流事件、售后工单；
- 订单与物流查询，数据按用户隔离；
- 退货资格检查；
- 防重复的售后工单创建；
- 业务层单元测试。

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

Python 3.12 或更高版本。接入模型需要能够访问 DeepSeek 接口。前端开发需要 Node.js 20 或更高版本。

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

## Web API

启动服务：

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器可以打开 `http://127.0.0.1:8000/docs` 查看接口文档。

API 通过 `X-User-Id` 请求头识别用户，不会默认使用演示用户。真实上线时应由登录鉴权中间件生成该值。

普通 JSON 对话：

```powershell
$headers = @{ "X-User-Id" = "demo-user-a" }
$body = @{ message = "我的订单到哪了？" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/chat" `
  -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
```

继续同一个会话时，把返回的 `conversation_id` 放入下一次请求。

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

之后直接打开 `http://127.0.0.1:8000`，FastAPI 会托管构建后的前端。

关键界面截图：

- [控制台首屏](docs/screenshots/console-home.png)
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
| `app/api/` | HTTP 请求模型、会话服务和 SSE 协议 |
| `app/services/` | 订单、物流、退货资格、幂等工单和转人工 |
| `app/models/` | SQLAlchemy 数据模型 |
| `app/schemas/` | 业务层返回结构 |
| `frontend/` | React、TypeScript 和 Vite 控制台 |
| `eval/` | 40 条评测用例和评测脚本 |
| `scripts/` | 命令行对话与演示数据脚本 |
| `tests/` | 业务、Agent、API、SSE 和评测测试 |
| `docs/screenshots/` | README 展示截图 |

## 开发计划

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | SQLite、模拟业务层和测试基础 | 已完成 |
| 1 | LangGraph 工具调用最小闭环 | 已完成 |
| 2 | 多轮对话记忆与售后政策问答 | 已完成 |
| 3 | 退货确认、幂等工单与转人工 | 已完成 |
| 4 | 40 条真实模型评测与故障重试 | 已完成 |
| 5 | FastAPI、SSE 与异步会话恢复 | 已完成 |
| 6 | React 控制台、工具轨迹与确认交互 | 已完成 |
| 7 | 演示视频、GitHub 展示与求职包装 | 进行中 |
