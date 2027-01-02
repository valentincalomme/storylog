"""Tutorial: a password reset, told by its logs.

Each section between ``--8<--`` markers is a step of docs/tutorial.md. In a real
project the parts live in different modules (telemetry, app code, tests); here they
share one file so the whole story runs as one test module.
"""

from __future__ import annotations

import json

import pytest
from logsetup import JsonLog, configure_from_dict

# isort: split
# --8<-- [start:imports]
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from storylog import (
    Dimension,
    Event,
    EventRegistry,
    Granularity,
    LogContext,
    basic_config,
    bind_context,
    get_logger,
)
from storylog.flows import Flow, exactly_one, init, precedence
from storylog.parse import EventParser
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:dimensions]
UserId = Annotated[str, Dimension("user_id", object_type="user", high_cardinality=True)]
ResetId = Annotated[str, Dimension("reset_id", object_type="password_reset", high_cardinality=True)]
Channel = Annotated[str, Dimension("channel", description="How the link is sent: email or sms")]
RejectReason = Annotated[str, Dimension("reject_reason", description="Why a token was refused")]
AgeMinutes = Annotated[
    int, Dimension("age_minutes", description="Minutes since the reset was requested")
]
# --8<-- [end:dimensions]


# --8<-- [start:events]
class ResetRequested(Event, name="password_reset.requested", granularity=Granularity.MILESTONE):
    """A user asked for a reset link. Milestones outline the story."""

    reset_id: ResetId
    user_id: UserId
    channel: Channel


class ResetLinkSent(Event, name="password_reset.link_sent"):
    """The link left our system. Defaults: level INFO, granularity STEP."""

    reset_id: ResetId
    channel: Channel


class ResetTokenRejected(
    Event, name="password_reset.token_rejected", granularity=Granularity.DETAIL
):
    """A wrong token was tried. Expected now and then, so INFO and a detail."""

    reset_id: ResetId
    reject_reason: RejectReason


class ResetCompleted(Event, name="password_reset.completed", granularity=Granularity.MILESTONE):
    reset_id: ResetId
    user_id: UserId


class ResetExpired(
    Event,
    name="password_reset.expired",
    level=logging.WARNING,
    granularity=Granularity.MILESTONE,
):
    """The link was used too late. Worth a look if it happens often, so WARNING."""

    reset_id: ResetId
    age_minutes: AgeMinutes


# --8<-- [end:events]


# --8<-- [start:app]
logger = get_logger(__name__)

RESET_TTL = timedelta(minutes=30)


@dataclass
class PendingReset:
    user_id: str
    token: str
    requested_at: datetime


_pending: dict[str, PendingReset] = {}


def send_link(user_id: str, token: str, *, channel: str) -> None:
    """Your email or SMS gateway."""


def request_reset(user_id: str, *, channel: str, now: datetime) -> tuple[str, str]:
    """Create a reset and send its link. Returns the reset id and the token."""
    reset_id = f"rst-{secrets.token_hex(4)}"
    token = secrets.token_urlsafe(16)
    _pending[reset_id] = PendingReset(user_id, token, now)
    logger.info(ResetRequested(reset_id=reset_id, user_id=user_id, channel=channel))
    send_link(user_id, token, channel=channel)
    logger.info(ResetLinkSent(reset_id=reset_id, channel=channel))
    return reset_id, token


def complete_reset(reset_id: str, token: str, *, now: datetime) -> bool:
    """Accept the new password if the token is right and fresh."""
    pending = _pending[reset_id]
    age = now - pending.requested_at
    if age > RESET_TTL:
        del _pending[reset_id]
        minutes = int(age.total_seconds() // 60)
        logger.warning(ResetExpired(reset_id=reset_id, age_minutes=minutes))
        return False
    if not secrets.compare_digest(token, pending.token):
        logger.info(ResetTokenRejected(reset_id=reset_id, reject_reason="mismatch"))
        return False
    del _pending[reset_id]
    logger.info(ResetCompleted(reset_id=reset_id, user_id=pending.user_id))
    return True


# --8<-- [end:app]


# --8<-- [start:first-test]
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)  # tests pass the time in


def test_a_reset_is_requested(events: CapturedEvents) -> None:
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    assert events.of(ResetRequested) == [
        ResetRequested(reset_id=reset_id, user_id="u-42", channel="email")
    ]
    assert events.names() == ["password_reset.requested", "password_reset.link_sent"]


# --8<-- [end:first-test]


# --8<-- [start:basic-config]
def start_logging() -> None:
    """Call it once, where the application starts."""
    basic_config()  # JSON lines on standard error, through both filters


# --8<-- [end:basic-config]


def test_one_call_configures_logging(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("STORYLOG_FORMAT", raising=False)
    start_logging()
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = json.loads(capsys.readouterr().err.splitlines()[0])
    assert (first["message"], first["reset_id"]) == ("password_reset.requested", reset_id)


# --8<-- [start:log-line]
def test_the_log_line(json_log: JsonLog) -> None:
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = json_log.records()[0]
    assert first["message"] == "password_reset.requested"
    assert first["level"] == "INFO"
    assert first["reset_id"] == reset_id
    assert first["user_id"] == "u-42"
    assert first["channel"] == "email"


# --8<-- [end:log-line]


# --8<-- [start:text-line]
def test_the_text_line(capsys: pytest.CaptureFixture[str]) -> None:
    basic_config(format="text")  # or STORYLOG_FORMAT=text in the environment
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = capsys.readouterr().err.splitlines()[0]
    assert first.endswith(
        f" INFO    password_reset.requested reset_id={reset_id} user_id=u-42 channel=email"
    )


# --8<-- [end:text-line]


def test_the_dict_config_variant(capsys: pytest.CaptureFixture[str]) -> None:
    configure_from_dict()
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = json.loads(capsys.readouterr().out.splitlines()[0])
    assert first["message"] == "password_reset.requested"
    assert first["reset_id"] == reset_id


# --8<-- [start:context]
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]


class RequestContext(LogContext):
    correlation_id: CorrelationId


def handle_request(correlation_id: str, endpoint: Callable[[], object]) -> object:
    """What your web framework's middleware does around every request."""
    with bind_context(RequestContext(correlation_id=correlation_id)):
        return endpoint()


# --8<-- [end:context]


# --8<-- [start:context-test]
def test_every_line_of_a_request_carries_its_id(json_log: JsonLog) -> None:
    handle_request("req-7", lambda: request_reset("u-42", channel="sms", now=NOW))

    records = json_log.records()
    assert [r["message"] for r in records] == [
        "password_reset.requested",
        "password_reset.link_sent",
    ]
    assert {r["correlation_id"] for r in records} == {"req-7"}


# --8<-- [end:context-test]


# --8<-- [start:flow]
password_reset = Flow(
    "password_reset",
    case=ResetId,
    rules=(
        init(ResetRequested),  # a reset starts with the request
        precedence(ResetLinkSent, (ResetTokenRejected, ResetCompleted)),  # no token before a link
        exactly_one(ResetCompleted, ResetExpired),  # and it ends exactly one way
    ),
)
# --8<-- [end:flow]


# --8<-- [start:journey-tests]
def test_a_wrong_token_then_the_right_one(events: CapturedEvents) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    assert not complete_reset(reset_id, "guess", now=NOW + timedelta(minutes=1))
    assert complete_reset(reset_id, token, now=NOW + timedelta(minutes=2))

    events.assert_conforms(password_reset)
    assert events.trace(password_reset, reset_id) == [
        "password_reset.requested",
        "password_reset.link_sent",
        "password_reset.token_rejected",
        "password_reset.completed",
    ]


def test_a_link_used_too_late(events: CapturedEvents) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    assert not complete_reset(reset_id, token, now=NOW + timedelta(hours=2))

    events.assert_conforms(password_reset)
    assert events.of(ResetExpired) == [ResetExpired(reset_id=reset_id, age_minutes=120)]


# --8<-- [end:journey-tests]


# --8<-- [start:registry]
registry = EventRegistry(
    [ResetRequested, ResetLinkSent, ResetTokenRejected, ResetCompleted, ResetExpired],
    contexts=[RequestContext],
    flows=[password_reset],
)
# --8<-- [end:registry]


def test_the_registry_holds_the_taxonomy() -> None:
    assert sorted(registry) == [
        "password_reset.completed",
        "password_reset.expired",
        "password_reset.link_sent",
        "password_reset.requested",
        "password_reset.token_rejected",
    ]


# --8<-- [start:read-back]
def test_reading_the_log_back(json_log: JsonLog) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    complete_reset(reset_id, token, now=NOW + timedelta(minutes=5))

    parser = EventParser(registry)
    logged = list(parser.iter_logged(json_log.lines()))

    assert [item.event for item in logged] == [
        ResetRequested(reset_id=reset_id, user_id="u-42", channel="email"),
        ResetLinkSent(reset_id=reset_id, channel="email"),
        ResetCompleted(reset_id=reset_id, user_id="u-42"),
    ]
    assert password_reset.check(logged).ok


# --8<-- [end:read-back]
