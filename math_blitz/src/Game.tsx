import { useEffect, useMemo, useRef, useState } from "react"
import type { FormEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"
import Button from "./components/Button"
import { apiRequest } from "./util_functions/api.ts"
import {
    formatAccuracy,
    formatFastest,
    formatWinCondition,
    remainingFromDeadline,
} from "./util_functions/lobby_protocol.ts"
import { useLobbySocket } from "./util_functions/use_lobby_socket.ts"

export default function Game() {
    const { gameId } = useParams()
    const navigate = useNavigate()
    const inputRef = useRef<HTMLInputElement | null>(null)
    const [answer, setAnswer] = useState("")
    const [feedback, setFeedback] = useState<string | null>(null)
    const [roundBanner, setRoundBanner] = useState<string | null>(null)
    const [countdownLeft, setCountdownLeft] = useState<number | null>(null)
    const [timerTick, setTimerTick] = useState(0)

    const {
        lobby,
        status,
        errorMessage,
        sendEvent,
        markLeaving,
    } = useLobbySocket(gameId, () => navigate("/"), (event) => {
        if (event.type === "answer_feedback") {
            setFeedback(event.payload.message)
            if (!event.payload.correct) {
                inputRef.current?.focus()
                inputRef.current?.select()
            }
        }
        if (event.type === "round_won") {
            setRoundBanner(`${event.payload.winner_name || "A player"} scored!`)
            setFeedback(null)
            setAnswer("")
        }
        if (event.type === "question") {
            setAnswer("")
            setFeedback(null)
            setRoundBanner(null)
        }
        if (event.type === "match_countdown") {
            setCountdownLeft(event.payload.seconds)
            setRoundBanner(null)
            setFeedback(null)
            setAnswer("")
        }
        if (event.type === "match_finished") {
            setRoundBanner(null)
            setAnswer("")
        }
    })

    const isHost = Boolean(lobby?.you.is_host)
    const question = lobby?.question ?? null
    const leaderboard = lobby?.leaderboard ?? []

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
        if (gameId && lobby?.status === "WAITING") {
            navigate(`/${gameId}`)
        }
    }, [gameId, lobby, navigate])

    useEffect(() => {
        if (lobby?.status !== "COUNTDOWN") {
            return
        }
        const timer = window.setInterval(() => {
            setCountdownLeft((current) => {
                const base = current ?? lobby.countdown_seconds
                return Math.max(0, base - 1)
            })
        }, 1000)
        return () => window.clearInterval(timer)
    }, [lobby?.status, lobby?.countdown_seconds])

    useEffect(() => {
        if (lobby?.status !== "IN_PROGRESS" || lobby.win_mode !== "timer") {
            return
        }
        const timer = window.setInterval(() => {
            setTimerTick((current) => current + 1)
        }, 250)
        return () => window.clearInterval(timer)
    }, [lobby?.status, lobby?.win_mode, lobby?.ends_at, lobby?.remaining_seconds])

    const timerLeft = useMemo(() => {
        if (lobby?.status !== "IN_PROGRESS" || lobby.win_mode !== "timer") {
            return null
        }
        // timerTick forces a fresh Date.now() read even when lobby is unchanged.
        return remainingFromDeadline(lobby.ends_at, lobby.remaining_seconds) + (timerTick - timerTick)
    }, [lobby, timerTick])

    useEffect(() => {
        if (question) {
            inputRef.current?.focus()
        }
    }, [question])

    const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        if (!question) {
            return
        }
        const trimmed = answer.trim()
        if (!trimmed || !/^-?\d+$/.test(trimmed)) {
            setFeedback("Enter a whole number.")
            inputRef.current?.focus()
            return
        }
        if (!sendEvent("submit_answer", { question_id: question.question_id, answer: Number(trimmed) })) {
            setFeedback("You are not connected to the match.")
            return
        }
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
                <p role="alert">{!gameId ? "Lobby code is missing." : (errorMessage || "Unable to open this match.")}</p>
                <Link to="/">Back to home</Link>
            </>
        )
    }

    return (
        <>
            <h1>MathBlitz</h1>
            <p>Lobby code: <strong>{gameId}</strong></p>
            <p>Connection: {statusLabel}</p>
            {errorMessage && lobby && <p role="alert">{errorMessage}</p>}
            {status !== "connected" && lobby && (
                <p role="status">Trying to restore the live match connection.</p>
            )}

            {lobby && lobby.status !== "FINISHED" && (
                <>
                    <p>
                        Question {lobby.status === "COUNTDOWN" ? 0 : lobby.current_round}
                        {" · "}
                        {formatWinCondition(lobby)}
                        {" · "}
                        Difficulty: {lobby.difficulty}
                    </p>
                    {lobby.win_mode === "timer" && lobby.status === "IN_PROGRESS" && (
                        <p role="status">Time left: {timerLeft ?? lobby.remaining_seconds}s</p>
                    )}
                    {lobby.win_mode === "target_score" && (
                        <p>
                            Race to {lobby.target_score} points. Your score: {lobby.you.score}
                        </p>
                    )}
                    <h2>Scores</h2>
                    <ul>
                        {lobby.scores.map((entry) => (
                            <li key={entry.player_id}>
                                {entry.name || "Unnamed player"}
                                {entry.player_id === lobby.you.player_id ? " (you)" : ""}
                                {": "}
                                {entry.score}
                                {lobby.win_mode === "target_score" ? ` / ${lobby.target_score}` : ""}
                            </li>
                        ))}
                    </ul>
                </>
            )}

            {roundBanner && <p role="status">{roundBanner}</p>}

            {lobby?.status === "COUNTDOWN" && (
                <div>
                    <h2>Get ready</h2>
                    <p role="status">Match starts in {countdownLeft ?? lobby.countdown_seconds}…</p>
                </div>
            )}

            {lobby?.status === "IN_PROGRESS" && question && (
                <div>
                    <h2>Question {question.round}</h2>
                    <p className="text-4xl font-bold my-4 break-words px-4">{question.prompt}</p>
                    <form onSubmit={handleSubmit}>
                        <label className="m-2" htmlFor="answer">Answer</label>
                        <input
                            ref={inputRef}
                            id="answer"
                            name="answer"
                            className="p-1 border border-black"
                            type="text"
                            inputMode="numeric"
                            autoComplete="off"
                            autoFocus
                            value={answer}
                            onChange={(event) => setAnswer(event.target.value)}
                        />
                        <Button name={"Submit"} type={"submit"} />
                    </form>
                    {feedback && <p role="status">{feedback}</p>}
                </div>
            )}

            {lobby?.status === "FINISHED" && (
                <div>
                    <h2>Match finished</h2>
                    <p>
                        {lobby.finish_reason === "time_up"
                            ? "Time is up. Highest score wins."
                            : `A player reached ${lobby.target_score} points.`}
                    </p>
                    <table className="mx-auto my-4 border-collapse">
                        <thead>
                            <tr>
                                <th className="border border-black px-3 py-1">Rank</th>
                                <th className="border border-black px-3 py-1">Player</th>
                                <th className="border border-black px-3 py-1">Score</th>
                                <th className="border border-black px-3 py-1">Accuracy</th>
                                <th className="border border-black px-3 py-1">Fastest</th>
                            </tr>
                        </thead>
                        <tbody>
                            {leaderboard.map((entry) => (
                                <tr key={entry.player_id}>
                                    <td className="border border-black px-3 py-1">{entry.rank}</td>
                                    <td className="border border-black px-3 py-1">
                                        {entry.name || "Unnamed player"}
                                        {entry.player_id === lobby.you.player_id ? " (you)" : ""}
                                    </td>
                                    <td className="border border-black px-3 py-1">{entry.score}</td>
                                    <td className="border border-black px-3 py-1">{formatAccuracy(entry.accuracy)}</td>
                                    <td className="border border-black px-3 py-1">{formatFastest(entry.fastest_correct_ms)}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    {isHost ? (
                        <>
                            <Button name={"Play again"} onClick={() => sendEvent("play_again", {
                                win_mode: lobby.win_mode,
                                target_score: lobby.target_score,
                                time_limit_seconds: lobby.time_limit_seconds,
                                difficulty: lobby.difficulty,
                            })} />
                            <Button name={"Return to lobby"} onClick={() => sendEvent("return_to_lobby")} />
                        </>
                    ) : (
                        <p role="status">Waiting for the host to play again or return to the lobby.</p>
                    )}
                    <Button name={"Return to home"} onClick={() => { void handleLeave() }} />
                </div>
            )}

            <Button name={"Leave lobby"} onClick={() => { void handleLeave() }} />
            <p>
                <Link to={gameId ? `/${gameId}` : "/"}>Back to lobby</Link>
            </p>
        </>
    )
}
