# M2：用户侧退货进度与确认式撤销

M2 在 M1 的状态机和审计事件之上增加用户侧完整查询与撤销路径。模型仍然只调用业务
工具，不直接读取业务表，也不直接修改状态。

> 后续 M6 增加了真实登录和刷新会话。本文件中的 `X-User-Id` 示例只适用于
> `AUTH_MODE=local` 的本地开发模式；浏览器和默认部署使用登录接口获取 Bearer 令牌。
> 详见 [M6 文档](m6-authentication.md)。

## Agent 工具

### `get_return_status`

- 工单号为空时列出当前用户的全部退货申请；
- 提供工单号时返回状态、下一步操作、回寄物流、退款结果和用户可见时间线；
- 工单归属从请求上下文注入，不接受模型提供 `user_id`；
- 状态、下一步和退款失败原因由确定性业务服务生成。

### `cancel_return_ticket`

- 仅允许撤销待审核或审核通过但尚未登记回寄物流的申请；
- 调用前还需用户明确要求撤销；
- 工具暂停并展示撤销确认卡；
- 用户确认后重新读取状态并校验；
- 撤销与用户审计事件在同一事务提交；
- 重复撤销同一工单返回已撤销结果，不重复写事件。

## 用户 API

### 查询自己的退货列表

```http
GET /api/returns
X-User-Id: demo-user-a
```

### 查询单个退货申请

```http
GET /api/returns/{ticket_no}
X-User-Id: demo-user-a
```

详情只包含适合用户查看的信息，不返回内部操作备注、事件 details 或渠道内部退款号。
查询其他用户的工单统一返回 404，不泄露工单是否存在。

## 本地验证

```powershell
.venv\Scripts\python.exe -m pytest tests\unit\test_return_queries.py
.venv\Scripts\python.exe -m pytest tests\unit\test_agent_return_status.py
.venv\Scripts\python.exe -m pytest tests\api\test_returns_api.py
```

M2 不包含人工审核、物流登记、质检和退款发起；这些写操作属于 M3 售后工作台。
