import {
  asDifficulty,
  asWinMode,
  operatorLabels,
  operatorSymbols,
  type Operator,
  type Difficulty,
  type WinMode,
} from "../util_functions/lobby_protocol.ts"

export type MatchSettingsValue = {
  win_mode: WinMode
  target_score: number
  time_limit_seconds: number
  difficulty: Difficulty
  operators: Operator[]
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
          <option value="easy">Easy · 2 operands</option>
          <option value="medium">Medium · 3 operands</option>
          <option value="hard">Hard · 4 operands</option>
        </select>
      </label>
      <fieldset disabled={disabled} className="sm:col-span-2">
        <legend className="mb-2 text-sm text-zinc-300">Operators · choose at least one</legend>
        <div className="grid grid-cols-2 gap-2">
          {(Object.keys(operatorLabels) as Operator[]).map((operator) => {
            const selected = value.operators.includes(operator)
            return (
              <label
                key={operator}
                className="flex items-center gap-2 rounded-md border border-zinc-800 px-2 py-2 text-sm text-zinc-400 has-checked:border-zinc-500 has-checked:bg-zinc-900 has-checked:text-zinc-100"
              >
                <input
                  type="checkbox"
                  className="accent-zinc-100"
                  checked={selected}
                  disabled={selected && value.operators.length === 1}
                  onChange={() => onChange({
                    ...value,
                    operators: selected
                      ? value.operators.filter((op) => op !== operator)
                      : [...value.operators, operator],
                  })}
                />
                <span aria-hidden="true">{operatorSymbols[operator]}</span>
                {operatorLabels[operator]}
              </label>
            )
          })}
        </div>
      </fieldset>
    </div>
  )
}
