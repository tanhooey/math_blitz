import { useState } from "react"
import Button from "./Button.tsx"

export default function LobbyInvite({ gameId }: { gameId: string }) {
  const [message, setMessage] = useState("")
  const [manualLink, setManualLink] = useState(false)
  const url = new URL("/", window.location.origin)
  url.searchParams.set("game", gameId)

  async function copy(link: boolean) {
    setManualLink(false)
    try {
      await navigator.clipboard.writeText(link ? url.href : gameId)
      setMessage(link ? "Invite link copied." : "Code copied.")
    } catch {
      setMessage(link ? "Select and copy the link below." : "Select and copy the code above.")
      setManualLink(link)
    }
  }

  async function share() {
    setMessage("")
    setManualLink(false)
    try {
      await navigator.share({
        title: "MathBlitz",
        text: `Join my MathBlitz lobby with code ${gameId}`,
        url: url.href,
      })
    } catch (error) {
      if (error instanceof Error && error.name === "AbortError") return
      await copy(true)
    }
  }

  return (
    <section aria-label="Invite players" className="flex flex-col gap-3">
      <p className="text-sm text-zinc-400">
        Lobby code <strong className="ml-2 select-all font-mono text-xl tracking-widest text-zinc-100">{gameId}</strong>
      </p>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => void copy(false)}>Copy code</Button>
        <Button variant="secondary" onClick={() => void copy(true)}>Copy invite link</Button>
        {typeof navigator.share === "function" && (
          <Button variant="secondary" onClick={() => void share()}>Share</Button>
        )}
      </div>
      <div role="status" className="text-sm text-zinc-400 empty:hidden">{message}</div>
      {manualLink && (
        <input
          aria-label="Invite link"
          className="rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm"
          readOnly
          value={url.href}
          onFocus={(event) => event.target.select()}
        />
      )}
    </section>
  )
}
