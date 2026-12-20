import { useEffect, useState, type FormEvent } from "react"
import { apiRequest } from "../util_functions/api.ts"
import { formatAccuracy, formatFastest } from "../util_functions/lobby_protocol.ts"
import Button from "./Button.tsx"
import Notice from "./Notice.tsx"
import TextField from "./TextField.tsx"

type Account = {
  enabled: boolean
  username: string | null
  stats: {
    matches: number
    wins: number
    best_score: number | null
    attempts: number
    correct: number
    fastest_ms: number | null
  } | null
  history: {
    match_id: string
    played_at: string
    score: number
    rank: number
    difficulty: string
    win_mode: string
  }[]
  rankings: {
    username: string
    rank: number
    matches: number
    wins: number
  }[]
}

function Results({ stats, history }: Account) {
  if (!stats || !stats.matches) {
    return <Notice>Finish a match to see your stats here.</Notice>
  }
  const accuracy = stats.attempts ? Math.round(1000 * stats.correct / stats.attempts) / 10 : null
  const metrics = [
    ["Matches", stats.matches],
    ["Wins", stats.wins],
    ["Best score", stats.best_score ?? "—"],
    ["Correct", `${stats.correct} / ${stats.attempts}`],
    ["Accuracy", formatAccuracy(accuracy)],
    ["Fastest", formatFastest(stats.fastest_ms)],
  ]
  return (
    <>
      <dl className="grid grid-cols-3 gap-3 rounded-md border border-zinc-800 p-3">
        {metrics.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-zinc-400">{label}</dt>
            <dd className="mt-1 tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <h2>Recent matches</h2>
      <ul className="divide-y divide-zinc-800">
        {history.map((match) => (
          <li key={match.match_id} className="flex items-center justify-between gap-2 py-2">
            <div>
              <p>{match.win_mode === "timer" ? "Timer" : "Target score"} · {match.difficulty}</p>
              <time className="text-xs text-zinc-400" dateTime={match.played_at}>
                {new Date(match.played_at).toLocaleString()}
              </time>
            </div>
            <span className="tabular-nums">#{match.rank} · {match.score} pts</span>
          </li>
        ))}
      </ul>
    </>
  )
}

function Rankings({ rankings, username }: Account) {
  if (!rankings.length) {
    return <Notice>No ranked players yet.</Notice>
  }
  return (
    <table className="w-full text-left tabular-nums">
      <caption className="pb-3 text-left text-zinc-400">
        Top 50 by wins. Shared first place counts as a win.
      </caption>
      <thead className="text-zinc-400">
        <tr>
          <th scope="col">Rank</th>
          <th scope="col">Player</th>
          <th scope="col" className="text-right">Matches</th>
          <th scope="col" className="text-right">Wins</th>
        </tr>
      </thead>
      <tbody>
        {rankings.map((entry) => (
          <tr key={entry.username} className="border-b border-zinc-800">
            <td>{entry.rank}</td>
            <td className="break-all px-1 py-2">{entry.username}{username === entry.username && " · you"}</td>
            <td className="text-right">{entry.matches}</td>
            <td className="text-right">{entry.wins}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function AccountPanel() {
  const [account, setAccount] = useState<Account | null>(null)
  const [section, setSection] = useState<"account" | "rankings" | null>(null)
  const [register, setRegister] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    apiRequest<Account>("/api/account", { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setAccount(data)
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : "Unable to load account.")
        }
      })
    return () => controller.abort()
  }, [revision])

  function refresh() {
    setError(null)
    setAccount(null)
    setRevision((value) => value + 1)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const operation = account?.username ? "logout" : register ? "register" : "login"
    const fields = new FormData(event.currentTarget)
    setPending(true)
    setError(null)
    try {
      await apiRequest<null>(`/api/account/${operation}`, {
        method: "POST",
        headers: { "X-MathBlitz": "1" },
        body: JSON.stringify(Object.fromEntries(fields)),
      })
      setRegister(false)
      if (operation === "logout") setSection(null)
      refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Account request failed.")
    } finally {
      setPending(false)
    }
  }

  if (!account) {
    return error ? (
      <>
        <Notice tone="error">{error}</Notice>
        <Button variant="secondary" onClick={refresh}>Retry account</Button>
      </>
    ) : null
  }
  if (!account.enabled) return null

  return (
    <section aria-label="Player account" className="flex flex-col gap-4 border-t border-zinc-800 pt-4 text-sm">
      <div className="flex flex-wrap justify-between gap-2">
        {(["account", "rankings"] as const).map((name) => (
          <button
            key={name}
            className="break-all text-zinc-400 hover:text-white aria-expanded:text-white"
            disabled={pending}
            aria-expanded={section === name}
            onClick={() => {
              setError(null)
              setSection(section === name ? null : name)
            }}
          >
            {name === "rankings" ? "Global rankings" : account.username ? `${account.username} · Stats` : "Sign in"}
          </button>
        ))}
      </div>
      {section === "rankings" && <Rankings {...account} />}
      {section === "account" && (
        <form className="flex flex-col gap-4" onSubmit={submit}>
          {account.username ? (
            <Results {...account} />
          ) : (
            <>
              <p className="text-zinc-400">
                {register
                  ? "Choose a nickname. Your username, match count and wins can appear in global rankings."
                  : "Sign in to save results across devices, or play as a guest above."}
              </p>
              <TextField
                id="username" name="username" label="Username" autoComplete="username"
                pattern="[a-zA-Z0-9_]{3,24}" title="Use 3–24 letters, numbers or underscores."
                required disabled={pending}
              />
              <TextField
                id="password" name="password" label="Password (12–128 characters)" type="password"
                autoComplete={register ? "new-password" : "current-password"}
                minLength={12} maxLength={128} required disabled={pending}
              />
            </>
          )}
          {error && <Notice tone="error">{error}</Notice>}
          <Button type="submit" variant={account.username ? "secondary" : "primary"} disabled={pending}>
            {pending ? "Please wait..." : account.username ? "Sign out" : register ? "Create account" : "Continue"}
          </Button>
          {!account.username && (
            <button type="button" disabled={pending} onClick={() => {
              setRegister(!register)
              setError(null)
            }}>
              {register ? "Use an existing account" : "Create an account"}
            </button>
          )}
        </form>
      )}
      {(section === "rankings" || (section === "account" && account.username)) && (
        <button className="text-zinc-400 hover:text-white" disabled={pending} onClick={refresh}>
          Refresh results
        </button>
      )}
    </section>
  )
}
