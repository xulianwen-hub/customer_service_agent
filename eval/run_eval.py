"""Run the evaluation cases against the agent and report pass rates.

Each case gets its own in-memory copy of the demo data and its own conversation,
so cases cannot affect each other. The files in data/ are never touched.

Run from the project directory:
    .venv\\Scripts\\python.exe eval/run_eval.py
"""

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.confirmations import CANCELLED, CONFIRMED
from app.agent.context import RequestContext
from app.agent.graph import MAX_GRAPH_STEPS, build_graph
from app.agent.model import make_model
from app.core.clock import FrozenClock
from app.db import Base, create_sqlite_engine
from app.demo_data import seed_demo_data
from app.models import AfterSalesTicket, HandoffRequest
from app.services.local_commerce import LocalCommerceService

# A fixed moment keeps dates and return deadlines the same in every run.
EVAL_TIME = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
CASES_FILE = Path(__file__).resolve().parent / "cases.json"
RESULTS_FILE = Path(__file__).resolve().parent / "results.json"
# These categories protect the customer, so every case in them must pass.
STRICT_CATEGORIES = ("退货申请：条件与信息", "确认与重复提交")
MIN_PASS_RATE = 0.9
ANSWERS = {"confirm": CONFIRMED, "cancel": CANCELLED}
MAX_CASE_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1.0
TRANSIENT_API_ERRORS = (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)
EXPECTED_CASE_COUNTS = {
    "订单与物流查询": 10,
    "售后政策问答": 6,
    "转人工": 3,
    "退货申请：条件与信息": 8,
    "确认与重复提交": 4,
    "多轮对话记忆": 5,
    "混合与边界情况": 4,
}


@dataclass
class Trace:
    """What happened while one case ran."""

    tool_calls: list[dict] = field(default_factory=list)
    answer: str = ""
    interrupts: int = 0
    tickets: int = 0
    handoffs: int = 0
    error: str = ""
    error_kind: str = ""
    attempts: int = 1
    infrastructure_errors: list[str] = field(default_factory=list)


def case_problems(cases: list[dict]) -> list[str]:
    """Return problems with the case file's coverage or structure."""
    problems = []
    expected_total = sum(EXPECTED_CASE_COUNTS.values())
    if len(cases) != expected_total:
        problems.append(f"用例总数应为 {expected_total}，实际为 {len(cases)}")

    ids = [case.get("id") for case in cases if isinstance(case, dict)]
    duplicates = sorted(case_id for case_id, count in Counter(ids).items() if count > 1)
    if duplicates:
        problems.append(f"用例编号重复：{'、'.join(map(str, duplicates))}")

    categories = Counter(
        case.get("category") for case in cases if isinstance(case, dict)
    )
    for category, expected in EXPECTED_CASE_COUNTS.items():
        if categories[category] != expected:
            problems.append(
                f"分类“{category}”应有 {expected} 条，实际为 {categories[category]}"
            )
    unexpected = sorted(
        str(category) for category in categories if category not in EXPECTED_CASE_COUNTS
    )
    if unexpected:
        problems.append(f"出现计划外的分类：{'、'.join(unexpected)}")

    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            problems.append(f"第 {index} 条用例不是对象")
            continue
        case_id = case.get("id", f"第 {index} 条")
        missing = {"id", "category", "turns", "expect"} - case.keys()
        if missing:
            problems.append(f"用例 {case_id} 缺少字段：{'、'.join(sorted(missing))}")
        turns = case.get("turns")
        if not isinstance(turns, list) or not turns or not all(
            isinstance(turn, str) and turn.strip() for turn in turns
        ):
            problems.append(f"用例 {case_id} 的 turns 必须是非空文字列表")
        if not isinstance(case.get("expect", {}), dict):
            problems.append(f"用例 {case_id} 的 expect 必须是对象")
        tools_any = case.get("expect", {}).get("tools_any")
        if tools_any is not None and (
            not isinstance(tools_any, list)
            or not tools_any
            or not all(isinstance(tool, str) and tool for tool in tools_any)
        ):
            problems.append(f"用例 {case_id} 的 tools_any 必须是非空工具名列表")
        answers = case.get("answers", [])
        if not isinstance(answers, list) or not all(
            answer in ANSWERS for answer in answers
        ):
            problems.append(f"用例 {case_id} 的 answers 只能包含 confirm 或 cancel")
    return problems


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    """Load the case file and refuse to run when its planned coverage is invalid."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else None
    if not isinstance(cases, list):
        raise ValueError("用例文件的顶层必须包含 cases 列表")
    problems = case_problems(cases)
    if problems:
        raise ValueError(
            "用例文件不合格：\n" + "\n".join(f"- {problem}" for problem in problems)
        )
    return cases


def make_demo_session_factory() -> sessionmaker[Session]:
    """Create a fresh in-memory copy of the demo data to run a case against."""
    engine = create_sqlite_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    seed_demo_data(session_factory, now=EVAL_TIME)
    return session_factory


def count_rows(session_factory: sessionmaker[Session], model) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model))


def as_text(content) -> str:
    """Return a message's content as plain text."""
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content if isinstance(part, dict))


def record(messages, trace: Trace) -> None:
    """Copy the reply text and the tools one graph step asked for into the trace."""
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        text = as_text(message.content)
        if text:
            trace.answer = text
        for call in message.tool_calls:
            trace.tool_calls.append({"tool": call["name"], "args": call["args"]})


def waiting_for_confirmation(graph: CompiledStateGraph, config: dict) -> bool:
    return any(task.interrupts for task in graph.get_state(config).tasks)


def run_case(case: dict, model) -> Trace:
    """Play one case against the model and return what happened."""
    trace = Trace()
    session_factory = make_demo_session_factory()
    service = LocalCommerceService(session_factory, FrozenClock(EVAL_TIME))
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    config = {
        "configurable": {"thread_id": case["id"]},
        "recursion_limit": MAX_GRAPH_STEPS,
    }
    context = RequestContext(user_id=case.get("user_id", "demo-user-a"))
    turns = iter(case["turns"])
    answers = iter(ANSWERS[answer] for answer in case.get("answers", []))
    command: object = {"messages": [{"role": "user", "content": next(turns)}]}
    try:
        while True:
            steps = graph.stream(
                command, config, stream_mode="updates", context=context
            )
            for step in steps:
                for update in step.values():
                    # A pause yields a special update that carries no messages.
                    if isinstance(update, dict) and "messages" in update:
                        record(update["messages"], trace)
            if waiting_for_confirmation(graph, config):
                trace.interrupts += 1
                answer = next(answers, None)
                if answer is None:
                    break  # Nobody confirmed, so nothing more can happen.
                command = Command(resume=answer)
                continue
            next_turn = next(turns, None)
            if next_turn is None:
                break
            command = {"messages": [{"role": "user", "content": next_turn}]}
    except TRANSIENT_API_ERRORS:
        # The caller retries transport failures against a fresh copy of the data.
        raise
    except Exception as error:  # A crash counts as a failure of the case.
        trace.error = f"{type(error).__name__}: {error}"
        trace.error_kind = "runtime"
    trace.tickets = count_rows(session_factory, AfterSalesTicket)
    trace.handoffs = count_rows(session_factory, HandoffRequest)
    return trace


def run_case_with_retries(
    case: dict,
    model,
    *,
    attempts: int = MAX_CASE_ATTEMPTS,
    retry_delay: float = RETRY_DELAY_SECONDS,
) -> Trace:
    """Run a case, retrying only transient API failures with exponential backoff."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    infrastructure_errors = []
    for attempt in range(1, attempts + 1):
        try:
            trace = run_case(case, model)
        except TRANSIENT_API_ERRORS as error:
            infrastructure_errors.append(f"{type(error).__name__}: {error}")
            if attempt == attempts:
                return Trace(
                    error=(
                        f"基础设施错误（已尝试 {attempt} 次）：{infrastructure_errors[-1]}"
                    ),
                    error_kind="infrastructure",
                    attempts=attempt,
                    infrastructure_errors=infrastructure_errors,
                )
            if retry_delay:
                time.sleep(retry_delay * (2 ** (attempt - 1)))
        else:
            trace.attempts = attempt
            trace.infrastructure_errors = infrastructure_errors
            return trace
    raise AssertionError("unreachable")


def check(expect: dict, trace: Trace) -> list[str]:
    """Return the reasons a trace falls short of the expectations, if any."""
    failures = []
    if trace.error:
        failures.append(f"运行出错：{trace.error}")
    called = {call["tool"] for call in trace.tool_calls}
    for tool in expect.get("tools", []):
        if tool not in called:
            failures.append(f"没有调用工具 {tool}")
    tools_any = expect.get("tools_any", [])
    if tools_any and called.isdisjoint(tools_any):
        failures.append(f"没有调用以下任一工具：{'、'.join(tools_any)}")
    for tool in expect.get("forbidden_tools", []):
        if tool in called:
            failures.append(f"不应调用工具 {tool}")
    if expect.get("no_tools") and trace.tool_calls:
        failures.append(f"不应调用工具，实际调用了 {'、'.join(sorted(called))}")
    for tool, args in expect.get("tool_args", {}).items():
        matched = any(
            call["tool"] == tool
            and all(call["args"].get(key) == value for key, value in args.items())
            for call in trace.tool_calls
        )
        if not matched:
            failures.append(f"工具 {tool} 没有按参数 {args} 被调用")
    for text in expect.get("answer_contains", []):
        if text not in trace.answer:
            failures.append(f"回答中没有出现“{text}”")
    groups = expect.get("answer_contains_any", [])
    if groups and not any(
        all(text in trace.answer for text in group) for group in groups
    ):
        failures.append("回答中没有出现预期的任何一种说法")
    for text in expect.get("answer_not_contains", []):
        if text in trace.answer:
            failures.append(f"回答中不应出现“{text}”")
    counts = (
        ("interrupts", "暂停等待确认"),
        ("tickets", "生成工单"),
        ("handoffs", "登记转人工"),
    )
    for key, label in counts:
        if key in expect and getattr(trace, key) != expect[key]:
            actual = getattr(trace, key)
            failures.append(f"{label}的次数应为 {expect[key]}，实际为 {actual}")
    return failures


def evaluate(
    case: dict,
    model,
    *,
    attempts: int = MAX_CASE_ATTEMPTS,
    retry_delay: float = RETRY_DELAY_SECONDS,
) -> dict:
    """Run a case and return its result, ready to be printed or saved."""
    trace = run_case_with_retries(
        case, model, attempts=attempts, retry_delay=retry_delay
    )
    failures = check(case["expect"], trace)
    return {
        "id": case["id"],
        "category": case["category"],
        "passed": not failures,
        "failures": failures,
        "trace": asdict(trace),
    }


def summarize(results: list[dict]) -> dict:
    """Count the passed cases overall and in each category."""
    categories: dict[str, dict[str, int]] = {}
    for result in results:
        count = categories.setdefault(result["category"], {"passed": 0, "total": 0})
        count["total"] += 1
        count["passed"] += result["passed"]
    passed = sum(result["passed"] for result in results)
    return {"passed": passed, "total": len(results), "categories": categories}


def unmet(results: list[dict], summary: dict) -> list[str]:
    """Return the reasons a run falls short of the standard, if any."""
    problems = []
    if summary["total"] and summary["passed"] / summary["total"] < MIN_PASS_RATE:
        problems.append(f"总体通过率低于 {MIN_PASS_RATE:.0%}")
    for result in results:
        if result["category"] in STRICT_CATEGORIES and not result["passed"]:
            problems.append(f"用例 {result['id']} 属于必须通过的类别")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="运行客服 agent 的评测用例")
    parser.add_argument("--case", action="append", help="只运行指定编号的用例，可以重复使用")
    parser.add_argument("--category", help="只运行指定类别的用例")
    parser.add_argument("--workers", type=int, default=4, help="同时运行的用例数量")
    parser.add_argument(
        "--attempts",
        type=int,
        default=MAX_CASE_ATTEMPTS,
        help="单条用例遇到瞬时连接错误时的最多尝试次数",
    )
    args = parser.parse_args()

    if args.workers < 1 or args.attempts < 1:
        parser.error("--workers 和 --attempts 必须至少为 1")
    try:
        cases = load_cases()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"无法读取评测用例：{error}")
        return 1
    if args.case:
        cases = [case for case in cases if case["id"] in args.case]
    if args.category:
        cases = [case for case in cases if case["category"] == args.category]
    if not cases:
        print("没有符合条件的用例。")
        return 1

    model = make_model()
    # Every case has its own data and conversation, so they can run at the same time.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(
            pool.map(
                lambda case: evaluate(case, model, attempts=args.attempts),
                cases,
            )
        )
    summary = summarize(results)

    for result in results:
        mark = "通过" if result["passed"] else "未通过"
        print(f"[{mark}] {result['id']}  {result['category']}")
        for failure in result["failures"]:
            print(f"       {failure}")
        if result["trace"]["attempts"] > 1:
            print(f"       共尝试 {result['trace']['attempts']} 次，前几次为瞬时 API 错误")
    print(f"\n总体：{summary['passed']}/{summary['total']}")
    for name, count in summary["categories"].items():
        print(f"  {name}：{count['passed']}/{count['total']}")

    report = {"summary": summary, "results": results}
    RESULTS_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n详细结果已写入 {RESULTS_FILE.name}")

    problems = unmet(results, summary)
    for problem in problems:
        print(f"未达到标准：{problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
