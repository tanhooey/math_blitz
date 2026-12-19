import { describe, expect, it } from "vitest"
import {
  isEmptyAnswer,
  isStaleQuestionEvent,
  isWholeNumberAnswer,
  QUESTION_TRANSITION_GRACE_MS,
} from "./play_answer.ts"

describe("play answer helpers", () => {
  it("treats blank and whitespace-only input as empty", () => {
    expect(isEmptyAnswer("")).toBe(true)
    expect(isEmptyAnswer("   ")).toBe(true)
    expect(isEmptyAnswer("12")).toBe(false)
  })

  it("accepts whole numbers and rejects other non-empty text", () => {
    expect(isWholeNumberAnswer("12")).toBe(true)
    expect(isWholeNumberAnswer("-4")).toBe(true)
    expect(isWholeNumberAnswer(" 8 ")).toBe(true)
    expect(isWholeNumberAnswer("3.5")).toBe(false)
    expect(isWholeNumberAnswer("abc")).toBe(false)
  })

  it("flags answer feedback for a previous question as stale", () => {
    expect(isStaleQuestionEvent("q1", "q2")).toBe(true)
    expect(isStaleQuestionEvent("q2", "q2")).toBe(false)
    expect(isStaleQuestionEvent("q1", null)).toBe(true)
  })

  it("keeps the question-transition grace lock around 300ms", () => {
    expect(QUESTION_TRANSITION_GRACE_MS).toBe(300)
  })
})
