import type { ConnectionStatus } from "../util_functions/use_lobby_socket.ts"

const labels: Record<Exclude<ConnectionStatus, "connected">, string> = {
  connecting: "Connecting",
  reconnecting: "Reconnecting",
  disconnected: "Offline",
  error: "Connection issue",
}

export default function ConnectionIndicator({ status }: { status: ConnectionStatus }) {
  if (status === "connected") {
    return null
  }

  return (
    <p className="flex items-center gap-2 text-xs text-zinc-500" role="status">
      <span className="h-1.5 w-1.5 rounded-full bg-zinc-500" aria-hidden="true" />
      {labels[status]}
    </p>
  )
}
