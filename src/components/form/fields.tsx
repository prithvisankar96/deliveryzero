import { useId, useRef, useState, type ComponentProps, type ReactNode } from "react"
import { ChevronDown, ImageUp, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { readImage } from "@/lib/images"
import { cn } from "@/lib/utils"

export function Section({ title, summary, open, onOpenChange, children }: {
  title: string; summary?: string; open: boolean; onOpenChange: (open: boolean) => void; children: ReactNode
}) {
  return (
    <Collapsible open={open} onOpenChange={onOpenChange} className="border-b">
      <h2>
        <CollapsibleTrigger className="flex w-full items-center gap-3 px-5 py-4 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset">
          <span className="shrink-0 font-semibold">{title}</span>
          <span className="min-w-0 flex-1 truncate text-right text-sm text-muted-foreground">{!open && summary}</span>
          <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
        </CollapsibleTrigger>
      </h2>
      <CollapsibleContent className="grid grid-cols-2 items-start gap-x-3 gap-y-4 px-5 pt-1 pb-6">{children}</CollapsibleContent>
    </Collapsible>
  )
}

function Field({ id, label, hint, error, wide, children }: {
  id: string; label: string; hint?: ReactNode; error?: string; wide?: boolean; children: ReactNode
}) {
  return (
    <div className={cn("grid min-w-0 gap-1.5", wide && "col-span-2")}>
      <Label htmlFor={id}>{label}</Label>
      {children}
      {error ? <p id={`${id}-note`} className="text-sm text-destructive">{error}</p>
        : hint ? <p id={`${id}-note`} className="text-sm text-muted-foreground">{hint}</p> : null}
    </div>
  )
}

interface Common { id: string; label: string; hint?: ReactNode; error?: string; wide?: boolean }
const aria = ({ id, hint, error }: Common) => ({ id, "aria-invalid": !!error || undefined, "aria-describedby": error || hint ? `${id}-note` : undefined })

export function TextField({ label, hint, error, wide, id, onChange, upper, ...props }: Common & { value: string; onChange: (v: string) => void; upper?: boolean }
  & Omit<ComponentProps<"input">, "onChange" | "value" | "id">) {
  const common = { id, label, hint, error, wide }
  return (
    <Field {...common}>
      <Input {...props} {...aria(common)} onChange={(e) => onChange(upper ? e.target.value.toUpperCase().replace(/\s/g, "") : e.target.value)} />
    </Field>
  )
}

export function AreaField({ value, onChange, placeholder, rows = 3, ...common }: Common & { value: string; onChange: (v: string) => void; placeholder?: string; rows?: number }) {
  return (
    <Field {...common}>
      <Textarea {...aria(common)} rows={rows} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </Field>
  )
}

/** Keeps what was typed ("1.", "") while the field has focus, and reports a number of 0 or more. */
export function NumberField({ value, onChange, max = Infinity, prefix, ...common }: Common & { value: number; onChange: (v: number) => void; max?: number; prefix?: string }) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <Field {...common}>
      <Input
        {...aria(common)}
        inputMode="decimal"
        autoComplete="off"
        placeholder={prefix ? `${prefix} 0` : "0"}
        value={draft ?? (value ? String(value) : "")}
        onFocus={(e) => e.target.select()}
        onChange={(e) => {
          const text = e.target.value.replace(/,/g, "")
          if (!/^\d*\.?\d*$/.test(text) || Number(text) > max) return
          setDraft(text)
          onChange(Number(text) || 0)
        }}
        onBlur={() => setDraft(null)}
      />
    </Field>
  )
}

export function SelectField({ value, onChange, children, ...common }: Common & { value: string; onChange: (v: string) => void; children: ReactNode }) {
  return (
    <Field {...common}>
      <NativeSelect {...aria(common)} value={value} onChange={(e) => onChange(e.target.value)}>{children}</NativeSelect>
    </Field>
  )
}

export function SwitchField({ id, label, hint, checked, onChange }: { id: string; label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="col-span-2 flex items-start gap-3">
      <Switch id={id} checked={checked} onCheckedChange={onChange} aria-describedby={hint ? `${id}-note` : undefined} />
      <div className="grid gap-1">
        <Label htmlFor={id}>{label}</Label>
        {hint && <p id={`${id}-note`} className="text-sm text-muted-foreground">{hint}</p>}
      </div>
    </div>
  )
}

export function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const id = useId()
  return (
    <div className="flex items-center gap-2.5">
      <input id={id} type="color" value={value} onChange={(e) => onChange(e.target.value)}
        className="h-8 w-10 shrink-0 cursor-pointer rounded-md border border-input bg-background p-0.5 outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      <label htmlFor={id} className="text-sm">{label}</label>
    </div>
  )
}

export function ImageField({ id, label, value, onChange, background }: { id: string; label: string; value: string; onChange: (v: string) => void; background: string }) {
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState("")
  const pick = async (file?: File) => {
    if (!file) return
    setError("")
    try { onChange(await readImage(file)) } catch (e) { setError((e as Error).message) }
  }
  return (
    <div className="grid min-w-0 gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <input ref={input} id={id} type="file" accept="image/png,image/jpeg" className="sr-only" tabIndex={-1}
        onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = "" }} />
      {value && (
        <div className="flex h-20 items-center justify-center rounded-md border p-2" style={{ background }}>
          <img src={value} alt={`${label} preview`} className="max-h-full max-w-full object-contain" />
        </div>
      )}
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => input.current?.click()}><ImageUp />{value ? "Replace" : "Upload"}</Button>
        {value && <Button type="button" variant="ghost" size="sm" onClick={() => { onChange(""); setError("") }}><Trash2 />Remove</Button>}
      </div>
      <p role={error ? "alert" : undefined} className={cn("text-sm", error ? "text-destructive" : "text-muted-foreground")}>{error || "PNG or JPG, up to 5 MB"}</p>
    </div>
  )
}
