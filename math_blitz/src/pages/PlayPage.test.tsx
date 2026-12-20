import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { LobbyEvent, LobbyState, Question } from "../util_functions/lobby_protocol.ts"
import PlayPage from "./PlayPage.tsx"

const socket = vi.hoisted(() => {
  return {
    status: "connected",
    lobby: null as LobbyState | null,
    onEvent: undefined as ((event: LobbyEvent) => void) | undefined,
    sendEvent: vi.fn(() => true),
    listeners: new Set<() => void>(),
  }
})

vi.mock("../util_functions/use_lobby_socket.ts", async () => {
  const React = await import("react")
  return {
    useLobbySocket: (
      _gameId: string | undefined,
      _onLeftLobby: () => void,
      onEvent?: (event: LobbyEvent) => void,
    ) => {
      socket.onEvent = onEvent
      const [, setTick] = React.useState(0)
      React.useEffect(() => {
        const listener = () => setTick((value) => value + 1)
        socket.listeners.add(listener)
        return () => {
          socket.listeners.delete(listener)
        }
      }, [])
      return {
        lobby: socket.lobby,
        status: socket.status,
        errorMessage: null,
        sendEvent: socket.sendEvent,
        markLeaving: vi.fn(),
      }
    },
  }
})

function questionFixture(questionId: string, round: number, prompt: string): Question {
  return {
    question_id: questionId,
    round,
    prompt,
    operands: [2, 3],
    operators: ["+"],
  }
}

function lobbyFixture(question: Question | null): LobbyState {
  return {
    game_id: "ABCD",
    host_player_id: "p1",
    you: {
      player_id: "p1",
      name: "Ada",
      is_host: true,
      connected: true,
      score: 0,
    },
    players: [
      {
        player_id: "p1",
        name: "Ada",
        is_host: true,
        connected: true,
        score: 0,
      },
    ],
    status: "IN_PROGRESS",
    win_mode: "target_score",
    target_score: 15,
    time_limit_seconds: 60,
    difficulty: "easy",
    operators: ["+", "-"],
    current_round: question?.round ?? 0,
    countdown_seconds: 0,
    ends_at: null,
    remaining_seconds: 0,
    question,
    scores: [{ player_id: "p1", name: "Ada", score: 0 }],
    leaderboard: [],
    last_winner_player_id: null,
    finish_reason: null,
  }
}

function notifyLobby() {
  socket.listeners.forEach((listener) => listener())
}

function emit(event: LobbyEvent) {
  act(() => {
    socket.onEvent?.(event)
    if (!socket.lobby) {
      return
    }
    if (event.type === "question") {
      const {
        scores,
        status,
        win_mode,
        target_score,
        time_limit_seconds,
        ends_at,
        remaining_seconds,
        ...question
      } = event.payload
      socket.lobby = {
        ...socket.lobby,
        status,
        question,
        current_round: question.round,
        scores,
        win_mode,
        target_score,
        time_limit_seconds,
        ends_at,
        remaining_seconds,
      }
    }
    if (event.type === "scores_updated") {
      socket.lobby = { ...socket.lobby, scores: event.payload.scores }
    }
    if (event.type === "round_won") {
      socket.lobby = {
        ...socket.lobby,
        question: socket.lobby.question?.question_id === event.payload.question_id ? null : socket.lobby.question,
        scores: event.payload.scores,
        last_winner_player_id: event.payload.winner_player_id,
      }
    }
    if (event.type === "lobby_state") {
      socket.lobby = event.payload
    }
    notifyLobby()
  })
}

function renderPlayPage() {
  return render(
    <MemoryRouter initialEntries={["/ABCD/play"]}>
      <Routes>
        <Route path="/:gameId/play" element={<PlayPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

function answerInput() {
  return screen.getByLabelText("Answer")
}

describe("PlayPage answer submission", () => {
  beforeEach(() => {
    socket.status = "connected"
    socket.sendEvent.mockClear()
    socket.sendEvent.mockReturnValue(true)
    socket.lobby = lobbyFixture(questionFixture("q1", 1, "2 + 3"))
    socket.onEvent = undefined
    socket.listeners.clear()
  })

  afterEach(() => {
    cleanup()
  })

  it("keeps the timed question and draft when another player scores", () => {
    socket.lobby = { ...lobbyFixture(questionFixture("q1", 1, "2 + 3")), win_mode: "timer" }
    renderPlayPage()
    fireEvent.change(answerInput(), { target: { value: "12" } })
    emit({
      type: "scores_updated",
      payload: {
        player_id: "p2", penalty: 0,
        scores: [{ player_id: "p2", name: "Bea", score: 1 }],
      },
    })
    expect(screen.getByText("Bea")).toBeVisible()
    expect(screen.getByText("2 + 3")).toBeVisible()
    expect(answerInput()).toHaveValue("12")
    expect(answerInput()).toHaveFocus()
  })

  it("releases a pending submission when reconnecting to the same question", () => {
    renderPlayPage()
    fireEvent.change(answerInput(), { target: { value: "4" } })
    fireEvent.submit(answerInput().closest("form")!)
    expect(screen.getByText("Submit")).toBeDisabled()
    socket.status = "disconnected"
    act(notifyLobby)
    expect(screen.getByText("Submit")).toBeDisabled()
    socket.status = "connected"
    emit({ type: "lobby_state", payload: lobbyFixture(questionFixture("q1", 1, "2 + 3")) })
    expect(screen.getByText("Submit")).toBeEnabled()
    expect(socket.sendEvent).toHaveBeenCalledTimes(1)
  })

  it("shows the server's exact expression for percent and remainder", () => {
    socket.lobby = lobbyFixture({
      ...questionFixture("q1", 1, "(25% of 40) mod 3"),
      operands: [25, 40, 3],
      operators: ["percent", "mod"],
    })
    renderPlayPage()
    expect(screen.getByText("(25% of 40) mod 3")).toBeVisible()
  })

  it("treats empty Enter/submit as a silent no-op", () => {
    renderPlayPage()
    const form = answerInput().closest("form")
    expect(form).not.toBeNull()

    fireEvent.submit(form!)

    expect(socket.sendEvent).not.toHaveBeenCalled()
    expect(screen.queryByText("Enter a whole number.")).not.toBeInTheDocument()
  })

  it("shows whole-number feedback only when the input is non-empty and invalid", () => {
    renderPlayPage()
    fireEvent.change(answerInput(), { target: { value: "abc" } })
    fireEvent.submit(answerInput().closest("form")!)

    expect(socket.sendEvent).not.toHaveBeenCalled()
    expect(screen.getByText("Enter a whole number.")).toBeInTheDocument()
  })

  it("ignores stale answer_feedback for a previous question_id", async () => {
    renderPlayPage()
    fireEvent.change(answerInput(), { target: { value: "4" } })
    fireEvent.submit(answerInput().closest("form")!)
    expect(socket.sendEvent).toHaveBeenCalledWith("submit_answer", { question_id: "q1", answer: 4 })

    emit({
      type: "round_won",
      payload: {
        question_id: "q1",
        round: 1,
        winner_player_id: "p2",
        winner_name: "Bea",
        scores: [{ player_id: "p1", name: "Ada", score: 0 }],
      },
    })
    emit({
      type: "question",
      payload: {
        ...questionFixture("q2", 2, "4 + 5"),
        scores: [{ player_id: "p1", name: "Ada", score: 0 }],
        status: "IN_PROGRESS",
        win_mode: "target_score",
        target_score: 15,
        time_limit_seconds: 60,
        ends_at: null,
        remaining_seconds: 0,
      },
    })

    expect(answerInput()).toHaveValue("")
    await waitFor(() => {
      expect(answerInput()).not.toBeDisabled()
    })
    fireEvent.change(answerInput(), { target: { value: "9" } })

    emit({
      type: "answer_feedback",
      payload: {
        question_id: "q1",
        correct: false,
        ignored: true,
        message: "That question is no longer active.",
      },
    })

    expect(screen.queryByText("That question is no longer active.")).not.toBeInTheDocument()
    expect(answerInput()).toHaveValue("9")
  })

  it("clears answer and feedback on question transition and enforces the grace lock", async () => {
    renderPlayPage()

    fireEvent.change(answerInput(), { target: { value: "12" } })
    fireEvent.submit(answerInput().closest("form")!)
    emit({
      type: "answer_feedback",
      payload: {
        question_id: "q1",
        correct: false,
        penalty: 0,
        score: 0,
        message: "Incorrect. Try again.",
      },
    })
    expect(screen.getByText("Incorrect. Try again.")).toBeInTheDocument()
    expect(answerInput()).toHaveValue("12")

    emit({
      type: "round_won",
      payload: {
        question_id: "q1",
        round: 1,
        winner_player_id: "p2",
        winner_name: "Bea",
        scores: [{ player_id: "p1", name: "Ada", score: 0 }],
      },
    })
    emit({
      type: "question",
      payload: {
        ...questionFixture("q2", 2, "8 + 1"),
        scores: [{ player_id: "p1", name: "Ada", score: 0 }],
        status: "IN_PROGRESS",
        win_mode: "target_score",
        target_score: 15,
        time_limit_seconds: 60,
        ends_at: null,
        remaining_seconds: 0,
      },
    })

    expect(answerInput()).toHaveValue("")
    expect(screen.queryByText("Incorrect. Try again.")).not.toBeInTheDocument()
    expect(answerInput()).toBeDisabled()

    fireEvent.change(answerInput(), { target: { value: "7" } })
    fireEvent.submit(answerInput().closest("form")!)
    expect(answerInput()).toHaveValue("")
    expect(socket.sendEvent).toHaveBeenCalledTimes(1)

    await waitFor(() => {
      expect(answerInput()).not.toBeDisabled()
    })

    expect(answerInput()).toHaveFocus()
    fireEvent.change(answerInput(), { target: { value: "9" } })
    expect(answerInput()).toHaveValue("9")
    fireEvent.submit(answerInput().closest("form")!)
    expect(socket.sendEvent).toHaveBeenLastCalledWith("submit_answer", { question_id: "q2", answer: 9 })
  })

  it("clears the input when lobby_state syncs a new question_id", async () => {
    renderPlayPage()
    fireEvent.change(answerInput(), { target: { value: "5" } })
    expect(answerInput()).toHaveValue("5")

    emit({
      type: "lobby_state",
      payload: lobbyFixture(questionFixture("q2", 2, "1 + 1")),
    })

    expect(answerInput()).toHaveValue("")
    expect(answerInput()).toBeDisabled()
    await waitFor(() => {
      expect(answerInput()).not.toBeDisabled()
    })
    expect(answerInput()).toHaveFocus()
  })
})
