import type { ConnectionStatus } from "../util_functions/use_lobby_socket.ts"
import ConnectionIndicator from "./ConnectionIndicator.tsx"

export default function AppHeader({
  status,
  subtitle,
}: {
  status?: ConnectionStatus
  subtitle?: string
}) {
  return (
    <header className="flex items-start justify-between gap-4">
      <div>
        <p className="text-sm font-medium tracking-tight text-zinc-100">MathBlitz</p>
        {subtitle ? <p className="mt-1 text-sm text-zinc-500">{subtitle}</p> : null}
      </div>
      {status ? <ConnectionIndicator status={status} /> : null}
    </header>
  )
}
