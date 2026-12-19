import { useEffect, useMemo, useState } from "react"
import type { FormEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"
import Button from "./components/Button"
import TextInput from "./components/TextInput"
import { apiRequest } from "./util_functions/api.ts"
import { formatWinCondition, isActiveMatch, type Difficulty, type WinMode } from "./util_functions/lobby_protocol.ts"
import { useLobbySocket } from "./util_functions/use_lobby_socket.ts"

export default function Lobby() {
    const { gameId } = useParams()
    const navigate = useNavigate()
    const [copyLabel, setCopyLabel] = useState("Copy code")
    const [nameError, setNameError] = useState<string | null>(null)

    const {
        lobby,
        status,
        errorMessage,
        sendEvent,
        markLeaving,
    } = useLobbySocket(gameId, () => navigate("/"))

    const you = lobby?.you ?? null
    const isHost = Boolean(you?.is_host)
    const winMode = (lobby?.win_mode ?? "target_score") as WinMode
    const targetScore = lobby?.target_score ?? 15
    const timeLimitSeconds = lobby?.time_limit_seconds ?? 60
    const difficulty = (lobby?.difficulty ?? "medium") as Difficulty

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
        if (gameId && lobby && isActiveMatch(lobby.status)) {
            navigate(`/${gameId}/play`)
        }
    }, [gameId, lobby, navigate])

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
        if (!sendEvent("update_name", { player_name: playerName })) {
            setNameError("You are not connected to the lobby.")
            return
        }
        event.currentTarget.reset()
    }

    const updateSettings = (payload: Record<string, unknown>) => {
        sendEvent("update_settings", payload)
    }

    const handleStartMatch = () => {
        if (!lobby || lobby.players.length < 1) {
            return
        }
        sendEvent("start_match", {
            win_mode: lobby.win_mode,
            target_score: lobby.target_score,
            time_limit_seconds: lobby.time_limit_seconds,
            difficulty: lobby.difficulty,
        })
    }

    const handleLeave = async () => {
        markLeaving()
        if (!sendEvent("leave_lobby")) {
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

            {lobby && (
                <p>
                    {formatWinCondition(lobby)}
                    {" · "}
                    Difficulty: {lobby.difficulty}
                </p>
            )}

            {isHost ? (
                <div>
                    <h2>Match settings</h2>
                    <label className="m-2" htmlFor="win_mode">Win mode</label>
                    <select
                        id="win_mode"
                        className="p-1 border border-black"
                        value={winMode}
                        onChange={(event) => updateSettings({ win_mode: event.target.value })}
                    >
                        <option value="target_score">Target score</option>
                        <option value="timer">Timer</option>
                    </select>
                    {winMode === "target_score" ? (
                        <>
                            <label className="m-2" htmlFor="target_score">Target score</label>
                            <select
                                id="target_score"
                                className="p-1 border border-black"
                                value={targetScore}
                                onChange={(event) => updateSettings({ target_score: Number(event.target.value) })}
                            >
                                <option value={15}>15 points</option>
                                <option value={30}>30 points</option>
                            </select>
                        </>
                    ) : (
                        <>
                            <label className="m-2" htmlFor="time_limit_seconds">Time limit</label>
                            <select
                                id="time_limit_seconds"
                                className="p-1 border border-black"
                                value={timeLimitSeconds}
                                onChange={(event) => updateSettings({ time_limit_seconds: Number(event.target.value) })}
                            >
                                <option value={60}>60 seconds</option>
                                <option value={120}>120 seconds</option>
                            </select>
                        </>
                    )}
                    <label className="m-2" htmlFor="difficulty">Difficulty</label>
                    <select
                        id="difficulty"
                        className="p-1 border border-black"
                        value={difficulty}
                        onChange={(event) => updateSettings({ difficulty: event.target.value })}
                    >
                        <option value="easy">Easy</option>
                        <option value="medium">Medium</option>
                        <option value="hard">Hard</option>
                    </select>
                    <div>
                        <Button
                            name={"Start Match"}
                            onClick={handleStartMatch}
                            disabled={!lobby || lobby.players.length < 1 || status !== "connected"}
                        />
                    </div>
                    <p>Solo play is allowed. One or more players can start.</p>
                </div>
            ) : (
                lobby && <p role="status">Waiting for the host to start the match.</p>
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
