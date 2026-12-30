# M9：自动化测试与 CI

## 目标

把阶段 1 到阶段 3 已经验证过的业务链路固定为可重复的自动化检查，避免后续改动重新破坏：

- 前端交互：单元与组件测试；
- 完整业务链路：真实浏览器 E2E；
- 数据库可移植性：PostgreSQL 迁移与 API 测试；
- 每次推送：后端、前端、E2E、PostgreSQL 四类检查。

## 测试分层

| 层级 | 工具 | 覆盖内容 |
|---|---|---|
| 后端单元与 API | pytest | 状态机、幂等、权限、订单、退货、通知、认证 |
| 数据库迁移 | Alembic + pytest | 空库升级和关键表结构 |
| 前端组件 | Vitest + Testing Library | 登录守卫、订单空态、通知徽标、退货表单 |
| 浏览器 E2E | Playwright | 客户退货、运营处理、用户通知和最终状态 |
| PostgreSQL | pytest + psycopg | 迁移和核心 API 在真实 PostgreSQL 上运行 |

## 前端单元和组件测试

配置位置：

- `frontend/vitest.config.ts`；
- `frontend/src/test/setup.ts`；
- `frontend/tsconfig.json` 中的 Vitest 类型。

当前 12 条测试：

- `AuthGate.test.tsx`
  - 刷新会话失败时显示登录页；
  - 演示客户登录后进入受保护内容；
  - 已有会话刷新后直接进入受保护内容；
  - 运营入口显示运营登录页。
- `CustomerNav.test.tsx`
  - 显示未读通知数量；
  - 收到通知变更事件后刷新徽标。
- `OrdersPage.test.tsx`
  - 演示模式开启时从空态载入演示订单；
  - 演示模式关闭时隐藏演示按钮；
  - 订单请求失败时显示错误并重试。
- `ReturnFormPage.test.tsx`
  - 资格通过后必须填写原因；
  - 提交前出现确认弹窗；
  - 确认后创建退货工单并跳转；
  - 网络失败重试时复用同一个幂等键；
  - 资格不通过时提交按钮禁用且不调用创建接口。
- `format.test.ts`
  - 状态中文标签；
  - 金额、时间和空值格式。

运行：

```powershell
cd frontend
npm test
```

## 浏览器 E2E

配置：

- `frontend/playwright.config.ts`；
- `frontend/e2e/return-flow.spec.ts`；
- `scripts/e2e_server.py`。

E2E 使用一套隔离环境：

- 每次启动创建临时 SQLite 数据库和 checkpoint 文件；
- 启动前执行 Alembic 迁移并写入演示种子数据；
- 不访问 DeepSeek，不依赖真实模型；
- 使用本机 Google Chrome，通过 `PLAYWRIGHT_CHANNEL` 可以切换渠道；
- 结束后删除临时数据库。

测试覆盖：

> 演示客户登录 → 查看订单 → 申请退货 → 确认提交 → 运营登录 → 认领 → 审核通过 → 登记回寄物流 → 仓库签收 → 质检通过 → 发起退款 → 等待退款完成 → 用户查看通知和退货最终状态。

运行：

```powershell
cd frontend
npm run test:e2e
```

`test:e2e` 会先构建前端，再启动测试服务并运行 Playwright。本机需要安装 Google Chrome；GitHub Actions 的 Ubuntu runner 自带 Chrome。

## PostgreSQL 测试

测试文件：

- `tests/integration/test_postgres_api.py`；
- 标记：`postgres`。

用例：

1. 清空测试数据库 schema 后执行 Alembic 升级，验证版本和关键表字段；
2. 在 PostgreSQL 上完成：
   - 客户登录；
   - 查询订单；
   - 创建退货；
   - 运营登录、认领、审核；
   - 用户查询通知。

安全约束：只有 `SHOPCARE_TEST_DATABASE_URL` 指向 PostgreSQL 且数据库名包含 `test` 时才会执行，避免误清空非测试数据库。

运行示例：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
$env:SHOPCARE_TEST_DATABASE_URL = "postgresql+psycopg://shopcare:shopcare@127.0.0.1:5432/shopcare_test"
.venv\Scripts\python.exe -m pytest tests/integration/test_postgres_api.py -m postgres
```

未设置 `SHOPCARE_TEST_DATABASE_URL` 时，这两个用例会自动跳过，不影响普通本地测试。

## CI

[.github/workflows/ci.yml](../.github/workflows/ci.yml) 现在包含五个任务：

| Job | 检查 |
|---|---|
| Backend tests and lint | 全量 pytest、ruff |
| Frontend tests and build | Vitest、TypeScript 检查、生产构建 |
| Browser E2E | 启动独立测试服务，运行 Playwright 完整流程 |
| PostgreSQL migrations and API | 启动 PostgreSQL 服务，执行迁移和 API 集成测试 |
| Container build and smoke test | 构建镜像，在 PostgreSQL 上启动容器，验证健康检查、种子登录和订单查询 |

CI 不调用真实 DeepSeek。生产部署的容器与线上配置说明见
[M10：容器化与生产部署](m10-production-deployment.md)。

## 当前边界

- 前端 E2E 目前覆盖一条主链路，没有覆盖每个异常分支；
- 浏览器 E2E 在 CI 使用系统 Chrome，缺失时 workflow 会尝试安装；
- PostgreSQL 测试是选定的集成测试，不是把全部 SQLite 测试都跑一遍；
- 本地演示默认仍使用 SQLite，PostgreSQL 测试用于验证生产数据库路径；
- 前端测试未加入覆盖率门槛。
