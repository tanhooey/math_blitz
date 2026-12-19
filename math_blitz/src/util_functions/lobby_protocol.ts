export type LobbyPlayer = {
    player_id: string
    name: string | null
    is_host: boolean
    connected: boolean
}

export type LobbyState = {
    game_id: string
    host_player_id: string | null
    you: LobbyPlayer
    players: LobbyPlayer[]
}

export type LobbyEvent =
    | { type: "lobby_state"; payload: LobbyState }
    | { type: "player_joined"; payload: { player: LobbyPlayer } }
    | { type: "player_left"; payload: { player_id: string; name: string | null; host_player_id: string | null } }
    | { type: "player_name_updated"; payload: { player_id: string; name: string } }
    | { type: "host_changed"; payload: { host_player_id: string; name: string | null } }
    | { type: "left_lobby"; payload: { game_id: string } }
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
