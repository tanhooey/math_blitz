import { useState } from "react"
import type { FormEvent } from "react"
import { useNavigate, useSearchParams } from "react-router"
import AccountPanel from "../components/AccountPanel.tsx"
import Button from "../components/Button.tsx"
import MatchSettingsPicker, {
  type MatchSettingsValue,
} from "../components/MatchSettingsPicker.tsx"
import Notice from "../components/Notice.tsx"
import PageShell from "../components/PageShell.tsx"
import TextField from "../components/TextField.tsx"
import { apiRequest } from "../util_functions/api.ts"
import { defaultOperators } from "../util_functions/lobby_protocol.ts"

type HomeView = "home" | "create" | "join"

type GameIdData = {
  game_id: string
}

const defaultSettings: MatchSettingsValue = {
  win_mode: "target_score",
  target_score: 15,
  time_limit_seconds: 60,
  difficulty: "medium",
  operators: defaultOperators,
}

export default function HomePage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const invite = params.get("game")?.trim() ?? ""
  const [view, setView] = useState<HomeView>(invite ? "join" : "home")
  const [playerName, setPlayerName] = useState("")
  const [lobbyCode, setLobbyCode] = useState(invite)
  const [settings, setSettings] = useState<MatchSettingsValue>(defaultSettings)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  const resetForm = (nextView: HomeView) => {
    setView(nextView)
    setErrorMessage(null)
  }

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setErrorMessage(null)
    setPending(true)
    try {
      const data = await apiRequest<GameIdData>("/api/create_game", {
        method: "POST",
        body: JSON.stringify({
          player_name: playerName.trim(),
          ...settings,
        }),
      })
      navigate(`/${data.game_id}`)
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to create the game.")
      setPending(false)
    }
  }

  const handleJoin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setErrorMessage(null)
    setPending(true)
    try {
      const data = await apiRequest<GameIdData>("/api/join_game", {
        method: "POST",
        body: JSON.stringify({
          player_name: playerName.trim(),
          game_id: lobbyCode.trim(),
        }),
      })
      navigate(`/${data.game_id}`)
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to join the game.")
      setPending(false)
    }
  }

  if (view === "home") {
    return (
      <PageShell showNumbers>
        <div className="flex flex-col gap-3">
          <h1>Play a match</h1>
          <p className="text-sm text-zinc-400">Create a lobby or join one with a short code.</p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button className="sm:flex-1" onClick={() => resetForm("create")}>Create lobby</Button>
          <Button className="sm:flex-1" variant="secondary" onClick={() => resetForm("join")}>Join lobby</Button>
        </div>
        <AccountPanel />
      </PageShell>
    )
  }

  if (view === "create") {
    return (
      <PageShell showNumbers>
        <div className="flex flex-col gap-2">
          <h1>Create lobby</h1>
          <p className="text-sm text-zinc-400">Choose the match settings before you start.</p>
        </div>
        {errorMessage ? <Notice tone="error">{errorMessage}</Notice> : null}
        <form className="flex flex-col gap-4" onSubmit={(event) => { void handleCreate(event) }}>
          <TextField
            id="create-name"
            label="Name"
            value={playerName}
            minLength={3}
            required
            autoComplete="nickname"
            disabled={pending}
            onChange={(event) => setPlayerName(event.target.value)}
          />
          <MatchSettingsPicker
            idPrefix="create"
            value={settings}
            onChange={setSettings}
            disabled={pending}
          />
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button variant="secondary" disabled={pending} onClick={() => resetForm("home")}>Back</Button>
            <Button type="submit" disabled={pending}>{pending ? "Creating..." : "Create"}</Button>
          </div>
        </form>
      </PageShell>
    )
  }

  return (
    <PageShell showNumbers>
      <div className="flex flex-col gap-2">
        <h1>Join lobby</h1>
        <p className="text-sm text-zinc-400">Enter your name and the lobby code.</p>
      </div>
      {errorMessage ? <Notice tone="error">{errorMessage}</Notice> : null}
      <form className="flex flex-col gap-4" onSubmit={(event) => { void handleJoin(event) }}>
        <TextField
          id="join-name"
          label="Name"
          value={playerName}
          minLength={3}
          required
          autoComplete="nickname"
          disabled={pending}
          onChange={(event) => setPlayerName(event.target.value)}
        />
        <TextField
          id="join-code"
          autoCapitalize="none"
          spellCheck={false}
          label="Lobby code"
          value={lobbyCode}
          required
          autoComplete="off"
          disabled={pending}
          onChange={(event) => setLobbyCode(event.target.value)}
        />
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" disabled={pending} onClick={() => resetForm("home")}>Back</Button>
          <Button type="submit" disabled={pending}>{pending ? "Joining..." : "Join"}</Button>
        </div>
      </form>
    </PageShell>
  )
}
