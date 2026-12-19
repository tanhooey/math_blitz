export default function Notice({
  children,
  tone = "muted",
}: {
  children: string
  tone?: "muted" | "error"
}) {
  return (
    <p
      className={tone === "error" ? "text-sm text-red-300" : "text-sm text-zinc-500"}
      role={tone === "error" ? "alert" : "status"}
    >
      {children}
    </p>
  )
}
