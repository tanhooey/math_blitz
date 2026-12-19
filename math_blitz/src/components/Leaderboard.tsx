import {
  formatAccuracy,
  formatFastest,
  type LeaderboardEntry,
} from "../util_functions/lobby_protocol.ts"

export default function Leaderboard({
  entries,
  youId,
}: {
  entries: LeaderboardEntry[]
  youId: string
}) {
  return (
    <div className="overflow-x-auto rounded-md border border-zinc-800">
      <table className="min-w-[32rem] w-full border-collapse text-left text-sm">
        <thead className="bg-zinc-900 text-zinc-400">
          <tr>
            <th className="px-3 py-2 font-medium">Rank</th>
            <th className="px-3 py-2 font-medium">Player</th>
            <th className="px-3 py-2 font-medium">Score</th>
            <th className="px-3 py-2 font-medium">Accuracy</th>
            <th className="px-3 py-2 font-medium">Fastest</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.player_id} className="border-t border-zinc-800">
              <td className="px-3 py-2 tabular-nums text-zinc-300">{entry.rank}</td>
              <td className="px-3 py-2">
                {entry.name || "Unnamed player"}
                {entry.player_id === youId ? <span className="text-zinc-500"> · you</span> : null}
              </td>
              <td className="px-3 py-2 tabular-nums">{entry.score}</td>
              <td className="px-3 py-2 tabular-nums text-zinc-300">{formatAccuracy(entry.accuracy)}</td>
              <td className="px-3 py-2 tabular-nums text-zinc-300">{formatFastest(entry.fastest_correct_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
