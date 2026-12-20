import { useEffect, useRef } from "react"
import "./number-rain.css"

const breathDuration = 1800

type Breath = { x: number; y: number; start: number }

// Cache each column as a tile so the animation doesn't have to typeset every frame.
function makeColumn(index: number, width: number, scale: number) {
  const strip = document.createElement("canvas")
  const rowHeight = Math.max(2, Math.round(21 * scale))
  const stripHeight = rowHeight * 32
  strip.width = width
  strip.height = stripHeight
  const brush = strip.getContext("2d")!
  brush.font = `500 ${Math.round(12 * scale)}px ui-monospace, monospace`
  brush.textAlign = "center"
  brush.textBaseline = "middle"

  const phase = Math.random() * Math.PI * 2
  for (let y = rowHeight / 2; y < stripHeight; y += rowHeight) {
    const wave = Math.cos(phase + y / stripHeight * Math.PI * 4)
    const grey = Math.round(40 + 12 * wave + 26 * Math.random())
    brush.fillStyle = `rgb(${grey} ${grey} ${grey + 2})`
    brush.fillText(String(Math.floor(Math.random() * 10)), Math.round(width / 2), Math.round(y))
  }

  return {
    strip,
    x: index * width,
    offset: Math.random() * stripHeight,
    velocity: (index % 2 ? -1 : 1) * (9 + 14 * Math.random()) * scale,
  }
}

export default function NumberRain() {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !window.CanvasRenderingContext2D) return
    const ctx = canvas.getContext("2d")
    if (!ctx) return

    const highContrast = window.matchMedia("(forced-colors: active)")
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)")
    let columns: ReturnType<typeof makeColumn>[] = []
    let breaths: Breath[] = []
    let scale = window.devicePixelRatio
    let width = 0
    let height = 0
    let frame = 0
    let previous = 0

    const draw = (now: number) => {
      frame = 0
      if (document.hidden || !width || !height) return
      if (now - previous >= 1000 / 30 || !previous) {
        const seconds = motion.matches ? 0 : Math.min(now - previous, 100) / 1000
        previous = now
        ctx.clearRect(0, 0, width, height)
        for (const column of columns) {
          const stripHeight = column.strip.height
          column.offset = (column.offset + seconds * column.velocity + stripHeight) % stripHeight
          for (let y = Math.round(column.offset) - stripHeight; y < height; y += stripHeight) {
            ctx.drawImage(column.strip, column.x, y)
          }
        }

        // Only illuminate the glyphs. The gaps stay transparent.
        ctx.globalCompositeOperation = "source-atop"
        breaths = breaths.filter(({ start }) => now - start < breathDuration)
        for (const { x, y, start } of breaths) {
          const progress = Math.max(0, now - start) / breathDuration
          const intensity = Math.sin(Math.PI * Math.pow(progress, 0.64)) ** 2
          const radius = Math.min(width * 0.45, 270 * scale) * (0.72 + intensity * 0.28)
          const light = ctx.createRadialGradient(x, y, 0, x, y, radius)
          light.addColorStop(0, `rgba(255,255,255,${intensity * 0.95})`)
          light.addColorStop(1, "transparent")
          ctx.fillStyle = light
          ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2)
        }
        ctx.globalCompositeOperation = "source-over"
      }
      if (!motion.matches) frame = requestAnimationFrame(draw)
    }

    const restart = () => {
      cancelAnimationFrame(frame)
      previous = 0
      breaths = []
      frame = requestAnimationFrame(draw)
    }
    const resize = () => {
      // Rasterize and blit 1:1 in physical pixels, even at fractional zoom.
      scale = window.devicePixelRatio
      const bounds = canvas.getBoundingClientRect()
      width = Math.round(bounds.width * scale)
      height = Math.round(bounds.height * scale)
      if (!width || !height) {
        cancelAnimationFrame(frame)
        return
      }
      canvas.width = width
      canvas.height = height
      const pitch = Math.max(1, Math.round((bounds.width < 640 ? 19 : 23) * scale))
      const count = Math.ceil(width / pitch)
      columns = Array.from({ length: count }, (_, i) => makeColumn(i, pitch, scale))
      restart()
    }
    const press = (event: PointerEvent) => {
      if (motion.matches || event.button !== 0) return
      if (event.target instanceof Element && event.target.closest("button, a, input, select, label, textarea")) return
      breaths = [...breaths.slice(-3), { x: event.clientX * scale, y: event.clientY * scale, start: performance.now() }]
    }

    let density = window.matchMedia(`(resolution: ${scale}dppx)`)
    const changeDensity = () => {
      resize()
      density = window.matchMedia(`(resolution: ${scale}dppx)`)
      density.addEventListener("change", changeDensity, { once: true })
    }
    density.addEventListener("change", changeDensity, { once: true })
    resize()
    window.addEventListener("pointerdown", press, { passive: true })
    window.addEventListener("resize", resize)
    document.addEventListener("visibilitychange", restart)
    motion.addEventListener("change", restart)
    highContrast.addEventListener("change", resize)
    return () => {
      cancelAnimationFrame(frame)
      density.removeEventListener("change", changeDensity)
      window.removeEventListener("pointerdown", press)
      window.removeEventListener("resize", resize)
      document.removeEventListener("visibilitychange", restart)
      motion.removeEventListener("change", restart)
      highContrast.removeEventListener("change", resize)
    }
  }, [])

  return <canvas ref={canvasRef} className="number-rain" aria-hidden="true" />
}
