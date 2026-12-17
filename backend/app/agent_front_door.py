"""Agent front door for the API host: /robots.txt and /llms.txt.

Plain text published so that crawlers and AI agents that reach the API
host directly get Twistor's rules before they do anything else. Both
files are advisory: honest agents follow them, and the real protections
stay where they are (auth, per-route rate limits, the agent permission
ledger, and owner approval in the tool gateway).

The text lives in agent_front_door_text so it can be tested without
FastAPI installed.
"""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from .agent_front_door_text import LLMS_TXT, ROBOTS_TXT

router = APIRouter(include_in_schema=False)


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt() -> str:
    return ROBOTS_TXT


@router.get("/llms.txt", response_class=PlainTextResponse)
def llms_txt() -> str:
    return LLMS_TXT
