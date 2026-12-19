import { useEffect, useMemo, useState } from "react"
import { remainingFromDeadline } from "../util_functions/lobby_protocol.ts"

export default function TimerDisplay({
  endsAt,
  remainingSeconds,
  totalSeconds,
}: {
  endsAt: number | null
  remainingSeconds: number
  totalSeconds: number
}) {
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const timer = window.setInterval(() => {
      setTick((current) => current + 1)
    }, 250)
    return () => window.clearInterval(timer)
  }, [endsAt, remainingSeconds])

  const remaining = useMemo(() => {
    void tick
    return remainingFromDeadline(endsAt, remainingSeconds)
  }, [endsAt, remainingSeconds, tick])

  const width = totalSeconds > 0 ? Math.max(0, Math.min(100, (remaining / totalSeconds) * 100)) : 0

  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-zinc-400">
        Time left{" "}
        <span className="tabular-nums text-zinc-200">{remaining}s</span>
      </p>
      <div className="h-px w-full bg-zinc-800" aria-hidden="true">
        <div className="h-px bg-zinc-500" style={{ width: `${width}%` }} />
      </div>
    </div>
  )
}
