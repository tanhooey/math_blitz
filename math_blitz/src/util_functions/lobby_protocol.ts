export type MatchStatus = "WAITING" | "COUNTDOWN" | "IN_PROGRESS" | "FINISHED"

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

export type Question = {
    question_id: string
    round: number
    total_rounds: number
    prompt: string
    left: number
    right: number
    operator: string
}

export type LobbyState = {
    game_id: string
    host_player_id: string | null
    you: LobbyPlayer
    players: LobbyPlayer[]
    status: MatchStatus
    round_count: number
    difficulty: string
    current_round: number
    countdown_seconds: number
    question: Question | null
    scores: ScoreEntry[]
    last_winner_player_id: string | null
}

export type LobbyEvent =
    | { type: "lobby_state"; payload: LobbyState }
    | { type: "player_joined"; payload: { player: LobbyPlayer } }
    | { type: "player_left"; payload: { player_id: string; name: string | null; host_player_id: string | null } }
    | { type: "player_name_updated"; payload: { player_id: string; name: string } }
    | { type: "host_changed"; payload: { host_player_id: string; name: string | null } }
    | { type: "left_lobby"; payload: { game_id: string } }
    | { type: "match_countdown"; payload: { seconds: number; round_count: number; difficulty: string; status: MatchStatus; scores: ScoreEntry[] } }
    | { type: "question"; payload: Question & { scores: ScoreEntry[]; status: MatchStatus } }
    | { type: "answer_feedback"; payload: { question_id: string; correct: boolean; ignored?: boolean; message: string } }
    | { type: "round_won"; payload: { question_id: string; round: number; winner_player_id: string; winner_name: string | null; scores: ScoreEntry[] } }
    | { type: "match_finished"; payload: { scores: ScoreEntry[]; round_count: number; last_winner_player_id: string | null } }
    | { type: "returned_to_lobby"; payload: { game_id: string; status: MatchStatus } }
    | { type: "error"; payload: { message: string } }

export const WS_BASE = "wss://localhost:8000"

export function lobbySocketUrl(gameId: string): string {
    return `${WS_BASE}/ws/${encodeURIComponent(gameId)}`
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
