"""Which topics a mistake belongs to, derived from the board and the stored engine data.

Pure functions, no I/O. Every rule reads either the engine's verdict (category, best move,
the opponent's best reply in the stored line) or plain board geometry (attacks, defenders,
pins). Nothing is guessed: a rule that cannot be checked on the stored data does not fire.
A single mistake can belong to several topics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import chess

from app.modules.analysis.annotations import PIECE_VALUE

Scope = Literal["all", "opening", "endgame"]
Area = Literal["tactics", "positional", "opening", "endgame"]


@dataclass(frozen=True, slots=True)
class Topic:
    id: str
    label: str
    area: Area
    scope: Scope
    how: str


TOPICS: tuple[Topic, ...] = (
    Topic(
        "hanging_pieces",
        "Hanging pieces",
        "tactics",
        "all",
        "Your move left a piece capturable for free (or for a cheaper piece) and Stockfish's "
        "reply takes it.",
    ),
    Topic(
        "forks",
        "Forks",
        "tactics",
        "all",
        "Stockfish's reply forks two of your pieces, or the best move was a fork you missed.",
    ),
    Topic(
        "pins_discoveries",
        "Pins and discovered attacks",
        "tactics",
        "all",
        "Stockfish's reply pins one of your pieces or gives a discovered check, or the best "
        "move did that for you.",
    ),
    Topic(
        "back_rank",
        "Back-rank weaknesses",
        "tactics",
        "all",
        "The engine line ends in a back-rank mate against you, or the best move was one.",
    ),
    Topic(
        "missed_forcing_moves",
        "Missed checks, captures and promotions",
        "tactics",
        "all",
        "Stockfish's best move was a check, capture or promotion and you played something else.",
    ),
    Topic(
        "forcing_replies",
        "Calculating forcing replies",
        "tactics",
        "all",
        "A mistake or blunder that allowed a forcing reply (a capture or a check) from "
        "the opponent in Stockfish's line.",
    ),
    Topic(
        "king_safety",
        "King safety",
        "positional",
        "all",
        "Your move allowed a mating attack, or moved a pawn shielding your castled king and "
        "was a mistake.",
    ),
    Topic(
        "unnecessary_pawn_moves",
        "Unnecessary pawn moves",
        "positional",
        "all",
        "A quiet pawn push that Stockfish rates as a mistake, with no tactical reason found.",
    ),
    Topic(
        "poor_exchanges",
        "Poor exchanges",
        "positional",
        "all",
        "A capture that Stockfish rates as a mistake without a tactical reason.",
    ),
    Topic(
        "opening_development",
        "Opening development",
        "opening",
        "opening",
        "A mistake in the opening on a move that did not develop a piece or castle while two "
        "or more minor pieces were still at home.",
    ),
    Topic(
        "opening_material_loss",
        "Early material losses",
        "opening",
        "opening",
        "A mistake in the first 10 moves that loses material along Stockfish's line.",
    ),
    Topic(
        "endgame_conversion",
        "Converting winning endgames",
        "endgame",
        "endgame",
        "An endgame mistake made when you stood clearly better (65%+ winning chances).",
    ),
    Topic(
        "endgame_defense",
        "Defending worse endgames",
        "endgame",
        "endgame",
        "An endgame mistake made when you stood clearly worse (35% or less winning chances).",
    ),
    Topic(
        "endgame_king_activity",
        "King activity in endgames",
        "endgame",
        "endgame",
        "In an endgame Stockfish's best move was a king move and you played something else.",
    ),
    Topic(
        "endgame_promotion",
        "Pawn promotion technique",
        "endgame",
        "endgame",
        "In an endgame Stockfish's best move promoted or pushed a pawn to the 7th rank "
        "and you did not.",
    ),
    Topic(
        "rook_endgames",
        "Rook endgames",
        "endgame",
        "endgame",
        "An endgame mistake in a position with only rooks and pawns.",
    ),
)
TOPIC_BY_ID = {t.id: t for t in TOPICS}

# Practice topics that are not weaknesses: exercises from the explicitly chosen "general" and
# "position" modes. They never appear in the weakness profile.
GENERAL_TOPICS = {
    "general_practice": "General practice",
    "position_practice": "Position practice",
}
EXERCISE_TOPICS = {*TOPIC_BY_ID, *GENERAL_TOPICS}

# Topics in the brief that the stored data cannot support. They are reported as such and
# never given a status.
NOT_ASSESSED: tuple[tuple[str, str, Area, str], ...] = (
    ("skewers", "Skewers", "tactics", "No reliable detector on stored engine data yet."),
    ("piece_activity", "Piece activity", "positional", "Needs a positional evaluator."),
    ("weak_squares", "Weak squares", "positional", "Needs a positional evaluator."),
    ("pawn_structure", "Pawn structure", "positional", "Needs a positional evaluator."),
    ("closed_plans", "Plans in closed positions", "positional", "Needs a positional evaluator."),
    (
        "opening_repertoire",
        "Deviations from known lines",
        "opening",
        "Chessway has no repertoire to compare against yet; see opening hotspots instead.",
    ),
    ("opposition", "Opposition", "endgame", "No reliable detector on stored engine data yet."),
)

KING_VALUE = 100


def _value(piece: chess.Piece) -> int:
    return KING_VALUE if piece.piece_type == chess.KING else PIECE_VALUE.get(piece.piece_type, 0)


def _is_hanging(after_move: chess.Board, reply: chess.Move, mover: chess.Color) -> bool:
    """The reply wins a piece (not a pawn) of `mover` that is undefended or only guarded
    by a piece worth more than the capturer."""
    if not after_move.is_capture(reply) or after_move.is_en_passant(reply):
        return False
    victim = after_move.piece_at(reply.to_square)
    attacker = after_move.piece_at(reply.from_square)
    if victim is None or attacker is None or victim.color != mover or _value(victim) < 3:
        return False
    defended = after_move.is_attacked_by(mover, reply.to_square)
    return (not defended) or _value(attacker) < _value(victim)


def _is_fork(board: chess.Board, move: chess.Move) -> bool:
    """`move` (legal on `board`) forks two or more targets of the other side."""
    mover = board.turn
    work = board.copy(stack=False)
    work.push(move)
    square = move.to_square
    piece = work.piece_at(square)
    if piece is None:
        return False
    worth = _value(piece)
    # The forking piece must not simply be taken by something cheaper.
    for capturer in work.attackers(not mover, square):
        capturing = work.piece_at(capturer)
        if capturing is not None and _value(capturing) < worth:
            return False
    winnable = 0
    for target in work.attacks(square):
        victim = work.piece_at(target)
        if victim is None or victim.color == mover:
            continue
        is_king = victim.piece_type == chess.KING
        wins_material = victim.piece_type != chess.PAWN and (
            _value(victim) > worth or not work.is_attacked_by(not mover, target)
        )
        if is_king or wins_material:
            winnable += 1
    return winnable >= 2


def _creates_pin(board: chess.Board, move: chess.Move) -> bool:
    """After `move`, a new absolute pin of a piece worth 3+ that is attacked."""
    mover = board.turn
    other = not mover
    before = {
        sq
        for sq, p in board.piece_map().items()
        if p.color == other and p.piece_type != chess.KING and board.is_pinned(other, sq)
    }
    work = board.copy(stack=False)
    work.push(move)
    for square, piece in work.piece_map().items():
        if (
            piece.color == other
            and piece.piece_type != chess.KING
            and _value(piece) >= 3
            and square not in before
            and work.is_pinned(other, square)
            and work.is_attacked_by(mover, square)
        ):
            return True
    return False


def _is_discovered_check(board: chess.Board, move: chess.Move) -> bool:
    work = board.copy(stack=False)
    work.push(move)
    return work.is_check() and move.to_square not in work.checkers()


def _is_back_rank_mate(board: chess.Board) -> bool:
    """`board` is checkmate, the mated king sits on its back rank, a rook or queen on the
    same rank delivers it."""
    if not board.is_checkmate():
        return False
    loser = board.turn
    king = board.king(loser)
    if king is None or chess.square_rank(king) != (0 if loser == chess.WHITE else 7):
        return False
    for checker in board.checkers():
        piece = board.piece_at(checker)
        if (
            piece is not None
            and piece.piece_type in (chess.ROOK, chess.QUEEN)
            and chess.square_rank(checker) == chess.square_rank(king)
        ):
            return True
    return False


def _line_ends_in_back_rank_mate(board: chess.Board, line: list[str]) -> bool:
    work = board.copy(stack=False)
    for san in line:
        try:
            work.push_san(san)
        except ValueError:
            return False
    return _is_back_rank_mate(work)


def _minors_at_home(board: chess.Board, color: chess.Color) -> int:
    home = (
        (chess.B1, chess.G1, chess.C1, chess.F1)
        if color == chess.WHITE
        else (chess.B8, chess.G8, chess.C8, chess.F8)
    )
    return sum(
        1
        for sq in home
        if (p := board.piece_at(sq)) is not None
        and p.color == color
        and p.piece_type in (chess.KNIGHT, chess.BISHOP)
    )


def _develops(board: chess.Board, move: chess.Move) -> bool:
    if board.is_castling(move):
        return True
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type not in (chess.KNIGHT, chess.BISHOP):
        return False
    home_rank = 0 if board.turn == chess.WHITE else 7
    return chess.square_rank(move.from_square) == home_rank


def _shield_pawn_move(board: chess.Board, move: chess.Move) -> bool:
    """A non-capturing pawn move next to a castled king (king on its back rank, off the
    centre files, pawn within a file of the king)."""
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type != chess.PAWN or board.is_capture(move):
        return False
    color = board.turn
    king = board.king(color)
    if king is None:
        return False
    back = 0 if color == chess.WHITE else 7
    if chess.square_rank(king) != back or chess.square_file(king) in (3, 4):
        return False
    start_rank = 1 if color == chess.WHITE else 6
    return (
        chess.square_rank(move.from_square) == start_rank
        and abs(chess.square_file(move.from_square) - chess.square_file(king)) <= 1
    )


def _rooks_and_pawns_only(board: chess.Board) -> bool:
    kinds = {p.piece_type for p in board.piece_map().values()}
    return chess.ROOK in kinds and not kinds & {chess.QUEEN, chess.KNIGHT, chess.BISHOP}


def _safe_move(board: chess.Board, uci: Any) -> chess.Move | None:
    if not isinstance(uci, str):
        return None
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    return move if move in board.legal_moves else None


def detect_topics(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    category: str | None,
    phase: str | None,
    win_chance_before: float,
) -> list[str]:
    """Topic ids for one mistake/blunder.

    `before`/`after` are the stored positions around the move; `category` and `phase` are
    the move's verdict from `annotations.py`.
    """
    try:
        board = chess.Board(before["fen"])
    except (KeyError, TypeError, ValueError):
        return []
    move = _safe_move(board, after.get("move_uci"))
    if move is None:
        return []
    mover = board.turn
    best = _safe_move(board, before.get("best_move_uci"))
    after_move = board.copy(stack=False)
    after_move.push(move)
    line = [str(s) for s in (after.get("pv") or [])]
    reply: chess.Move | None = None
    if line:
        try:
            reply = after_move.parse_san(line[0])
        except ValueError:
            reply = None

    found: list[str] = []

    def add(topic: str) -> None:
        if topic not in found:
            found.append(topic)

    piece = board.piece_at(move.from_square)
    tactical = False

    if reply is not None and _is_hanging(after_move, reply, mover):
        add("hanging_pieces")
        tactical = True
    if reply is not None and _is_fork(after_move, reply):
        add("forks")
        tactical = True
    if best is not None and best != move and _is_fork(board, best):
        add("forks")
        tactical = True
    if reply is not None and (
        _creates_pin(after_move, reply) or _is_discovered_check(after_move, reply)
    ):
        add("pins_discoveries")
        tactical = True
    if (
        best is not None
        and best != move
        and (_creates_pin(board, best) or _is_discovered_check(board, best))
    ):
        add("pins_discoveries")
        tactical = True
    back_rank = _line_ends_in_back_rank_mate(after_move, line)
    if best is not None and best != move:
        mate_board = board.copy(stack=False)
        mate_board.push(best)
        back_rank = back_rank or _is_back_rank_mate(mate_board)
    if back_rank:
        add("back_rank")
        tactical = True
    if category == "missed_tactic":
        add("missed_forcing_moves")
        tactical = True
    if reply is not None and (after_move.is_capture(reply) or after_move.gives_check(reply)):
        add("forcing_replies")
        tactical = True

    if (category == "allowed_mate" and not back_rank) or _shield_pawn_move(board, move):
        add("king_safety")
    if (
        piece is not None
        and piece.piece_type == chess.PAWN
        and not board.is_capture(move)
        and category == "positional_slip"
        and phase != "endgame"
        and not tactical
    ):
        add("unnecessary_pawn_moves")
    if (
        board.is_capture(move)
        and category in ("positional_slip", "lost_material", "threw_away_advantage")
        and not tactical
    ):
        add("poor_exchanges")

    if phase == "opening":
        if (
            not _develops(board, move)
            and _minors_at_home(after_move, mover) >= 2
            and int(after.get("ply", 0)) >= 5
        ):
            add("opening_development")
        if category == "lost_material":
            add("opening_material_loss")

    if phase == "endgame":
        if win_chance_before >= 65.0:
            add("endgame_conversion")
        elif win_chance_before <= 35.0:
            add("endgame_defense")
        best_piece = board.piece_at(best.from_square) if best is not None else None
        if best is not None and best != move and best_piece is not None:
            if best_piece.piece_type == chess.KING:
                add("endgame_king_activity")
            if best.promotion is not None or (
                best_piece.piece_type == chess.PAWN
                and chess.square_rank(
                    best.to_square if mover == chess.WHITE else best.to_square ^ 56
                )
                >= 6
            ):
                add("endgame_promotion")
        if _rooks_and_pawns_only(board):
            add("rook_endgames")
    return found
