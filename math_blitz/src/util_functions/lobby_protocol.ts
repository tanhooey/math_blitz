export type MatchStatus = "WAITING" | "COUNTDOWN" | "IN_PROGRESS" | "FINISHED"
export type WinMode = "target_score" | "timer"
export type Difficulty = "easy" | "medium" | "hard"
export const operatorLabels = {
    "+": "Add",
    "-": "Subtract",
    "*": "Multiply",
    "/": "Divide",
    mod: "Remainder",
    percent: "Percent",
}
export type Operator = keyof typeof operatorLabels
export const operatorSymbols: Record<Operator, string> = {
    "+": "+", "-": "−", "*": "×", "/": "÷", mod: "mod", percent: "% of",
}
export const defaultOperators: Operator[] = ["+", "-", "*", "/"]
export type FinishReason = "target_score" | "time_up"

export type LobbyPlayer = {
    player_id: string
    name: string | null
    is_host: boolean
    connected: boolean
    score: number
}

export type ScoreEntry = {
    player_id: string
    name: string | null
    score: number
}

export type LeaderboardEntry = {
    rank: number
    player_id: string
    name: string | null
    score: number
    accuracy: number | null
    fastest_correct_ms: number | null
    correct_answers: number
    total_attempts: number
}

export type Question = {
    question_id: string
    round: number
    prompt: string
    operands: number[]
    operators: string[]
}

export type LobbyState = MatchSettings & {
    game_id: string
    host_player_id: string | null
    you: LobbyPlayer
    players: LobbyPlayer[]
    status: MatchStatus
    current_round: number
    countdown_seconds: number
    ends_at: number | null
    remaining_seconds: number
    question: Question | null
    scores: ScoreEntry[]
    leaderboard: LeaderboardEntry[]
    last_winner_player_id: string | null
    finish_reason: FinishReason | null
}

export type MatchSettings = {
    win_mode: WinMode
    target_score: number
    time_limit_seconds: number
    difficulty: string
    operators: Operator[]
}

export type LobbyEvent =
    | { type: "lobby_state"; payload: LobbyState }
    | { type: "player_joined"; payload: { player: LobbyPlayer } }
    | { type: "player_left"; payload: { player_id: string; name: string | null; host_player_id: string | null } }
    | { type: "player_name_updated"; payload: { player_id: string; name: string } }
    | { type: "host_changed"; payload: { host_player_id: string; name: string | null } }
    | { type: "left_lobby"; payload: { game_id: string } }
    | { type: "match_countdown"; payload: MatchSettings & { seconds: number; status: MatchStatus; scores: ScoreEntry[] } }
    | { type: "question"; payload: Question & { scores: ScoreEntry[]; status: MatchStatus; win_mode: WinMode; target_score: number; time_limit_seconds: number; ends_at: number | null; remaining_seconds: number } }
    | { type: "answer_feedback"; payload: { question_id: string; correct: boolean; ignored?: boolean; penalty?: number; score?: number; message: string } }
    | { type: "scores_updated"; payload: { scores: ScoreEntry[]; player_id: string; penalty: number } }
    | { type: "round_won"; payload: { question_id: string; round: number; winner_player_id: string; winner_name: string | null; scores: ScoreEntry[] } }
    | { type: "match_finished"; payload: MatchSettings & { scores: ScoreEntry[]; leaderboard: LeaderboardEntry[]; finish_reason: FinishReason | null; last_winner_player_id: string | null; status: MatchStatus } }
    | { type: "returned_to_lobby"; payload: { game_id: string; status: MatchStatus } }
    | { type: "pong"; payload: Record<string, never> }
    | { type: "error"; payload: { message: string } }

export const LOBBY_PING_INTERVAL_MS = 25000

function configuredBase(value: string | undefined): string | null {
    if (typeof value !== "string") {
        return null
    }
    const trimmed = value.trim()
    return trimmed ? trimmed.replace(/\/$/, "") : null
}

export function resolveWsBase(): string {
    const configured = configuredBase(import.meta.env.VITE_WS_BASE)
    if (configured !== null) {
        return configured
    }
    if (import.meta.env.DEV) {
        return "wss://localhost:8000"
    }
    const protocol = window.location.protocol === "https:" ? "wss" : "ws"
    return `${protocol}://${window.location.host}`
}

export const WS_BASE = resolveWsBase()

export function lobbySocketUrl(gameId: string): string {
    return `${resolveWsBase()}/ws/${encodeURIComponent(gameId)}`
}

export function isLobbyEvent(value: unknown): value is LobbyEvent {
    if (typeof value !== "object" || value === null) {
        return false
    }
    const event = value as { type?: unknown; payload?: unknown }
    return typeof event.type === "string" && typeof event.payload === "object" && event.payload !== null
}

export function isActiveMatch(status: MatchStatus | undefined): boolean {
    return status === "COUNTDOWN" || status === "IN_PROGRESS" || status === "FINISHED"
}

export function asDifficulty(value: string): Difficulty {
    if (value === "easy" || value === "hard") {
        return value
    }
    return "medium"
}

export function asWinMode(value: string): WinMode {
    return value === "timer" ? "timer" : "target_score"
}

export function formatAccuracy(accuracy: number | null): string {
    if (accuracy === null) {
        return "—"
    }
    return `${accuracy}%`
}

export function formatFastest(fastestMs: number | null): string {
    if (fastestMs === null) {
        return "—"
    }
    return `${(fastestMs / 1000).toFixed(2)}s`
}

export function formatWinCondition(settings: Pick<LobbyState, "win_mode" | "target_score" | "time_limit_seconds">): string {
    if (settings.win_mode === "timer") {
        return `Timer · ${settings.time_limit_seconds}s`
    }
    return `First to ${settings.target_score}`
}

export function remainingFromDeadline(endsAt: number | null, fallback: number): number {
    if (endsAt === null) {
        return fallback
    }
    return Math.max(0, Math.ceil(endsAt - Date.now() / 1000))
}
