import {
  asDifficulty,
  asWinMode,
  type Difficulty,
  type WinMode,
} from "../util_functions/lobby_protocol.ts"

export type MatchSettingsValue = {
  win_mode: WinMode
  target_score: number
  time_limit_seconds: number
  difficulty: Difficulty
}

const selectClass =
  "w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-zinc-500 disabled:opacity-50"

export default function MatchSettingsPicker({
  value,
  onChange,
  disabled = false,
  idPrefix,
}: {
  value: MatchSettingsValue
  onChange: (next: MatchSettingsValue) => void
  disabled?: boolean
  idPrefix: string
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="flex flex-col gap-1.5 text-sm text-zinc-300" htmlFor={`${idPrefix}-win-mode`}>
        Win mode
        <select
          id={`${idPrefix}-win-mode`}
          className={selectClass}
          value={value.win_mode}
          disabled={disabled}
          onChange={(event) => onChange({ ...value, win_mode: asWinMode(event.target.value) })}
        >
          <option value="target_score">Target score</option>
          <option value="timer">Timer</option>
        </select>
      </label>

      {value.win_mode === "target_score" ? (
        <label className="flex flex-col gap-1.5 text-sm text-zinc-300" htmlFor={`${idPrefix}-target-score`}>
          Target score
          <select
            id={`${idPrefix}-target-score`}
            className={selectClass}
            value={value.target_score}
            disabled={disabled}
            onChange={(event) => onChange({ ...value, target_score: Number(event.target.value) })}
          >
            <option value={15}>15 points</option>
            <option value={30}>30 points</option>
          </select>
        </label>
      ) : (
        <label className="flex flex-col gap-1.5 text-sm text-zinc-300" htmlFor={`${idPrefix}-time-limit`}>
          Time limit
          <select
            id={`${idPrefix}-time-limit`}
            className={selectClass}
            value={value.time_limit_seconds}
            disabled={disabled}
            onChange={(event) => onChange({ ...value, time_limit_seconds: Number(event.target.value) })}
          >
            <option value={60}>60 seconds</option>
            <option value={120}>120 seconds</option>
          </select>
        </label>
      )}

      <label className="flex flex-col gap-1.5 text-sm text-zinc-300 sm:col-span-2" htmlFor={`${idPrefix}-difficulty`}>
        Difficulty
        <select
          id={`${idPrefix}-difficulty`}
          className={selectClass}
          value={value.difficulty}
          disabled={disabled}
          onChange={(event) => onChange({ ...value, difficulty: asDifficulty(event.target.value) })}
        >
          <option value="easy">Easy</option>
          <option value="medium">Medium</option>
          <option value="hard">Hard</option>
        </select>
      </label>
    </div>
  )
}
