/** Mirrors `app.modules.health.schemas.HealthResponse` in the backend. */
export interface HealthResponse {
  status: "ok" | "degraded";
  app: string;
  version: string;
  environment: string;
  database: "ok" | "unavailable";
}

/** Mirrors `app.modules.ratings.schemas.RatingRead`. */
export type RatingPool = "bullet" | "blitz" | "rapid" | "classical";

export interface Rating {
  pool: RatingPool;
  rating: number;
  deviation: number;
  volatility: number;
  rated_games: number;
  provisional: boolean;
  last_rated_at: string | null;
}

/** Mirrors `app.modules.users.schemas.IdentityRead`. */
export interface LinkedIdentity {
  provider: "google" | "password";
  email: string | null;
  email_verified: boolean;
  created_at: string;
  last_login_at: string | null;
}

/** Mirrors `app.modules.users.schemas.UserRead`. */
export interface User {
  id: string;
  username: string;
  display_name: string;
  email: string | null;
  email_verified: boolean;
  avatar_url: string | null;
  status: "active" | "suspended" | "deactivated";
  created_at: string;
  /** False until the user has confirmed a username (end of registration). */
  onboarded: boolean;
  ratings: Rating[];
  identities: LinkedIdentity[];
}

/** Mirrors `app.modules.auth.schemas.SessionInfo`. */
export interface SessionInfo {
  user: User;
  csrf_token: string;
  expires_at: string;
}

export interface AuthProviders {
  google: boolean;
  /** Email + password sign-in (always available). */
  password: boolean;
  /** Whether the server can send email: password recovery. */
  email_delivery: boolean;
  password_min_length: number;
}

/** Generic `{detail}` answer of the email + password endpoints. */
export interface ApiMessage {
  detail: string;
}

export interface RegisterRequest {
  email: string;
  username: string;
  password: string;
  password_confirm: string;
}

export interface UserUpdate {
  username?: string;
  display_name?: string;
  avatar?: "provider" | "none";
}

export interface UsernameAvailability {
  username: string;
  available: boolean;
  reason: "invalid" | "reserved" | "taken" | null;
}

// --- Chess.com connection (app.modules.chesscom.schemas) ------------------------
export type ImportStatus = "pending" | "running" | "completed" | "failed" | "interrupted";

export interface ChessComProfile {
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  profile_url: string | null;
  title: string | null;
  joined_at: string | null;
}

export interface ImportProgress {
  status: ImportStatus;
  started_at: string | null;
  finished_at: string | null;
  archives_total: number;
  archives_done: number;
  games_added: number;
  error_code: string | null;
  error: string | null;
}

export interface ChessComConnection {
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  profile_url: string | null;
  title: string | null;
  connected_at: string;
  last_synced_at: string | null;
  games_imported: number;
  archives_known: number;
  archives_failed: number;
  sync: ImportProgress;
  /** Seconds until a manual sync is allowed again; null when allowed. */
  sync_available_in: number | null;
  disclaimer: string;
}

export interface ChessComConnectionStatus {
  connection: ChessComConnection | null;
  disclaimer: string;
}

// --- Imported games (app.modules.games.schemas) ----------------------------------
export type GameOutcome = "win" | "draw" | "loss";
/** Chess.com's time classes (it has no "classical": long games are rapid or daily). */
export type TimeClass = "bullet" | "blitz" | "rapid" | "daily";

export interface GameSummary {
  id: string;
  source: "chesscom";
  game_url: string;
  user_color: "white" | "black";
  result: GameOutcome;
  opponent_username: string;
  opponent_rating: number | null;
  user_rating: number | null;
  white_username: string;
  black_username: string;
  white_rating: number | null;
  black_rating: number | null;
  white_result: string;
  black_result: string;
  time_control: string;
  time_control_label: string;
  time_class: string;
  rated: boolean;
  started_at: string | null;
  ended_at: string;
  eco: string | null;
  opening_name: string | null;
  ply_count: number;
}

export interface GamePage {
  items: GameSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface GameDetail extends GameSummary {
  pgn: string;
  initial_fen: string | null;
  opening_url: string | null;
  imported_at: string;
}

// --- Engine analysis (app.modules.analysis.schemas) -------------------------------
export type AnalysisStatus = "pending" | "running" | "completed" | "failed";
export type MoveClassification = "best" | "good" | "inaccuracy" | "mistake" | "blunder";

/** Traditional annotations: !! brilliant, ! good, !? interesting, ?! dubious, ? mistake, ?? blunder. */
export type AnnotationKind =
  "brilliant" | "good" | "interesting" | "dubious" | "mistake" | "blunder";
export type ErrorCategory =
  "allowed_mate" | "lost_material" | "missed_tactic" | "threw_away_advantage" | "positional_slip";
export type GamePhase = "opening" | "middlegame" | "endgame";

export interface EngineInfo {
  available: boolean;
  default_depth: number;
  min_depth: number;
  max_depth: number;
}

/** Engine output for one position; scores are from White's point of view. */
export interface PositionEval {
  ply: number;
  fen: string;
  turn: "white" | "black";
  move_san: string | null;
  move_uci: string | null;
  cp: number | null;
  mate: number | null;
  terminal: string | null;
  best_move_uci: string | null;
  best_move_san: string | null;
  pv: string[];
  depth: number;
  /** Runner-up line; absent from analyses stored before it was recorded. */
  multipv?: number | null;
  alt_move_san?: string | null;
  alt_cp?: number | null;
  alt_mate?: number | null;
}

export interface MoveEval {
  ply: number;
  san: string | null;
  uci: string | null;
  color: "white" | "black";
  win_chance_before: number;
  win_chance_after: number;
  win_chance_loss: number;
  classification: MoveClassification;
  best_move_san: string | null;
  best_move_uci: string | null;
  /** Null for unremarkable moves. Computed by the server from Stockfish output. */
  annotation: AnnotationKind | null;
  symbol: string | null;
  /** Stable code for why (or why not): "loss", "forced", "incomplete_analysis", ... */
  reason: string;
  explanation: string | null;
  /** "limited": the data needed to certify positive annotations was missing. */
  evidence: "full" | "limited";
  sacrifice: number | null;
  category: ErrorCategory | null;
  phase: GamePhase | null;
  alt_move_san: string | null;
}

export type AnnotationCounts = Record<AnnotationKind, number>;

export interface MistakeCounts {
  inaccuracy: number;
  mistake: number;
  blunder: number;
}

export interface GameAnalysis {
  id: string;
  status: AnalysisStatus;
  depth: number;
  engine: string | null;
  positions_done: number;
  positions_total: number;
  error: string | null;
  requested_at: string;
  started_at: string | null;
  completed_at: string | null;
  positions: PositionEval[] | null;
  moves: MoveEval[] | null;
  summary: Record<"white" | "black", MistakeCounts> | null;
  annotations: Record<"white" | "black", AnnotationCounts> | null;
  /** False: no runner-up lines were stored, so `!` and `!!` can't be certified. */
  complete_for_annotations: boolean | null;
}

export interface AnalysisState {
  engine: EngineInfo;
  analysis: GameAnalysis | null;
}

// --- AI Coach (app.modules.coach.schemas) -------------------------------------------
export type CoachIntent =
  | "why_bad"
  | "why_brilliant"
  | "compare_best"
  | "threats"
  | "ideas"
  | "alternatives"
  | "position"
  | "similar_advice";

export interface CoachStatus {
  configured: boolean;
  questions_per_minute: number;
  questions_per_hour: number;
  max_message_chars: number;
}

export interface CoachSession {
  id: string;
  game_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface CoachMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  /** Board position (half-moves) the player was looking at. */
  ply: number | null;
  engine_depth: number | null;
  created_at: string;
}

export interface CoachSessionDetail extends CoachSession {
  messages: CoachMessage[];
}

export interface CoachAnswer {
  session: CoachSession;
  user_message: CoachMessage;
  assistant_message: CoachMessage;
  grounded: "engine" | "none";
}

// --- Move insights (app.modules.analysis.insights) ---------------------------------
export interface InsightExample {
  game_id: string;
  ply: number;
  san: string | null;
  symbol: string | null;
  annotation: AnnotationKind;
  category: ErrorCategory | null;
  fen_before: string;
  best_move_san: string | null;
  explanation: string | null;
  win_chance_loss: number;
  opponent_username: string;
  user_color: "white" | "black";
  ended_at: string;
}

export interface MoveInsights {
  total_games: number;
  analyzed_games: number;
  unanalyzed_games: number;
  min_games: number;
  ready: boolean;
  moves_analyzed: number | null;
  counts: AnnotationCounts | null;
  limited_evidence_games: number | null;
  categories: { category: ErrorCategory; errors: number; games: number }[];
  phases: { phase: GamePhase; moves: number; errors: number }[];
  recurring: { category: ErrorCategory; games: number; errors: number; game_ids: string[] }[];
  examples: InsightExample[];
}
