"""AI Coach: grounded context, OpenRouter failure handling, persistence, isolation, limits."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import chess
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.rate_limit import COACH_BURST_PER_USER, InMemoryRateLimiter
from app.main import app
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.analysis.service import AnalysisManager
from app.modules.chesscom.service import ImportManager
from app.modules.coach.context import build_position_context
from app.modules.coach.models import CoachMessage, CoachSession
from app.modules.coach.openrouter import ChatMessage, Completion, OpenRouterClient, get_coach_model
from app.modules.coach.prompts import SYSTEM_PROMPT
from app.modules.coach.service import CoachGuard, get_coach_guard
from app.modules.games.models import GameOutcome, GameSource, ImportedGame, PlayerColor
from tests.conftest import FakeGoogle, csrf_headers, make_settings, sign_in
from tests.fakes.chesscom import SCHOLARS_MATE, FakeChessCom, make_game
from tests.fakes.engine import FakeEngine
from tests.test_chesscom_import import connect, signed_in

pytestmark = pytest.mark.anyio

API_KEY = "sk-or-test-SECRET-key-123"
CONTEXT_MARK = "VERIFIED CONTEXT (JSON)\n"


# --- Test double for the model (OpenRouter itself is covered through MockTransport) ------
class RecordingModel:
    """Records what it is asked and answers with a canned text (tests only)."""

    def __init__(self) -> None:
        self.configured = True
        self.calls: list[list[ChatMessage]] = []
        self.reply = (
            "Black's 3...Nf6?? allows 4.Qxf7#.\n\n```variation\nStockfish line: 4.Qxf7#\n```"
        )
        self.fail: ApiError | None = None
        self.gate: asyncio.Event | None = None
        self.before_return: Any = None

    async def complete(self, messages: list[ChatMessage]) -> Completion:
        self.calls.append(messages)
        if self.gate is not None:
            await self.gate.wait()
        if self.fail is not None:
            raise self.fail
        if self.before_return is not None:
            await self.before_return()
        return Completion(self.reply, "test/model-1")

    def context(self, call: int = -1) -> dict[str, Any]:
        system = self.calls[call][0]["content"]
        return json.loads(system.split(CONTEXT_MARK, 1)[1])  # type: ignore[no-any-return]


@pytest.fixture
def model(api: httpx.AsyncClient) -> RecordingModel:
    fake = RecordingModel()
    app.dependency_overrides[get_coach_model] = lambda: fake
    return fake


@pytest.fixture
def guard(api: httpx.AsyncClient) -> CoachGuard:
    fresh = CoachGuard(2)
    app.dependency_overrides[get_coach_guard] = lambda: fresh
    return fresh


@pytest.fixture
async def game(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> tuple[str, dict[str, str]]:
    """A Scholar's-mate win by Ada (white); returns (game id, CSRF headers)."""
    fake_chesscom.add_player("ada")
    fake_chesscom.add_games(
        "ada", 2024, 1, make_game(1, moves=SCHOLARS_MATE, black_result="checkmated")
    )
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    game_id = (await api.get("/api/v1/games")).json()["items"][0]["id"]
    return game_id, headers


@pytest.fixture
async def other_user(
    api: httpx.AsyncClient, fake_google: FakeGoogle, game: tuple[str, dict[str, str]]
) -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, str]]]:
    """A second signed-in user (separate cookie jar)."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as second:
        await sign_in(second, fake_google, sub="google-sub-2", email="eve@example.com")
        yield second, await csrf_headers(second)


async def new_session(
    api: httpx.AsyncClient, game_id: str, headers: dict[str, str], title: str | None = None
) -> str:
    response = await api.post(
        f"/api/v1/coach/games/{game_id}/sessions", json={"title": title}, headers=headers
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def ask(
    api: httpx.AsyncClient,
    session_id: str,
    headers: dict[str, str],
    content: str = "Why was 3...Nf6 bad?",
    ply: int = 6,
    **extra: Any,
) -> httpx.Response:
    return await api.post(
        f"/api/v1/coach/sessions/{session_id}/messages",
        json={"content": content, "ply": ply, **extra},
        headers=headers,
    )


async def analyse(
    api: httpx.AsyncClient,
    game_id: str,
    headers: dict[str, str],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    # The material-counting fake engine: tell it 3...Nf6 allows a winning attack.
    board = chess.Board()
    for san in ("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"):
        board.push_san(san)
    fake_engine.scores[board.fen()] = 1500
    await api.post(f"/api/v1/games/{game_id}/analysis", json={"depth": 12}, headers=headers)
    await analysis_manager.jobs.wait_all()


# --- Conversations: create, continue, load --------------------------------------------
async def test_create_ask_and_reload_a_conversation(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    assert (await api.get(f"/api/v1/coach/games/{game_id}/sessions")).json()[0]["id"] == session_id

    response = await ask(api, session_id, headers, intent="why_bad")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["grounded"] == "none"  # no Stockfish analysis yet
    assert body["user_message"]["role"] == "user"
    assert body["assistant_message"]["content"] == model.reply
    assert body["session"]["title"] == "Why was 3...Nf6 bad?"
    assert body["session"]["message_count"] == 2

    detail = (await api.get(f"/api/v1/coach/sessions/{session_id}")).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["ply"] == 6
    sessions = (await api.get(f"/api/v1/coach/games/{game_id}/sessions")).json()
    assert sessions[0]["message_count"] == 2


async def test_continuing_a_session_sends_the_earlier_turns(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    await ask(api, session_id, headers, "First question?")
    model.reply = "Second answer."
    await ask(api, session_id, headers, "Second question?", ply=7)
    roles = [(m["role"], m["content"][:30]) for m in model.calls[1][1:]]
    assert roles[0] == ("user", "First question?")
    assert roles[1][0] == "assistant"
    assert roles[2] == ("user", "Second question?")
    detail = (await api.get(f"/api/v1/coach/sessions/{session_id}")).json()
    assert [m["content"] for m in detail["messages"]][-2:] == ["Second question?", "Second answer."]


async def test_history_sent_to_the_model_is_capped(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    app.dependency_overrides[get_settings] = lambda: make_settings(coach_history_messages=2)
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    for index in range(3):
        assert (await ask(api, session_id, headers, f"Question {index}")).status_code == 200
    # system + the 2 most recent stored messages + the new question
    sent = model.calls[-1]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "Question 1"


async def test_deleting_a_session_removes_its_messages(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    db: AsyncSession,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    await ask(api, session_id, headers)
    assert (
        await api.delete(f"/api/v1/coach/sessions/{session_id}", headers=headers)
    ).status_code == 204
    assert (await api.get(f"/api/v1/coach/sessions/{session_id}")).status_code == 404
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 0


# --- Grounding ------------------------------------------------------------------------
async def test_unanalysed_game_context_says_so_and_invents_nothing(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    await ask(api, await new_session(api, game_id, headers), headers)
    context = model.context()
    assert context["engine"] is None
    assert any("no completed Stockfish analysis" in text for text in context["limitations"])
    assert context["position"]["fen"].startswith("r1bqkb1r/pppp1ppp/2n2n2/")
    assert context["game"]["player_color"] == "white"


async def test_analysed_game_context_carries_verified_engine_facts(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    game_id, headers = game
    await analyse(api, game_id, headers, analysis_manager, fake_engine)
    body = (await ask(api, await new_session(api, game_id, headers), headers, ply=6)).json()
    assert body["grounded"] == "engine"
    assert body["assistant_message"]["engine_depth"] == 12
    engine = model.context()["engine"]
    assert engine["name"] == "FakeFish 1"
    assert engine["scores_from"] == "white"
    played = engine["played_move"]
    assert played["label"] == "3...Nf6"
    assert played["played_by"] == "opponent"
    assert played["annotation"] == "blunder"
    assert played["symbol"] == "??"
    assert played["eval_after"] == "+15.00"
    assert engine["next_move"]["san"] == "Qxf7#"
    assert engine["position_eval"] == "+15.00"
    assert any(a["label"] == "3...Nf6" for a in engine["relevant_annotations"])
    assert model.context()["position"]["following_moves"][0]["label"] == "4.Qxf7#"


async def test_context_for_every_position_and_out_of_range_plies(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    assert (await ask(api, session_id, headers, ply=0)).status_code == 200
    assert model.context()["position"]["last_move"] is None
    assert (await ask(api, session_id, headers, ply=7)).status_code == 200
    bad = await ask(api, session_id, headers, ply=8)
    assert bad.status_code == 422
    assert bad.json()["code"] == "invalid_position"


def _game(pgn: str) -> ImportedGame:
    return ImportedGame(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        source=GameSource.CHESSCOM,
        external_id="live/1",
        game_url="https://www.chess.com/game/live/1",
        archive_year=2024,
        archive_month=1,
        white_username="ada",
        black_username="opp",
        white_rating=1500,
        black_rating=1480,
        white_result="win",
        black_result="checkmated",
        user_color=PlayerColor.WHITE,
        opponent_username="opp",
        result=GameOutcome.WIN,
        time_control="180+2",
        time_class="blitz",
        rules="chess",
        rated=True,
        ended_at=datetime(2024, 1, 15, tzinfo=UTC),
        ply_count=7,
        pgn=pgn,
    )


def _analysis(positions: list[dict[str, Any]] | None, depth: int = 16) -> GameAnalysis:
    return GameAnalysis(
        game_id=uuid.uuid4(),
        depth=depth,
        status=AnalysisStatus.COMPLETED,
        engine="Stockfish 17.1",
        positions=positions,
    )


def _stored_positions(*, multipv: bool = True) -> list[dict[str, Any]]:
    from app.modules.analysis.engine import game_boards, terminal_evaluation

    positions = []
    for ply, (board, move, san) in enumerate(game_boards(f"{SCHOLARS_MATE} 1-0")):
        terminal = terminal_evaluation(board)
        legal = sorted(board.legal_moves, key=lambda m: m.uci())
        position: dict[str, Any] = {
            "ply": ply,
            "fen": board.fen(),
            "turn": "white" if board.turn else "black",
            "move_uci": move.uci() if move else None,
            "move_san": san,
            "cp": 20,
            "mate": None,
            "terminal": None,
            "best_move_uci": legal[0].uci() if legal else None,
            "best_move_san": board.san(legal[0]) if legal else None,
            "pv": [board.san(legal[0])] if legal else [],
            "depth": 16,
        }
        if terminal:
            position.update(terminal)
        if multipv and legal:
            position.update(multipv=2, alt_move_uci=None, alt_move_san=None, alt_cp=None)
        positions.append(position)
    return positions


def test_position_context_without_analysis_has_limitations_not_guesses() -> None:
    context = build_position_context(_game(f"{SCHOLARS_MATE} 1-0"), None, 3)
    assert context["engine"] is None
    assert context["position"]["last_move"] == "2.Bc4"
    assert context["position"]["previous_moves"][-1]["label"] == "2.Bc4"
    assert context["position"]["following_moves"][0]["label"] == "2...Nc6"
    assert context["limitations"]


def test_position_context_flags_a_misaligned_analysis() -> None:
    positions = _stored_positions()[:-2]
    context = build_position_context(_game(f"{SCHOLARS_MATE} 1-0"), _analysis(positions), 2)
    assert context["engine"] is None
    assert any("does not line up" in text for text in context["limitations"])


def test_position_context_flags_missing_runner_up_and_shallow_depth() -> None:
    context = build_position_context(
        _game(f"{SCHOLARS_MATE} 1-0"), _analysis(_stored_positions(multipv=False), depth=8), 2
    )
    assert context["engine"] is not None
    joined = " ".join(context["limitations"])
    assert "runner-up" in joined and "shallow" in joined


def test_position_context_rejects_positions_outside_the_game() -> None:
    with pytest.raises(ValueError):
        build_position_context(_game(f"{SCHOLARS_MATE} 1-0"), None, 99)


def test_position_context_uses_the_players_view_for_move_ownership() -> None:
    context = build_position_context(
        _game(f"{SCHOLARS_MATE} 1-0"), _analysis(_stored_positions()), 3
    )
    mine = context["position"]["previous_moves"]
    assert [m["played_by"] for m in mine] == ["player", "opponent", "player"]


# --- Secrecy ---------------------------------------------------------------------------
async def test_private_prompt_and_key_never_reach_the_browser(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    responses = [
        await ask(api, session_id, headers),
        await api.get("/api/v1/coach/status"),
        await api.get(f"/api/v1/coach/games/{game_id}/context"),
        await api.get(f"/api/v1/coach/sessions/{session_id}"),
        await api.get(f"/api/v1/coach/games/{game_id}/sessions"),
    ]
    for response in responses:
        assert SYSTEM_PROMPT[:60] not in response.text
        assert "VERIFIED CONTEXT" not in response.text
        assert "api_key" not in response.text.lower()
    assert model.calls[0][0]["content"].startswith(SYSTEM_PROMPT)


# --- OpenRouter: HTTP behaviour and failures ---------------------------------------------
def _client(handler: Any) -> OpenRouterClient:
    settings = make_settings(openrouter_api_key=SecretStr(API_KEY), openrouter_model="m/test")
    return OpenRouterClient(settings, transport=httpx.MockTransport(handler))


def _ok(text: str = "Hello") -> dict[str, Any]:
    return {"model": "m/test-1", "choices": [{"message": {"role": "assistant", "content": text}}]}


async def test_openrouter_request_shape_and_success() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_ok("  A fine move.  "))

    result = await _client(handler).complete([{"role": "user", "content": "hi"}])
    assert result == Completion("A fine move.", "m/test-1")
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["auth"] == f"Bearer {API_KEY}"
    assert seen["body"]["model"] == "m/test"
    assert seen["body"]["messages"] == [{"role": "user", "content": "hi"}]


@pytest.mark.parametrize(
    ("response", "status", "code"),
    [
        (httpx.Response(500, text="upstream exploded"), 502, "coach_upstream_error"),
        (
            httpx.Response(400, json={"error": {"message": "bad model"}}),
            502,
            "coach_upstream_error",
        ),
        (httpx.Response(429, text="slow down"), 429, "coach_rate_limited"),
        (httpx.Response(401, json={"error": f"bad key {API_KEY}"}), 503, "coach_unavailable"),
        (httpx.Response(402, text="no credits"), 503, "coach_unavailable"),
        (httpx.Response(200, text="<html>not json</html>"), 502, "coach_upstream_error"),
        (
            httpx.Response(200, json={"error": {"message": "provider down"}}),
            502,
            "coach_upstream_error",
        ),
        (httpx.Response(200, json={"choices": []}), 502, "coach_empty_response"),
        (httpx.Response(200, json=_ok("   ")), 502, "coach_empty_response"),
    ],
)
async def test_openrouter_failures_become_clean_api_errors(
    response: httpx.Response, status: int, code: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ApiError) as caught:
        await _client(lambda _: response).complete([{"role": "user", "content": "hi"}])
    assert (caught.value.status_code, caught.value.code) == (status, code)
    # Neither the upstream body nor the key leaks into the message or the logs.
    assert API_KEY not in caught.value.message + caplog.text
    assert "exploded" not in caught.value.message and "bad model" not in caught.value.message


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (httpx.ReadTimeout("slow"), 504, "coach_timeout"),
        (httpx.ConnectError("refused"), 502, "coach_upstream_error"),
    ],
)
async def test_openrouter_network_failures(error: Exception, status: int, code: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(ApiError) as caught:
        await _client(handler).complete([{"role": "user", "content": "hi"}])
    assert (caught.value.status_code, caught.value.code) == (status, code)


async def test_openrouter_without_a_key_makes_no_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("must not be called")

    client = OpenRouterClient(make_settings(openrouter_api_key=None), httpx.MockTransport(handler))
    assert client.configured is False
    with pytest.raises(ApiError) as caught:
        await client.complete([{"role": "user", "content": "hi"}])
    assert caught.value.code == "coach_not_configured"


async def test_failed_model_call_stores_nothing_and_a_retry_works(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    guard: CoachGuard,
    db: AsyncSession,
) -> None:
    game_id, headers = game
    outcomes = iter([httpx.Response(500, text="boom"), httpx.Response(200, json=_ok("Recovered."))])
    app.dependency_overrides[get_coach_model] = lambda: _client(lambda _: next(outcomes))
    session_id = await new_session(api, game_id, headers)

    failed = await ask(api, session_id, headers, "Will this survive?")
    assert failed.status_code == 502
    assert failed.json()["code"] == "coach_upstream_error"
    assert API_KEY not in failed.text
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 0

    retried = await ask(api, session_id, headers, "Will this survive?")
    assert retried.status_code == 200
    assert retried.json()["assistant_message"]["content"] == "Recovered."
    assert retried.json()["session"]["message_count"] == 2


async def test_status_and_questions_when_the_coach_is_not_configured(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    guard: CoachGuard,
    db: AsyncSession,
    limiter: InMemoryRateLimiter,
) -> None:
    game_id, headers = game
    unconfigured = OpenRouterClient(make_settings(openrouter_api_key=None))
    app.dependency_overrides[get_coach_model] = lambda: unconfigured
    status = (await api.get("/api/v1/coach/status")).json()
    assert status["configured"] is False
    session_id = await new_session(api, game_id, headers)
    for _ in range(8):  # never consumes the rate-limit budget, never stores anything
        response = await ask(api, session_id, headers)
        assert response.status_code == 503
        assert response.json()["code"] == "coach_not_configured"
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 0


# --- User isolation ----------------------------------------------------------------------
async def test_users_cannot_see_or_use_each_others_conversations(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    other_user: tuple[httpx.AsyncClient, dict[str, str]],
    db: AsyncSession,
) -> None:
    game_id, headers = game
    eve, eve_headers = other_user
    session_id = await new_session(api, game_id, headers)
    await ask(api, session_id, headers, "Private question about my game")

    assert (await eve.get(f"/api/v1/coach/sessions/{session_id}")).status_code == 404
    assert (await eve.get(f"/api/v1/coach/games/{game_id}/sessions")).status_code == 404
    assert (await eve.get(f"/api/v1/coach/games/{game_id}/context")).status_code == 404
    assert (await ask(eve, session_id, eve_headers)).status_code == 404
    assert (
        await eve.delete(f"/api/v1/coach/sessions/{session_id}", headers=eve_headers)
    ).status_code == 404
    created = await eve.post(
        f"/api/v1/coach/games/{game_id}/sessions", json={}, headers=eve_headers
    )
    assert created.status_code == 404
    assert len(model.calls) == 1  # Eve's attempts never reached the model
    # Nothing of Ada's was touched.
    assert await db.scalar(select(func.count()).select_from(CoachSession)) == 1
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 2
    assert (await api.get(f"/api/v1/coach/sessions/{session_id}")).status_code == 200


async def test_the_coach_requires_a_signed_in_user_and_csrf(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    no_csrf = await api.post(
        f"/api/v1/coach/sessions/{session_id}/messages", json={"content": "hi", "ply": 1}
    )
    assert no_csrf.status_code in (401, 403)
    anonymous = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    )
    async with anonymous:
        assert (await anonymous.get("/api/v1/coach/status")).status_code == 401
    assert model.calls == []


# --- Existing limits and concurrency protections -----------------------------------------
async def test_per_user_rate_limit_applies_to_every_attempt(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    limiter: InMemoryRateLimiter,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    for index in range(COACH_BURST_PER_USER.max_hits):
        # Failed model calls count too: every attempt that reaches the model costs money.
        model.fail = ApiError(502, "coach_upstream_error", "x") if index % 2 else None
        await ask(api, session_id, headers, f"Question {index}")
    model.fail = None
    limited = await ask(api, session_id, headers, "One too many")
    assert limited.status_code == 429
    assert limited.json()["code"] == "coach_rate_limited"
    assert int(limited.headers["Retry-After"]) >= 1
    assert len(model.calls) == COACH_BURST_PER_USER.max_hits
    assert "One too many" not in (await api.get(f"/api/v1/coach/sessions/{session_id}")).text
    # Budgets are keyed by user id: someone else's budget is untouched.
    assert limiter.retry_after(COACH_BURST_PER_USER, str(uuid.uuid4())) is None


async def test_a_second_question_while_one_is_running_is_refused(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    model.gate = asyncio.Event()
    first = asyncio.create_task(ask(api, session_id, headers, "First"))
    for _ in range(50):
        await asyncio.sleep(0.01)
        if model.calls:
            break
    second = await ask(api, session_id, headers, "Second")
    assert second.status_code == 409
    assert second.json()["code"] == "coach_busy"
    model.gate.set()
    assert (await first).status_code == 200
    assert len(model.calls) == 1
    # Once it has finished, the user can ask again.
    assert (await ask(api, session_id, headers, "Third")).status_code == 200


async def test_global_concurrency_cap_refuses_instead_of_queueing() -> None:
    guard = CoachGuard(1)
    first, second = uuid.uuid4(), uuid.uuid4()
    async with guard.slot(first):
        with pytest.raises(ApiError) as caught:
            async with guard.slot(second):
                pass  # pragma: no cover
        assert caught.value.code == "coach_overloaded"
        assert caught.value.headers["Retry-After"] == "5"
    async with guard.slot(second):  # freed again
        pass


async def test_a_concurrent_writer_to_the_session_conflicts_instead_of_interleaving(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    session_factory: async_sessionmaker[AsyncSession],
    db: AsyncSession,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)

    async def sneak_in() -> None:
        async with session_factory() as other:
            other.add(
                CoachMessage(
                    session_id=uuid.UUID(session_id),
                    position=0,
                    role="user",
                    content="written elsewhere",
                )
            )
            await other.commit()

    model.before_return = sneak_in
    response = await ask(api, session_id, headers)
    assert response.status_code == 409
    assert response.json()["code"] == "conversation_changed"
    db.expire_all()
    rows = list(await db.scalars(select(CoachMessage)))
    assert [m.content for m in rows] == ["written elsewhere"]


async def test_input_limits(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    model: RecordingModel,
    guard: CoachGuard,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    too_long = await ask(api, session_id, headers, "x" * (settings.coach_max_message_chars + 1))
    assert too_long.status_code == 422 and too_long.json()["code"] == "message_too_long"
    assert (await ask(api, session_id, headers, "   ")).status_code == 422
    assert (await ask(api, session_id, headers, ply=-1)).status_code == 422
    assert (await ask(api, session_id, headers, intent="make_coffee")).status_code == 422
    assert model.calls == []

    async with session_factory() as other:
        other.add_all(
            [
                CoachMessage(
                    session_id=uuid.UUID(session_id),
                    position=i,
                    role="user",
                    content=str(i),
                )
                for i in range(settings.coach_max_messages_per_session - 1)
            ]
        )
        await other.commit()
    full = await ask(api, session_id, headers)
    assert full.status_code == 409 and full.json()["code"] == "session_full"
