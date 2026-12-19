import { useState } from "react"
import type { FormEvent } from "react"
import type { LobbyPlayer } from "../util_functions/lobby_protocol.ts"
import Button from "./Button.tsx"

export default function PlayerRoster({
  players,
  youId,
  onRename,
  renameDisabled = false,
}: {
  players: LobbyPlayer[]
  youId: string
  onRename: (name: string) => string | null
  renameDisabled?: boolean
}) {
  const you = players.find((player) => player.player_id === youId)
  const serverName = you?.name ?? ""
  const [draft, setDraft] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const value = draft ?? serverName

  const handleRename = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const nextName = value.trim()
    if (nextName.length < 3) {
      setError("Name must be at least 3 characters.")
      return
    }
    const result = onRename(nextName)
    setError(result)
    if (!result) {
      setDraft(null)
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <h2>Players</h2>
      <ul className="divide-y divide-zinc-800 rounded-md border border-zinc-800">
        {players.map((player) => {
          const isYou = player.player_id === youId
          return (
            <li key={player.player_id} className="px-3 py-3">
              {isYou ? (
                <form className="flex flex-col gap-2" onSubmit={handleRename}>
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-zinc-400">You{player.is_host ? " · host" : ""}</span>
                    {!player.connected ? <span className="text-xs text-zinc-500">Reconnecting</span> : null}
                  </div>
                  <div className="flex gap-2">
                    <input
                      aria-label="Your display name"
                      className="min-w-0 flex-1 rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-zinc-500"
                      value={value}
                      minLength={3}
                      disabled={renameDisabled}
                      onChange={(event) => setDraft(event.target.value)}
                    />
                    <Button type="submit" variant="secondary" disabled={renameDisabled || value.trim() === serverName}>
                      Save
                    </Button>
                  </div>
                  {error ? <p className="text-sm text-red-300" role="alert">{error}</p> : null}
                </form>
              ) : (
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span>
                    {player.name || "Unnamed player"}
                    {player.is_host ? <span className="text-zinc-500"> · host</span> : null}
                  </span>
                  {!player.connected ? <span className="text-xs text-zinc-500">Reconnecting</span> : null}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
