import NumberRain from "./NumberRain.tsx"
import type { ReactNode } from "react"
import type { ConnectionStatus } from "../util_functions/use_lobby_socket.ts"
import AppHeader from "./AppHeader.tsx"

export default function PageShell({
  children,
  status,
  subtitle,
  wide = false,
  showNumbers = false,
}: {
  children: ReactNode
  status?: ConnectionStatus
  subtitle?: string
  wide?: boolean
  showNumbers?: boolean
}) {
  return (
    <div className="isolate min-h-dvh bg-zinc-950 text-zinc-100">
      {showNumbers && <NumberRain />}
      <div className={`mx-auto flex min-h-dvh w-full flex-col px-4 py-6 sm:px-6 ${wide ? "max-w-2xl" : "max-w-md"}`}>
        <AppHeader status={status} subtitle={subtitle} />
        <main className="flex flex-1 flex-col gap-6 pt-8">{children}</main>
      </div>
    </div>
  )
}
