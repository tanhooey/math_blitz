import type { InputHTMLAttributes } from "react"

export default function TextField({
  id,
  label,
  className = "",
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  id: string
  label: string
}) {
  return (
    <label className="flex flex-col gap-1.5 text-sm text-zinc-300" htmlFor={id}>
      {label}
      <input
        id={id}
        className={`rounded-md border border-zinc-700 bg-zinc-900 px-3 py-2 text-zinc-100 outline-none placeholder:text-zinc-500 focus:border-zinc-500 ${className}`}
        {...props}
      />
    </label>
  )
}
