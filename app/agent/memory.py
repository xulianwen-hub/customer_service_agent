from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


@contextmanager
def open_checkpointer(path: Path) -> Iterator[SqliteSaver]:
    """Open the store that keeps the agent's conversation history.

    LangGraph saves the state after every step under the thread id of the call,
    so a later call with the same thread id continues the same conversation.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(path)) as checkpointer:
        yield checkpointer
