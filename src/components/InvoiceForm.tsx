import type { ReactNode } from "react"
import type { SectionId } from "@/lib/checks"
import { countryName, formatDate, money } from "@/lib/format"
import { BankSection, ClientSection, CompanySection, DetailsSection, ItemsSection, NotesSection, TaxSection, type SectionProps } from "./form/sections"
import { Section } from "./form/fields"

export function InvoiceForm({ open, onToggle, ...props }: SectionProps & { open: Record<SectionId, boolean>; onToggle: (id: SectionId, open: boolean) => void }) {
  const { invoice, totals } = props
  const section = (id: SectionId, title: string, summary: string, body: ReactNode) => (
    <Section key={id} title={title} summary={summary} open={open[id]} onOpenChange={(o) => onToggle(id, o)}>{body}</Section>
  )
  const count = invoice.items.length
  return (
    <form onSubmit={(e) => e.preventDefault()} noValidate>
      {section("details", "Invoice details", `${invoice.number}, ${formatDate(invoice.date)}`, <DetailsSection {...props} />)}
      {section("company", "Your company", invoice.company.legalName, <CompanySection {...props} />)}
      {section("client", "Bill to", [invoice.client.name, invoice.client.country !== "IN" && countryName(invoice.client.country)].filter(Boolean).join(", "), <ClientSection {...props} />)}
      {section("items", "Line items", `${count} ${count === 1 ? "item" : "items"}, ${money(totals.subtotal, invoice.currency)}`, <ItemsSection {...props} />)}
      {section("tax", "Tax and discount", `GST ${money(totals.tax, invoice.currency)}`, <TaxSection {...props} />)}
      {section("bank", "Bank details", invoice.bank.bankName, <BankSection {...props} />)}
      {section("notes", "Notes", invoice.notes, <NotesSection {...props} />)}
    </form>
  )
}
