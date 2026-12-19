import type { ScoreEntry } from "../util_functions/lobby_protocol.ts"

export default function Scoreboard({
  scores,
  youId,
  targetScore,
}: {
  scores: ScoreEntry[]
  youId: string
  targetScore?: number
}) {
  return (
    <section className="flex flex-col gap-3">
      <h2>Scores</h2>
      <ul className="divide-y divide-zinc-800 rounded-md border border-zinc-800">
        {scores.map((entry) => (
          <li key={entry.player_id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
            <span className="min-w-0 truncate">
              {entry.name || "Unnamed player"}
              {entry.player_id === youId ? <span className="text-zinc-500"> · you</span> : null}
            </span>
            <span className="tabular-nums text-zinc-300">
              {entry.score}
              {targetScore !== undefined ? ` / ${targetScore}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
