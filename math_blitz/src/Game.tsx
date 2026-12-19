import { useEffect, useMemo, useRef, useState } from "react"
import type { FormEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"
import Button from "./components/Button"
import { apiRequest } from "./util_functions/api.ts"
import { useLobbySocket } from "./util_functions/use_lobby_socket.ts"

export default function Game() {
    const { gameId } = useParams()
    const navigate = useNavigate()
    const inputRef = useRef<HTMLInputElement | null>(null)
    const [answer, setAnswer] = useState("")
    const [feedback, setFeedback] = useState<string | null>(null)
    const [roundBanner, setRoundBanner] = useState<string | null>(null)
    const [countdownLeft, setCountdownLeft] = useState<number | null>(null)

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

            {lobby && (
                <>
                    <p>
                        Round {lobby.status === "COUNTDOWN" ? 0 : lobby.current_round} / {lobby.round_count}
                        {" · "}
                        Difficulty: {lobby.difficulty}
                    </p>
                    <h2>Scores</h2>
                    <ul>
                        {lobby.scores.map((entry) => (
                            <li key={entry.player_id}>
                                {entry.name || "Unnamed player"}
                                {entry.player_id === lobby.you.player_id ? " (you)" : ""}
                                {": "}
                                {entry.score}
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
                    <ol>
                        {[...lobby.scores]
                            .sort((left, right) => right.score - left.score)
                            .map((entry) => (
                                <li key={entry.player_id}>
                                    {entry.name || "Unnamed player"}: {entry.score}
                                </li>
                            ))}
                    </ol>
                    {isHost ? (
                        <>
                            <Button name={"Play again"} onClick={() => sendEvent("play_again", {
                                round_count: lobby.round_count,
                                difficulty: lobby.difficulty,
                            })} />
                            <Button name={"Return to lobby"} onClick={() => sendEvent("return_to_lobby")} />
                        </>
                    ) : (
                        <p role="status">Waiting for the host to play again or return to the lobby.</p>
                    )}
                </div>
            )}

            <Button name={"Leave lobby"} onClick={() => { void handleLeave() }} />
            <p>
                <Link to={gameId ? `/${gameId}` : "/"}>Back to lobby</Link>
            </p>
        </>
    )
}
