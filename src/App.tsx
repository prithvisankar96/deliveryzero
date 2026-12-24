import { useMemo, useRef, useState } from "react"
import { Download, FilePlus2, LoaderCircle, Printer } from "lucide-react"
import { InvoiceForm } from "@/components/InvoiceForm"
import { InvoicePreview } from "@/components/InvoicePreview"
import { ScaledSheet } from "@/components/ScaledSheet"
import { Button } from "@/components/ui/button"
import { useInvoice, useTotals } from "@/hooks/useInvoice"
import { findIssues, type Issue, type SectionId } from "@/lib/checks"
import { exportPdf } from "@/lib/pdf"
import { cn } from "@/lib/utils"

const START_OPEN: Record<SectionId, boolean> = { details: true, company: true, client: true, items: true, tax: true, bank: false, notes: false }

export function App() {
  const { invoice, saved, ...actions } = useInvoice()
  const totals = useTotals(invoice)
  const issues = useMemo(() => findIssues(invoice), [invoice])
  const [open, setOpen] = useState(START_OPEN)
  const [view, setView] = useState<"edit" | "preview">("edit") // small screens show one at a time
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState("")
  const page = useRef<HTMLDivElement>(null)

  const goTo = (issue: Issue) => {
    setView("edit")
    setOpen((o) => ({ ...o, [issue.section]: true }))
    // After the section has opened
    setTimeout(() => {
      const field = document.getElementById(issue.field)
      field?.scrollIntoView({ block: "center" })
      field?.focus({ preventScroll: true })
    }, 50)
  }

  const download = async () => {
    setExporting(true)
    setError("")
    try {
      await exportPdf(page.current!, invoice.number)
    } catch (e) {
      console.error(e)
      setError("The PDF couldn't be created. Try Print, and choose “Save as PDF” there.")
    }
    setExporting(false)
  }

  const startNext = () => {
    if (window.confirm("Start the next invoice? The client, items and notes will be cleared. Your company and bank details stay.")) actions.startNext()
  }

  return (
    <div className="flex min-h-dvh flex-col lg:h-dvh">
      <header className="no-print sticky top-0 z-10 flex flex-wrap items-center gap-2 border-b bg-background px-5 py-3">
        <h1 className="mr-auto font-semibold"><span className="hidden sm:inline">Onto proforma</span><span className="sm:hidden">Proforma</span> invoices</h1>
        <Button variant="ghost" onClick={startNext} aria-label="Next invoice"><FilePlus2 /><span className="hidden sm:inline">Next invoice</span></Button>
        <Button variant="outline" onClick={() => window.print()} aria-label="Print"><Printer /><span className="hidden sm:inline">Print</span></Button>
        <Button onClick={download} disabled={exporting} aria-label={exporting ? "Creating PDF" : "Download PDF"}>
          {exporting ? <LoaderCircle className="animate-spin" /> : <Download />}
          <span className="sm:hidden">PDF</span><span className="hidden sm:inline">{exporting ? "Creating PDF" : "Download PDF"}</span>
        </Button>
        <div className="flex w-full rounded-md bg-secondary p-1 lg:hidden" role="group" aria-label="View">
          {(["edit", "preview"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}
              className={cn("h-8 flex-1 rounded-sm text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring", view === v ? "bg-background" : "text-muted-foreground")}>
              {v === "edit" ? "Edit" : "Preview"}
            </button>
          ))}
        </div>
      </header>

      {(error || !saved) && (
        <p role="alert" className="no-print border-b px-5 py-2.5 text-sm text-destructive">
          {error || "This browser couldn't save your draft. Download the PDF before you close the page."}
        </p>
      )}

      <main className="flex min-h-0 flex-1">
        <div className={cn("no-print w-full lg:block lg:w-[30rem] lg:shrink-0 lg:overflow-y-auto lg:border-r", view === "preview" && "hidden")}>
          <InvoiceForm invoice={invoice} totals={totals} actions={actions} open={open} onToggle={(id, o) => setOpen((s) => ({ ...s, [id]: o }))} />
          <p className="px-5 py-5 text-sm text-muted-foreground">Your draft is kept in this browser and isn't sent anywhere.</p>
        </div>
        <div className={cn("print-root w-full min-w-0 bg-stage p-4 lg:block lg:overflow-y-auto lg:p-8", view === "edit" && "hidden")}>
          {issues.length > 0 && (
            <details className="no-print mx-auto mb-4 max-w-[210mm] rounded-md bg-background text-sm">
              <summary className="rounded-md px-4 py-2.5 font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">{issues.length} {issues.length === 1 ? "thing" : "things"} to check before you send this</summary>
              <ul className="px-4 pb-3">
                {issues.map((i) => (
                  <li key={i.field + i.text}><button type="button" className="py-1 text-left underline decoration-input underline-offset-4 outline-none hover:decoration-foreground focus-visible:ring-2 focus-visible:ring-ring" onClick={() => goTo(i)}>{i.text}</button></li>
                ))}
              </ul>
            </details>
          )}
          <ScaledSheet><InvoicePreview ref={page} invoice={invoice} totals={totals} /></ScaledSheet>
        </div>
      </main>
    </div>
  )
}
