export const QUESTION_TRANSITION_GRACE_MS = 300

const WHOLE_NUMBER_PATTERN = /^-?\d+$/

export function trimmedAnswer(value: string): string {
  return value.trim()
}

export function isEmptyAnswer(value: string): boolean {
  return trimmedAnswer(value) === ""
}

export function isWholeNumberAnswer(value: string): boolean {
  return WHOLE_NUMBER_PATTERN.test(trimmedAnswer(value))
}

export function isStaleQuestionEvent(
  eventQuestionId: string | undefined,
  activeQuestionId: string | null,
): boolean {
  return !eventQuestionId || eventQuestionId !== activeQuestionId
}
