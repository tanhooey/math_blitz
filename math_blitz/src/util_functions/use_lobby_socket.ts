import { useEffect, useRef, useState } from "react"
import { apiRequest } from "./api.ts"
import {
    isLobbyEvent,
    LOBBY_PING_INTERVAL_MS,
    lobbySocketUrl,
    type LobbyEvent,
    type LobbyPlayer,
    type LobbyState,
    type ScoreEntry,
} from "./lobby_protocol.ts"

export type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected" | "error"

function applyScores(players: LobbyPlayer[], scores: ScoreEntry[]): LobbyPlayer[] {
    const byId = new Map(scores.map((entry) => [entry.player_id, entry.score]))
    return players.map((player) => ({
        ...player,
        score: byId.get(player.player_id) ?? player.score,
    }))
}

function applyYouScore(you: LobbyPlayer, scores: ScoreEntry[]): LobbyPlayer {
    const score = scores.find((entry) => entry.player_id === you.player_id)?.score
    return score === undefined ? you : { ...you, score }
}

function applyPlayerList(
    players: LobbyPlayer[],
    updater: (players: LobbyPlayer[]) => LobbyPlayer[],
): LobbyPlayer[] {
    return updater(players.map((player) => ({ ...player })))
}

export function useLobbySocket(
    gameId: string | undefined,
    onLeftLobby: () => void,
    onEvent?: (event: LobbyEvent) => void,
) {
    const socketRef = useRef<WebSocket | null>(null)
    const leavingRef = useRef(false)
    const onLeftLobbyRef = useRef(onLeftLobby)
    const onEventRef = useRef(onEvent)
    const [lobby, setLobby] = useState<LobbyState | null>(null)
    const [status, setStatus] = useState<ConnectionStatus>("connecting")
    const [errorMessage, setErrorMessage] = useState<string | null>(null)

    useEffect(() => {
        onLeftLobbyRef.current = onLeftLobby
        onEventRef.current = onEvent
    }, [onLeftLobby, onEvent])

    useEffect(() => {
        if (!gameId) {
            return
        }

        let cancelled = false
        let retryTimer: number | undefined
        let pingTimer: number | undefined
        let retryAttempt = 0
        leavingRef.current = false

        const stopPing = () => {
            if (pingTimer !== undefined) {
                window.clearInterval(pingTimer)
                pingTimer = undefined
            }
        }

        const applySnapshot = (snapshot: LobbyState) => {
            setLobby(snapshot)
            setErrorMessage(null)
        }

        const handleEvent = (raw: unknown) => {
            if (!isLobbyEvent(raw)) {
                return
            }

            if (raw.type === "pong") {
                return
            }

            onEventRef.current?.(raw)

            if (raw.type === "lobby_state") {
                retryAttempt = 0
                setStatus("connected")
                applySnapshot(raw.payload)
                return
            }

            if (raw.type === "error") {
                setErrorMessage(raw.payload.message)
                return
            }

            if (raw.type === "left_lobby") {
                leavingRef.current = true
                onLeftLobbyRef.current()
                return
            }

            setLobby((current) => {
                if (!current) {
                    return current
                }

                if (raw.type === "player_joined") {
                    const exists = current.players.some((player) => player.player_id === raw.payload.player.player_id)
                    const players = exists
                        ? current.players.map((player) =>
                            player.player_id === raw.payload.player.player_id ? raw.payload.player : player,
                        )
                        : [...current.players, raw.payload.player]
                    return { ...current, players }
                }

                if (raw.type === "player_left") {
                    const players = current.players.filter((player) => player.player_id !== raw.payload.player_id)
                    const youStillHere = current.you.player_id !== raw.payload.player_id
                    return {
                        ...current,
                        players,
                        host_player_id: raw.payload.host_player_id,
                        you: youStillHere
                            ? {
                                ...current.you,
                                is_host: current.you.player_id === raw.payload.host_player_id,
                            }
                            : current.you,
                    }
                }

                if (raw.type === "player_name_updated") {
                    const players = applyPlayerList(current.players, (list) =>
                        list.map((player) =>
                            player.player_id === raw.payload.player_id
                                ? { ...player, name: raw.payload.name }
                                : player,
                        ),
                    )
                    return {
                        ...current,
                        players,
                        scores: current.scores.map((entry) =>
                            entry.player_id === raw.payload.player_id ? { ...entry, name: raw.payload.name } : entry,
                        ),
                        you: current.you.player_id === raw.payload.player_id
                            ? { ...current.you, name: raw.payload.name }
                            : current.you,
                    }
                }

                if (raw.type === "host_changed") {
                    const players = applyPlayerList(current.players, (list) =>
                        list.map((player) => ({
                            ...player,
                            is_host: player.player_id === raw.payload.host_player_id,
                        })),
                    )
                    return {
                        ...current,
                        players,
                        host_player_id: raw.payload.host_player_id,
                        you: {
                            ...current.you,
                            is_host: current.you.player_id === raw.payload.host_player_id,
                        },
                    }
                }

                if (raw.type === "match_countdown") {
                    return {
                        ...current,
                        status: "COUNTDOWN",
                        countdown_seconds: raw.payload.seconds,
                        win_mode: raw.payload.win_mode,
                        target_score: raw.payload.target_score,
                        time_limit_seconds: raw.payload.time_limit_seconds,
                        difficulty: raw.payload.difficulty,
                        operators: raw.payload.operators ?? current.operators,
                        question: null,
                        current_round: 0,
                        scores: raw.payload.scores,
                        players: applyScores(current.players, raw.payload.scores),
                        you: applyYouScore(current.you, raw.payload.scores),
                        last_winner_player_id: null,
                        leaderboard: [],
                        finish_reason: null,
                        ends_at: null,
                        remaining_seconds: raw.payload.win_mode === "timer" ? raw.payload.time_limit_seconds : 0,
                    }
                }

                if (raw.type === "question") {
                    const {
                        scores,
                        status: matchStatus,
                        win_mode,
                        target_score,
                        time_limit_seconds,
                        ends_at,
                        remaining_seconds,
                        ...question
                    } = raw.payload
                    return {
                        ...current,
                        status: matchStatus,
                        question,
                        current_round: question.round,
                        countdown_seconds: 0,
                        scores,
                        players: applyScores(current.players, scores),
                        you: applyYouScore(current.you, scores),
                        win_mode,
                        target_score,
                        time_limit_seconds,
                        ends_at,
                        remaining_seconds,
                    }
                }

                if (raw.type === "scores_updated") {
                    return {
                        ...current,
                        scores: raw.payload.scores,
                        players: applyScores(current.players, raw.payload.scores),
                        you: applyYouScore(current.you, raw.payload.scores),
                    }
                }

                if (raw.type === "round_won") {
                    return {
                        ...current,
                        question: current.question?.question_id === raw.payload.question_id ? null : current.question,
                        scores: raw.payload.scores,
                        players: applyScores(current.players, raw.payload.scores),
                        you: applyYouScore(current.you, raw.payload.scores),
                        last_winner_player_id: raw.payload.winner_player_id,
                    }
                }

                if (raw.type === "match_finished") {
                    return {
                        ...current,
                        status: "FINISHED",
                        question: null,
                        scores: raw.payload.scores,
                        players: applyScores(current.players, raw.payload.scores),
                        you: applyYouScore(current.you, raw.payload.scores),
                        last_winner_player_id: raw.payload.last_winner_player_id,
                        leaderboard: raw.payload.leaderboard,
                        finish_reason: raw.payload.finish_reason,
                        win_mode: raw.payload.win_mode,
                        target_score: raw.payload.target_score,
                        time_limit_seconds: raw.payload.time_limit_seconds,
                        difficulty: raw.payload.difficulty,
                        operators: raw.payload.operators ?? current.operators,
                        remaining_seconds: 0,
                    }
                }

                if (raw.type === "returned_to_lobby") {
                    return {
                        ...current,
                        status: "WAITING",
                        question: null,
                        current_round: 0,
                        countdown_seconds: 0,
                        last_winner_player_id: null,
                        leaderboard: [],
                        finish_reason: null,
                        ends_at: null,
                        remaining_seconds: 0,
                    }
                }

                return current
            })
        }

        const connectSocket = () => {
            if (cancelled || leavingRef.current) {
                return
            }

            setStatus(retryAttempt === 0 ? "connecting" : "reconnecting")
            const socket = new WebSocket(lobbySocketUrl(gameId))
            socketRef.current = socket

            socket.onopen = () => {
                if (cancelled) {
                    return
                }
                // Wait for the authoritative lobby snapshot before enabling play.
                stopPing()
                pingTimer = window.setInterval(() => {
                    if (socket.readyState === WebSocket.OPEN) {
                        socket.send(JSON.stringify({ type: "ping", payload: {} }))
                    }
                }, LOBBY_PING_INTERVAL_MS)
            }

            socket.onmessage = (event) => {
                try {
                    handleEvent(JSON.parse(event.data as string) as unknown)
                } catch {
                    setErrorMessage("The lobby sent an unreadable update.")
                }
            }

            socket.onerror = () => {
                if (!cancelled) {
                    setStatus("error")
                }
            }

            socket.onclose = (event) => {
                stopPing()
                if (cancelled || leavingRef.current) {
                    return
                }
                if ([4401, 4403, 4404].includes(event.code)) {
                    setLobby(null)
                    setStatus("error")
                    return
                }
                setStatus("disconnected")
                const delay = Math.min(1000 * 2 ** retryAttempt, 5000)
                retryAttempt += 1
                retryTimer = window.setTimeout(() => {
                    setStatus("reconnecting")
                    connectSocket()
                }, delay)
            }
        }

        const loadLobby = async () => {
            try {
                const snapshot = await apiRequest<LobbyState>(`/api/lobby/${encodeURIComponent(gameId)}`)
                if (cancelled) {
                    return
                }
                applySnapshot(snapshot)
                connectSocket()
            } catch (error) {
                if (cancelled) {
                    return
                }
                setStatus("error")
                setErrorMessage(error instanceof Error ? error.message : "Unable to load this lobby.")
            }
        }

        void loadLobby()

        return () => {
            cancelled = true
            stopPing()
            if (retryTimer !== undefined) {
                window.clearTimeout(retryTimer)
            }
            socketRef.current?.close()
            socketRef.current = null
        }
    }, [gameId])

    const sendEvent = (type: string, payload: Record<string, unknown> = {}) => {
        const socket = socketRef.current
        if (status !== "connected" || !socket || socket.readyState !== WebSocket.OPEN) {
            return false
        }
        socket.send(JSON.stringify({ type, payload }))
        return true
    }

    const markLeaving = () => {
        leavingRef.current = true
    }

    return {
        lobby,
        status,
        errorMessage,
        setErrorMessage,
        socketRef,
        sendEvent,
        markLeaving,
        leavingRef,
    }
}
