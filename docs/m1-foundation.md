# M1：可审计的退货业务基础

M1 不改变用户对话流程，先建立工作台和外部集成都依赖的业务底座。

## 已建立的能力

- Alembic 版本化迁移与空库升级/降级测试；
- 普通退货状态机，拒绝跳过审核、签收或质检状态；
- 工单乐观锁，阻止两个过期读取同时应用同一条业务动作；
- 初始提交和每次状态变化对应的只追加售后事件；
- 回寄物流、质检与退款数据模型；
- OMS、回寄物流和支付适配器契约，以及本地幂等适配器；
- 新工单创建与初始审计事件在同一数据库事务提交。

## 本地命令

从项目目录运行：

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
```

若数据库是早期由 `create_all` 创建、没有 Alembic 版本号的本地库，使用兼容升级器：

```powershell
.venv\Scripts\python.exe scripts\migrate.py
```

该命令会校验旧表结构，标记正确基线后再升级，不会删除业务数据。结构不完整或无法识别时
会拒绝猜测。

查看当前版本：

```powershell
.venv\Scripts\python.exe -m alembic current
```

检查模型与迁移是否一致：

```powershell
.venv\Scripts\python.exe -m alembic check
```

本地演示数据重置仍会明确清空演示数据库和 checkpoint，但重建后会使用迁移链路，
因此数据库会记录到当前迁移版本。

## 代码位置

| 路径 | 职责 |
|---|---|
| `app/domain/after_sales.py` | 状态、动作、状态转换表和终态定义 |
| `app/services/after_sales_workflow.py` | 在事务中应用状态转换并写审计事件 |
| `app/models/after_sales.py` | 事件、回寄物流、质检和退款持久化模型 |
| `app/integrations/contracts.py` | OMS、回寄物流、支付的外部系统契约 |
| `app/integrations/local_adapters.py` | 不可移动真实资金和物流的本地幂等适配器 |
| `migrations/` | 版本化数据库迁移 |

状态机本身不依赖 FastAPI、LangGraph 或供应商 SDK。M2 的 Agent 查询/撤销工具和
M3 的售后工作台都必须调用业务服务，不应直接修改工单字符串状态。
