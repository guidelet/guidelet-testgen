"""FastAPI controller factories."""

from testgen.controller.http.chats import create_chat_router
from testgen.controller.http.generation import create_generation_router, format_sse_event
from testgen.controller.http.submissions import create_submission_router
from testgen.controller.http.suites import create_suite_router

__all__ = [
    "create_chat_router",
    "create_generation_router",
    "format_sse_event",
    "create_suite_router",
    "create_submission_router",
]
