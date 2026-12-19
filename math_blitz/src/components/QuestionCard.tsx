import type { FormEvent, RefObject } from "react"
import Button from "./Button.tsx"

export default function QuestionCard({
  round,
  prompt,
  answer,
  inputRef,
  submitDisabled,
  inputDisabled = false,
  onAnswerChange,
  onSubmit,
}: {
  round: number
  prompt: string
  answer: string
  inputRef: RefObject<HTMLInputElement | null>
  submitDisabled: boolean
  inputDisabled?: boolean
  onAnswerChange: (value: string) => void
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
}) {
  return (
    <section className="flex flex-col gap-4 rounded-md border border-zinc-800 bg-zinc-900/40 p-4 sm:p-5">
      <h2>Question {round}</h2>
      <p className="break-words text-2xl font-medium tracking-tight text-zinc-50 sm:text-3xl">{prompt}</p>
      <form className="flex flex-col gap-3 sm:flex-row" onSubmit={onSubmit}>
        <label className="sr-only" htmlFor="answer">Answer</label>
        <input
          ref={inputRef}
          id="answer"
          name="answer"
          className="min-w-0 flex-1 rounded-md border border-zinc-700 bg-zinc-950 px-3 py-2 text-zinc-100 outline-none focus:border-zinc-500"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          autoFocus
          disabled={inputDisabled}
          value={answer}
          onChange={(event) => onAnswerChange(event.target.value)}
        />
        <Button type="submit" disabled={submitDisabled}>Submit</Button>
      </form>
    </section>
  )
}
