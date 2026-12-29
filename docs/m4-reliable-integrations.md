# M4：可靠的支付外部调用

M4 把 M3 的同步退款调用改成事务 Outbox、后台 Worker、签名回调和死信恢复。当前支付
适配器是可配置的沙箱，不会移动真实资金。

## 数据模型

迁移 `0004_reliable_integrations` 增加：

- `outbox_events`：待投递的持久化外部动作；
- `provider_callback_events`：外部回调收件箱；
- `RefundAttempt.command_id`：渠道尝试与原始运营命令的关联。

Outbox 字段包含可用时间、最大尝试次数、租约、最后错误、版本号和人工重投记录。

## 退款主流程

1. 运营命令在一个事务内创建退款、渠道尝试、`STARTED` 命令和 `REFUND_REQUESTED`
   Outbox。
2. Worker 通过版本条件认领 Outbox，并写入租约到期时间。
3. Worker 在数据库事务外调用支付适配器，始终复用渠道幂等键。
4. 明确成功或失败：在一个事务内更新渠道尝试、逻辑退款、工单、命令和 Outbox。
5. 渠道返回 `PROCESSING`：Outbox 视为已投递，等待后续签名回调完成。
6. 瞬时异常：同一 Outbox 指数退避重试。
7. 达到最大次数：进入 `DEAD_LETTER`，工单保持退款中，不把“结果未知”误判为失败。

主管可以在 `/api/ops/reliability/outbox` 查看并重新投递死信。重投复用原渠道幂等键。

## 回调安全与幂等

支付回调接口：

```http
POST /api/integrations/payments/callback
X-Payment-Signature: sha256=<HMAC>
```

处理规则：

- 对原始请求字节计算 HMAC-SHA256，使用常量时间比较；
- 未设置 `PAYMENT_CALLBACK_SECRET` 时接口返回 `503`；
- `provider + external_event_id` 唯一，重复回调直接返回已接受结果；
- 回调只能更新已经存在的渠道尝试；
- 迟到或乱序的 `PROCESSING` 不能把已经成功的退款降级；
- 回调处理与业务状态、回调收件箱在同一个事务内提交。

本地开发需在 `.env` 设置：

```dotenv
PAYMENT_CALLBACK_SECRET=replace-with-a-long-random-secret
```

## Worker 与租约

FastAPI 生命周期内运行后台 Worker，默认每 0.5 秒扫描一次。Worker 通过版本条件更新
认领任务，因此多个进程不会同时持有同一个有效租约。

进程在调用渠道期间崩溃时，租约到期后其他 Worker 可以接手。外部支付调用通过稳定的
渠道幂等键重放，因此接手不会产生第二次真实退款。

业务数据库引擎已按 URL 选择 SQLite 或 PostgreSQL；PostgreSQL 驱动放在可选 extra：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[postgres]"
```

Outbox 认领使用带版本条件的更新，不依赖 SQLite 特性。当前自动测试仍以 SQLite 执行，
真实 PostgreSQL 应在部署环境中单独跑迁移和集成测试。

## 本地验证

```powershell
.venv\Scripts\python.exe -m pytest tests\unit\test_outbox_and_callbacks.py
.venv\Scripts\python.exe -m pytest tests\api\test_payment_callbacks.py
.venv\Scripts\python.exe -m pytest tests\api\test_reliability_api.py
```

M4 仍然只提供支付和物流沙箱。接入真实供应商时，应实现 `PaymentPort`，并补充供应商
SDK 的错误分类、查询接口和回调验签细节。
