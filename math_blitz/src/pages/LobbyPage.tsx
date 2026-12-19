import { useEffect, useState } from "react"
import { Link, useNavigate, useParams } from "react-router"
import Button from "../components/Button.tsx"
import MatchSettingsPicker, {
  type MatchSettingsValue,
} from "../components/MatchSettingsPicker.tsx"
import Notice from "../components/Notice.tsx"
import PageShell from "../components/PageShell.tsx"
import PlayerRoster from "../components/PlayerRoster.tsx"
import { apiRequest } from "../util_functions/api.ts"
import {
  asDifficulty,
  asWinMode,
  formatWinCondition,
  isActiveMatch,
} from "../util_functions/lobby_protocol.ts"
import { useLobbySocket } from "../util_functions/use_lobby_socket.ts"

export default function LobbyPage() {
  const { gameId } = useParams()
  const navigate = useNavigate()
  const [copyLabel, setCopyLabel] = useState("Copy code")
  const [leaving, setLeaving] = useState(false)

  const {
    lobby,
    status,
    errorMessage,
    sendEvent,
    markLeaving,
  } = useLobbySocket(gameId, () => navigate("/"))

  const you = lobby?.you ?? null
  const isHost = Boolean(you?.is_host)
  const settings: MatchSettingsValue | null = lobby
    ? {
        win_mode: asWinMode(lobby.win_mode),
        target_score: lobby.target_score,
        time_limit_seconds: lobby.time_limit_seconds,
        difficulty: asDifficulty(lobby.difficulty),
      }
    : null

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
      setCopyLabel("Copied")
      window.setTimeout(() => setCopyLabel("Copy code"), 1500)
    } catch {
      setCopyLabel("Copy failed")
    }
  }

  const handleRename = (name: string) => {
    if (!sendEvent("update_name", { player_name: name })) {
      return "You are not connected to the lobby."
    }
    return null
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

  if (!gameId || (status === "error" && !lobby)) {
    return (
      <PageShell>
        <h1>Lobby unavailable</h1>
        <Notice tone="error">{!gameId ? "Lobby code is missing." : (errorMessage || "Unable to open this lobby.")}</Notice>
        <Link className="text-sm text-zinc-300 underline-offset-4 hover:underline" to="/">Return to home</Link>
      </PageShell>
    )
  }

  return (
    <PageShell status={status} subtitle={`Lobby ${gameId}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto">Waiting room</h1>
        <Button variant="secondary" onClick={() => { void handleCopyCode() }}>{copyLabel}</Button>
      </div>

      {errorMessage && lobby ? <Notice tone="error">{errorMessage}</Notice> : null}

      {lobby ? (
        <PlayerRoster
          players={lobby.players}
          youId={lobby.you.player_id}
          onRename={handleRename}
          renameDisabled={status !== "connected"}
        />
      ) : (
        <Notice>Loading lobby...</Notice>
      )}

      {lobby && settings ? (
        <section className="flex flex-col gap-3">
          <h2>Match settings</h2>
          {isHost ? (
            <MatchSettingsPicker
              idPrefix="lobby"
              value={settings}
              disabled={status !== "connected"}
              onChange={(next) => {
                sendEvent("update_settings", next)
              }}
            />
          ) : (
            <p className="text-sm text-zinc-400">
              {formatWinCondition(lobby)}
              {" · "}
              {lobby.difficulty}
            </p>
          )}
        </section>
      ) : null}

      {isHost ? (
        <div className="flex flex-col gap-2">
          <Button
            onClick={handleStartMatch}
            disabled={!lobby || lobby.players.length < 1 || status !== "connected"}
          >
            Start match
          </Button>
          <Notice>Solo play is allowed.</Notice>
        </div>
      ) : (
        lobby ? <Notice>Waiting for the host to start the match.</Notice> : null
      )}

      <Button variant="destructive" disabled={leaving} onClick={() => { void handleLeave() }}>
        {leaving ? "Leaving..." : "Leave lobby"}
      </Button>
    </PageShell>
  )
}
