import { useEffect, useMemo, useRef, useState } from "react"
import type { FormEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"
import Button from "./components/Button"
import TextInput from "./components/TextInput"
import { apiRequest } from "./util_functions/api.ts"
import {
    isLobbyEvent,
    lobbySocketUrl,
    type LobbyPlayer,
    type LobbyState,
} from "./util_functions/lobby_protocol.ts"

type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected" | "error"

function applyPlayerList(
    players: LobbyPlayer[],
    updater: (players: LobbyPlayer[]) => LobbyPlayer[],
): LobbyPlayer[] {
    return updater(players.map((player) => ({ ...player })))
}

export default function Lobby() {
    const { gameId } = useParams()
    const navigate = useNavigate()
    const socketRef = useRef<WebSocket | null>(null)
    const leavingRef = useRef(false)
    const [lobby, setLobby] = useState<LobbyState | null>(null)
    const [status, setStatus] = useState<ConnectionStatus>("connecting")
    const [errorMessage, setErrorMessage] = useState<string | null>(null)
    const [copyLabel, setCopyLabel] = useState("Copy code")
    const [nameError, setNameError] = useState<string | null>(null)

    const you = lobby?.you ?? null
    const isHost = Boolean(you?.is_host)

    const statusLabel = useMemo(() => {
        switch (status) {
            case "connecting":
                return "Connecting…"
            case "connected":
                return "Connected"
            case "reconnecting":
                return "Reconnecting…"
            case "disconnected":
                return "Disconnected"
            case "error":
                return "Connection error"
        }
    }, [status])

    useEffect(() => {
        if (!gameId) {
            return
        }

        let cancelled = false
        let retryTimer: number | undefined
        let retryAttempt = 0
        leavingRef.current = false

        const applySnapshot = (snapshot: LobbyState) => {
            setLobby(snapshot)
            setErrorMessage(null)
        }

        const handleEvent = (raw: unknown) => {
            if (!isLobbyEvent(raw)) {
                return
            }

            if (raw.type === "lobby_state") {
                applySnapshot(raw.payload)
                return
            }

            if (raw.type === "error") {
                setErrorMessage(raw.payload.message)
                setStatus("error")
                return
            }

            if (raw.type === "left_lobby") {
                leavingRef.current = true
                navigate("/")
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
                retryAttempt = 0
                setStatus("connected")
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

            socket.onclose = () => {
                if (cancelled || leavingRef.current) {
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
            if (retryTimer !== undefined) {
                window.clearTimeout(retryTimer)
            }
            socketRef.current?.close()
            socketRef.current = null
        }
    }, [gameId, navigate])

    const handleCopyCode = async () => {
        if (!gameId) {
            return
        }
        try {
            await navigator.clipboard.writeText(gameId)
            setCopyLabel("Copied!")
            window.setTimeout(() => setCopyLabel("Copy code"), 1500)
        } catch {
            setCopyLabel("Copy failed")
        }
    }

    const handleNameUpdate = (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        setNameError(null)
        const formData = new FormData(event.currentTarget)
        const playerName = String(formData.get("Name") ?? "").trim()
        if (playerName.length < 3) {
            setNameError("Name must be at least 3 characters.")
            return
        }
        const socket = socketRef.current
        if (!socket || socket.readyState !== WebSocket.OPEN) {
            setNameError("You are not connected to the lobby.")
            return
        }
        socket.send(JSON.stringify({
            type: "update_name",
            payload: { player_name: playerName },
        }))
        event.currentTarget.reset()
    }

    const handleLeave = async () => {
        leavingRef.current = true
        const socket = socketRef.current
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "leave_lobby", payload: {} }))
        } else {
            try {
                await apiRequest<null>("/api/leave_game", { method: "POST" })
            } catch {
                // Membership may already be gone; still return home.
            }
        }
        navigate("/")
    }

    if (!gameId || (status === "error" && !lobby)) {
        return (
            <>
                <h1>MathBlitz</h1>
                <p role="alert">{!gameId ? "Lobby code is missing." : (errorMessage || "Unable to open this lobby.")}</p>
                <Link to="/">Back to home</Link>
            </>
        )
    }

    return (
        <>
            <h1>MathBlitz</h1>
            <p>Lobby code: <strong>{gameId}</strong></p>
            <Button name={copyLabel} onClick={() => { void handleCopyCode() }} />
            <p>Connection: {statusLabel}</p>
            {isHost && <p>You are the host.</p>}
            {errorMessage && lobby && <p role="alert">{errorMessage}</p>}
            {status !== "connected" && lobby && (
                <p role="status">Trying to restore the live lobby connection.</p>
            )}

            <h2>Players</h2>
            {lobby ? (
                <ul>
                    {lobby.players.map((player) => (
                        <li key={player.player_id}>
                            {player.name || "Unnamed player"}
                            {player.player_id === lobby.you.player_id ? " (you)" : ""}
                            {player.is_host ? " — host" : ""}
                            {player.connected ? "" : " — reconnecting"}
                        </li>
                    ))}
                </ul>
            ) : (
                <p>Loading lobby…</p>
            )}

            <form onSubmit={handleNameUpdate}>
                <TextInput fieldLabel={"Name"} />
                <Button name={"Update name"} type={"submit"} />
            </form>
            {nameError && <p role="alert">{nameError}</p>}

            <Button name={"Leave lobby"} onClick={() => { void handleLeave() }} />
            <p>
                <Link to="/">Back to home</Link>
            </p>
        </>
    )
}
