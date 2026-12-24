import { useLayoutEffect, useRef, useState, type ReactNode } from "react"

/** Shows an A4 sheet at real size, or shrunk to fit a narrower space. */
export function ScaledSheet({ children }: { children: ReactNode }) {
  const outer = useRef<HTMLDivElement>(null)
  const sheet = useRef<HTMLDivElement>(null)
  const [fit, setFit] = useState({ scale: 1, width: 0, height: 0 })

  useLayoutEffect(() => {
    const measure = () => {
      const { offsetWidth: width, offsetHeight: height } = sheet.current!
      const space = outer.current!.clientWidth
      if (width && space) setFit({ scale: Math.min(1, space / width), width, height })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(outer.current!)
    observer.observe(sheet.current!)
    return () => observer.disconnect()
  }, [])

  return (
    <div ref={outer} className="w-full">
      <div className="scaler mx-auto" style={fit.width ? { width: fit.width * fit.scale, height: fit.height * fit.scale } : undefined}>
        <div ref={sheet} className="sheet" style={{ transform: `scale(${fit.scale})`, transformOrigin: "0 0" }}>{children}</div>
      </div>
    </div>
  )
}
