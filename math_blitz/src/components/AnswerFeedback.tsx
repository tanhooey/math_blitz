export type FeedbackTone = "wrong" | "penalty" | "won" | "muted"

const toneClass: Record<FeedbackTone, string> = {
  wrong: "border-zinc-800 text-zinc-300",
  penalty: "border-amber-900/70 text-amber-200",
  won: "border-emerald-900/70 text-emerald-200",
  muted: "border-zinc-800 text-zinc-400",
}

export default function AnswerFeedback({
  message,
  tone,
}: {
  message: string
  tone: FeedbackTone
}) {
  return (
    <p className={`rounded-md border px-3 py-2 text-sm ${toneClass[tone]}`} role="status">
      {message}
    </p>
  )
}
