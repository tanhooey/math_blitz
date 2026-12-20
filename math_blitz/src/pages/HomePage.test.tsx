import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { afterEach, expect, it, vi } from "vitest"
import { apiRequest } from "../util_functions/api.ts"
import HomePage from "./HomePage.tsx"

vi.mock("../util_functions/api.ts", () => ({ apiRequest: vi.fn() }))
const request = vi.mocked(apiRequest)
const guest = { enabled: true, username: null, stats: null, history: [], rankings: [] }

afterEach(() => {
  cleanup()
  request.mockReset()
})

function renderHome() {
  render(<MemoryRouter><HomePage /></MemoryRouter>)
}

it("keeps guest play available with account storage disabled", async () => {
  request.mockResolvedValueOnce({ enabled: false })
  renderHome()
  await waitFor(() => expect(request).toHaveBeenCalled())
  expect(screen.queryByText("Sign in")).not.toBeInTheDocument()
  fireEvent.click(screen.getByText("Join lobby"))
  expect(screen.getByLabelText("Lobby code")).toBeEnabled()
})

it.each(["register", "login"])("shows stats, history, rankings and logout after %s", async (action) => {
  request.mockResolvedValueOnce(guest).mockResolvedValueOnce(null).mockResolvedValueOnce({
    enabled: true,
    username: "Ada",
    stats: { matches: 1, wins: 1, best_score: 15, attempts: 20, correct: 15, fastest_ms: 450 },
    history: [{ match_id: "m1", played_at: "2025-01-01T00:00:00Z", score: 15, rank: 1, difficulty: "easy", win_mode: "target_score" }],
    rankings: [{ username: "Ada", rank: 1, matches: 1, wins: 1 }],
  }).mockResolvedValueOnce(null).mockResolvedValueOnce(guest)
  renderHome()
  fireEvent.click(await screen.findByText("Sign in"))
  if (action === "register") fireEvent.click(screen.getByText("Create an account"))
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "Ada" } })
  fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "test-password" } })
  fireEvent.click(screen.getByText(action === "register" ? "Create account" : "Continue"))
  expect(await screen.findByText("75%")).toBeVisible()
  expect(screen.getByText("#1 · 15 pts")).toBeVisible()
  expect(request).toHaveBeenCalledWith(`/api/account/${action}`, {
    method: "POST",
    headers: { "X-MathBlitz": "1" },
    body: JSON.stringify({ username: "Ada", password: "test-password" }),
  })
  fireEvent.click(screen.getByText("Global rankings"))
  expect(screen.getByText("Ada · you")).toBeVisible()
  fireEvent.click(screen.getByText("Ada · Stats"))
  fireEvent.click(screen.getByText("Sign out"))
  expect(await screen.findByText("Sign in")).toBeVisible()
  expect(request).toHaveBeenCalledWith("/api/account/logout", expect.objectContaining({ method: "POST" }))
})

it("opens a shared invite with a case-sensitive code and waits for the player", async () => {
  request.mockResolvedValueOnce({ game_id: "aZ93" })
  render(<MemoryRouter initialEntries={["/?game=aZ93"]}><HomePage /></MemoryRouter>)
  expect(screen.getByLabelText("Lobby code")).toHaveValue("aZ93")
  expect(request).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } })
  fireEvent.click(screen.getByText("Join"))
  await waitFor(() => expect(request).toHaveBeenCalledWith("/api/join_game", {
    method: "POST",
    body: JSON.stringify({ player_name: "Ada", game_id: "aZ93" }),
  }))
})

it("allows a custom mix of operators and protects the last selection", async () => {
  request.mockResolvedValueOnce({ enabled: false }).mockResolvedValueOnce({ game_id: "aZ93" })
  renderHome()
  fireEvent.click(screen.getByText("Create lobby"))
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada" } })
  fireEvent.change(screen.getByLabelText("Difficulty"), { target: { value: "hard" } })
  for (const name of ["Add", "Subtract", "Multiply"]) {
    fireEvent.click(screen.getByRole("checkbox", { name }))
  }
  expect(screen.getByRole("checkbox", { name: "Divide" })).toBeDisabled()
  for (const name of ["Remainder", "Percent", "Divide"]) {
    fireEvent.click(screen.getByRole("checkbox", { name }))
  }
  fireEvent.click(screen.getByText("Create"))
  await waitFor(() => expect(request).toHaveBeenCalledWith("/api/create_game", {
    method: "POST",
    body: JSON.stringify({
      player_name: "Ada", win_mode: "target_score", target_score: 15,
      time_limit_seconds: 60, difficulty: "hard", operators: ["mod", "percent"],
    }),
  }))
})
