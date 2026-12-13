import httpx
from langchain_core.messages import AIMessage
from openai import APIConnectionError
from sqlalchemy import select

from app.demo_data import make_order
from app.models import Order
from eval import run_eval
from eval.run_eval import (
    EVAL_TIME,
    EXPECTED_CASE_COUNTS,
    Trace,
    check,
    load_cases,
    make_demo_session_factory,
    run_case,
    run_case_with_retries,
    summarize,
    unmet,
)
from tests.unit.test_agent_graph import ScriptedModel, tool_call


def case(**expect) -> dict:
    """Build a one-turn evaluation case with the given expectations."""
    return {"id": "t-1", "category": "测试", "turns": ["你好"], "expect": expect}


def test_each_run_gets_its_own_copy_of_the_demo_data() -> None:
    first = make_demo_session_factory()
    second = make_demo_session_factory()
    with first() as session:
        session.add(make_order("extra-order", "demo-user-a", "PAID", EVAL_TIME))
        session.commit()
    with second() as session:
        orders = list(session.scalars(select(Order)))
    assert [order.order_id for order in orders] == [
        "demo-order-return",
        "demo-order-shipping",
        "demo-order-other",
    ]


def test_bundled_cases_have_the_planned_coverage() -> None:
    cases = load_cases()
    counts = {}
    for case in cases:
        counts[case["category"]] = counts.get(case["category"], 0) + 1
    assert len(cases) == sum(EXPECTED_CASE_COUNTS.values())
    assert counts == EXPECTED_CASE_COUNTS


def test_check_passes_a_trace_that_meets_the_expectations() -> None:
    trace = Trace(
        tool_calls=[{"tool": "get_order", "args": {"order_id": "order-1"}}],
        answer="没有查到该订单",
        tickets=1,
    )
    expect = {
        "tools": ["get_order"],
        "forbidden_tools": ["transfer_to_human"],
        "tool_args": {"get_order": {"order_id": "order-1"}},
        "answer_contains": ["没有查到"],
        "answer_contains_any": [["没有查到"], ["未找到"]],
        "answer_not_contains": ["已签收"],
        "tickets": 1,
    }
    assert check(expect, trace) == []


def test_check_accepts_any_one_of_the_allowed_tools() -> None:
    trace = Trace(tool_calls=[{"tool": "list_orders", "args": {}}])
    assert check({"tools_any": ["get_order", "list_orders"]}, trace) == []
    assert check({"tools_any": ["get_order"]}, trace) == [
        "没有调用以下任一工具：get_order"
    ]


def test_check_lists_every_expectation_that_is_not_met() -> None:
    trace = Trace(tool_calls=[{"tool": "list_orders", "args": {}}], answer="订单已签收")
    expect = {
        "tools": ["get_order"],
        "forbidden_tools": ["list_orders"],
        "no_tools": True,
        "tool_args": {"get_order": {"order_id": "order-1"}},
        "answer_contains": ["未找到"],
        "answer_contains_any": [["没有查到"], ["未找到"]],
        "answer_not_contains": ["已签收"],
        "interrupts": 1,
        "tickets": 1,
    }
    failures = check(expect, trace)
    assert len(failures) == 9
    assert "没有调用工具 get_order" in failures
    assert "不应调用工具 list_orders" in failures
    assert any("暂停等待确认" in failure for failure in failures)


RETURN_ARGS = {
    "order_id": "demo-order-return",
    "order_item_id": "demo-order-return-item-1",
    "quantity": 1,
    "reason": "音质不符合预期",
}


def test_run_case_records_the_tools_and_the_reply() -> None:
    call = tool_call("get_order", {"order_id": "demo-order-return"})
    model = ScriptedModel(call, AIMessage(content="您的订单已签收"))
    expect = {
        "tool_args": {"get_order": {"order_id": "demo-order-return"}},
        "answer_contains": ["已签收"],
        "tickets": 0,
    }
    assert check(expect, run_case(case(**expect), model)) == []


def test_run_case_stops_when_nobody_confirms() -> None:
    model = ScriptedModel(tool_call("create_return_ticket", RETURN_ARGS))
    trace = run_case(case(interrupts=1, tickets=0), model)
    assert (trace.interrupts, trace.tickets) == (1, 0)


def test_run_case_gives_the_answers_written_in_the_case() -> None:
    call = tool_call("create_return_ticket", RETURN_ARGS)
    model = ScriptedModel(call, AIMessage(content="已提交"), call, AIMessage(content="已提交"))
    scenario = {
        "id": "t-2",
        "category": "测试",
        "turns": ["我要退货", "再提交一次"],
        "answers": ["confirm", "confirm"],
        "expect": {"tickets": 1},
    }
    assert run_case(scenario, model).tickets == 1


def test_run_case_reports_a_crash_as_a_failure() -> None:
    trace = run_case(case(), ScriptedModel())
    assert trace.error.startswith("IndexError")
    assert trace.error_kind == "runtime"
    assert check({}, trace) == [f"运行出错：{trace.error}"]


def test_case_retries_transient_connection_errors(monkeypatch) -> None:
    calls = []

    def flaky_run(case_data, model):
        calls.append(case_data["id"])
        if len(calls) < 3:
            raise APIConnectionError(
                request=httpx.Request("POST", "https://example.com/chat")
            )
        return Trace(answer="恢复了")

    monkeypatch.setattr(run_eval, "run_case", flaky_run)
    trace = run_case_with_retries(case(), ScriptedModel(), retry_delay=0)
    assert trace.answer == "恢复了"
    assert trace.attempts == 3
    assert len(trace.infrastructure_errors) == 2
    assert calls == ["t-1", "t-1", "t-1"]


def test_case_reports_an_infrastructure_failure_after_the_last_attempt(
    monkeypatch,
) -> None:
    def unavailable(case_data, model):
        raise APIConnectionError(
            request=httpx.Request("POST", "https://example.com/chat")
        )

    monkeypatch.setattr(run_eval, "run_case", unavailable)
    trace = run_case_with_retries(case(), ScriptedModel(), attempts=2, retry_delay=0)
    assert trace.error_kind == "infrastructure"
    assert trace.attempts == 2
    assert len(trace.infrastructure_errors) == 2
    assert "已尝试 2 次" in trace.error


def test_unmet_requires_the_standard_and_the_strict_categories() -> None:
    results = [
        {"id": "a", "category": "确认与重复提交", "passed": True},
        {"id": "b", "category": "确认与重复提交", "passed": False},
        {"id": "c", "category": "其他", "passed": False},
    ]
    summary = summarize(results)
    assert (summary["passed"], summary["total"]) == (1, 3)
    assert unmet(results, summary) == [
        "总体通过率低于 90%",
        "用例 b 属于必须通过的类别",
    ]
