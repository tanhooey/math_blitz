import { useEffect, useRef, useState } from "react"
import type { FormEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"
import AnswerFeedback, { type FeedbackTone } from "../components/AnswerFeedback.tsx"
import Button from "../components/Button.tsx"
import Leaderboard from "../components/Leaderboard.tsx"
import Notice from "../components/Notice.tsx"
import PageShell from "../components/PageShell.tsx"
import QuestionCard from "../components/QuestionCard.tsx"
import Scoreboard from "../components/Scoreboard.tsx"
import TimerDisplay from "../components/TimerDisplay.tsx"
import { apiRequest } from "../util_functions/api.ts"
import { formatWinCondition } from "../util_functions/lobby_protocol.ts"
import {
  isEmptyAnswer,
  isStaleQuestionEvent,
  isWholeNumberAnswer,
  QUESTION_TRANSITION_GRACE_MS,
  trimmedAnswer,
} from "../util_functions/play_answer.ts"
import { useLobbySocket } from "../util_functions/use_lobby_socket.ts"

type FeedbackState = {
  message: string
  tone: FeedbackTone
}

export default function PlayPage() {
  const { gameId } = useParams()
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement | null>(null)
  const activeQuestionIdRef = useRef<string | null>(null)
  const [answer, setAnswer] = useState("")
  const [feedback, setFeedback] = useState<FeedbackState | null>(null)
  const [roundBanner, setRoundBanner] = useState<string | null>(null)
  const [countdownLeft, setCountdownLeft] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [inputLocked, setInputLocked] = useState(false)
  const [seenQuestionId, setSeenQuestionId] = useState<string | null>(null)
  const [hadActiveQuestion, setHadActiveQuestion] = useState(false)

  const {
    lobby,
    status,
    errorMessage,
    sendEvent,
    markLeaving,
  } = useLobbySocket(gameId, () => navigate("/"), (event) => {
    if (event.type === "lobby_state") {
      activeQuestionIdRef.current = event.payload.question?.question_id ?? null
      setCountdownLeft(event.payload.countdown_seconds)
      setRoundBanner(null)
    }
    if (event.type === "answer_feedback") {
      if (isStaleQuestionEvent(event.payload.question_id, activeQuestionIdRef.current)) {
        return
      }
      setSubmitting(false)
      if (event.payload.ignored) {
        setFeedback({ message: event.payload.message, tone: "muted" })
      } else if (event.payload.correct) {
        setFeedback({ message: "Correct.", tone: "won" })
      } else if ((event.payload.penalty ?? 0) > 0) {
        const penalty = event.payload.penalty ?? 1
        const scoreText = event.payload.score !== undefined ? ` Score: ${event.payload.score}.` : ""
        setFeedback({
          message: `Incorrect. -${penalty} point.${scoreText}`,
          tone: "penalty",
        })
      } else {
        setFeedback({ message: "Incorrect. Try again.", tone: "wrong" })
      }
      if (!event.payload.correct) {
        inputRef.current?.focus()
        inputRef.current?.select()
      }
    }
    if (event.type === "round_won") {
      activeQuestionIdRef.current = null
      setRoundBanner(`${event.payload.winner_name || "A player"} scored.`)
      setFeedback(null)
      setAnswer("")
      setSubmitting(false)
    }
    if (event.type === "question") {
      activeQuestionIdRef.current = event.payload.question_id
      setAnswer("")
      setFeedback(null)
      setRoundBanner(null)
      setSubmitting(false)
    }
    if (event.type === "match_countdown") {
      activeQuestionIdRef.current = null
      setHadActiveQuestion(false)
      setCountdownLeft(event.payload.seconds)
      setRoundBanner(null)
      setFeedback(null)
      setAnswer("")
      setSubmitting(false)
    }
    if (event.type === "match_finished") {
      activeQuestionIdRef.current = null
      setRoundBanner(null)
      setFeedback(null)
      setAnswer("")
      setSubmitting(false)
    }
  })

  const isHost = Boolean(lobby?.you.is_host)
  const question = lobby?.question ?? null
  const activeQuestionId = question?.question_id ?? null
  const leaderboard = lobby?.leaderboard ?? []

  // Feedback may have been lost when the socket closed, even on the same question.
  if (submitting && status !== "connected") {
    setSubmitting(false)
  }

  if (activeQuestionId !== seenQuestionId) {
    const shouldLock = Boolean(activeQuestionId && (seenQuestionId !== null || hadActiveQuestion))
    setSeenQuestionId(activeQuestionId)
    setAnswer("")
    setFeedback(null)
    setSubmitting(false)
    setInputLocked(shouldLock)
    if (activeQuestionId) {
      setHadActiveQuestion(true)
    }
  }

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
    activeQuestionIdRef.current = activeQuestionId
    if (activeQuestionId) {
      inputRef.current?.focus()
    }
  }, [activeQuestionId])

  useEffect(() => {
    if (!inputLocked) {
      if (activeQuestionId) {
        inputRef.current?.focus()
      }
      return
    }

    const timer = window.setTimeout(() => {
      setInputLocked(false)
      setAnswer("")
    }, QUESTION_TRANSITION_GRACE_MS)
    return () => window.clearTimeout(timer)
  }, [activeQuestionId, inputLocked])

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (status !== "connected" || !question || submitting || inputLocked) {
      return
    }
    const trimmed = trimmedAnswer(answer)
    if (isEmptyAnswer(trimmed)) {
      return
    }
    if (!isWholeNumberAnswer(trimmed)) {
      setFeedback({ message: "Enter a whole number.", tone: "muted" })
      inputRef.current?.focus()
      return
    }
    setSubmitting(true)
    if (!sendEvent("submit_answer", { question_id: question.question_id, answer: Number(trimmed) })) {
      setSubmitting(false)
      setFeedback({ message: "You are not connected to the match.", tone: "muted" })
    }
  }

  const handleAnswerChange = (value: string) => {
    if (inputLocked) {
      return
    }
    setAnswer(value)
  }

  const handleLeave = async () => {
    if (leaving) {
      return
    }
    setLeaving(true)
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

  const handlePlayAgain = () => {
    if (!lobby) {
      return
    }
    sendEvent("play_again", {
      win_mode: lobby.win_mode,
      target_score: lobby.target_score,
      time_limit_seconds: lobby.time_limit_seconds,
      difficulty: lobby.difficulty,
      operators: lobby.operators,
    })
  }

  const handleReturnToLobby = () => {
    sendEvent("return_to_lobby")
  }

  if (!gameId || (status === "error" && !lobby)) {
    return (
      <PageShell>
        <h1>Match unavailable</h1>
        <Notice tone="error">{!gameId ? "Lobby code is missing." : (errorMessage || "Unable to open this match.")}</Notice>
        <Link className="text-sm text-zinc-300 underline-offset-4 hover:underline" to="/">Return to home</Link>
      </PageShell>
    )
  }

  const finished = lobby?.status === "FINISHED"

  return (
    <PageShell status={status} subtitle={gameId ? `Lobby ${gameId}` : undefined} wide>
      {errorMessage && lobby ? <Notice tone="error">{errorMessage}</Notice> : null}

      {lobby && !finished ? (
        <>
          <div className="flex flex-col gap-2">
            <h1>{lobby.status === "COUNTDOWN" ? "Get ready" : "Match in progress"}</h1>
            <p className="text-sm text-zinc-400">
              {formatWinCondition(lobby)}
              {" · "}
              {lobby.difficulty}
            </p>
          </div>

          {lobby.win_mode === "timer" && lobby.status === "IN_PROGRESS" ? (
            <TimerDisplay
              endsAt={lobby.ends_at}
              remainingSeconds={lobby.remaining_seconds}
              totalSeconds={lobby.time_limit_seconds}
            />
          ) : null}

          {lobby.win_mode === "target_score" ? (
            <p className="text-sm text-zinc-400">
              Race to {lobby.target_score}. Your score:{" "}
              <span className="tabular-nums text-zinc-200">{lobby.you.score}</span>
            </p>
          ) : null}

          <Scoreboard
            scores={lobby.scores}
            youId={lobby.you.player_id}
            targetScore={lobby.win_mode === "target_score" ? lobby.target_score : undefined}
          />
        </>
      ) : null}

      {roundBanner && !finished ? <AnswerFeedback message={roundBanner} tone="won" /> : null}

      {lobby?.status === "COUNTDOWN" ? (
        <section className="rounded-md border border-zinc-800 px-4 py-6">
          <p className="text-sm text-zinc-400" role="status">
            Match starts in{" "}
            <span className="tabular-nums text-zinc-100">{countdownLeft ?? lobby.countdown_seconds}</span>
          </p>
        </section>
      ) : null}

      {lobby?.status === "IN_PROGRESS" && question ? (
        <QuestionCard
          round={question.round}
          prompt={question.prompt}
          answer={answer}
          inputRef={inputRef}
          submitDisabled={submitting || inputLocked || status !== "connected"}
          inputDisabled={inputLocked}
          onAnswerChange={handleAnswerChange}
          onSubmit={handleSubmit}
        />
      ) : null}

      {lobby?.status === "IN_PROGRESS" && !question ? (
        <Notice>Waiting for the next question...</Notice>
      ) : null}

      {feedback && !finished ? <AnswerFeedback message={feedback.message} tone={feedback.tone} /> : null}

      {lobby?.status === "FINISHED" ? (
        <section className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <h1>Match finished</h1>
            <p className="text-sm text-zinc-400">
              {lobby.finish_reason === "time_up"
                ? "Time is up. Highest score wins."
                : `A player reached ${lobby.target_score} points.`}
            </p>
          </div>
          <Leaderboard entries={leaderboard} youId={lobby.you.player_id} />
          {isHost ? (
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button disabled={status !== "connected"} onClick={handlePlayAgain}>
                Play again
              </Button>
              <Button
                variant="secondary"
                disabled={status !== "connected"}
                onClick={handleReturnToLobby}
              >
                Return to lobby
              </Button>
            </div>
          ) : (
            <Notice>Waiting for the host to play again or return to the lobby.</Notice>
          )}
          <Button variant="secondary" disabled={leaving} onClick={() => { void handleLeave() }}>
            Return to home
          </Button>
        </section>
      ) : (
        <Button variant="destructive" disabled={leaving} onClick={() => { void handleLeave() }}>
          {leaving ? "Leaving..." : "Leave"}
        </Button>
      )}
    </PageShell>
  )
}
