"""After-sales policies that the agent explains to customers.

Keep these statements consistent with the rules in `app/services/returns.py` and
with the demo data in `app/demo_data.py`. When a rule changes there, update it here.
"""

RETURN_WINDOW_DAYS = 7
REFUND_WORKDAYS = "1 到 3 个工作日"
POLICY_VERSION = "returns-2026.1"

POLICIES = f"""\
1. 退货期限：订单签收后 {RETURN_WINDOW_DAYS} 天内可以申请退货，超过期限后无法申请。
2. 可申请退货的订单：只有已签收或已完成的订单可以申请退货，尚未发货的订单不能申请。
3. 退货数量：申请退货的数量不能超过该商品剩余未退货的数量。
4. 定制商品：定制类商品不支持七天无理由退货。定制商品出现质量问题时，请联系人工客服处理。
5. 重复申请：同一商品还有未处理完的退货申请时，只能就剩余未申请的数量再次申请。
6. 退款时间：退货申请审核通过后，退款将在 {REFUND_WORKDAYS} 内原路退回。
7. 物流异常：包裹超过 48 小时没有物流更新时，可以联系人工客服查询。"""
