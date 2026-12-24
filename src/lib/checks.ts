import type { InvoiceData } from "@/types"
import { findState, isValidCin, isValidGstin, isValidHsn, isValidIfsc, isValidPan, isValidUpiId, supplyType } from "./gst"

export type SectionId = "details" | "company" | "client" | "items" | "bank" | "tax" | "notes"

export interface Issue {
  /** id of the form field that fixes it */
  field: string
  section: SectionId
  text: string
}

/** What's missing or wrong. Nothing here blocks the export: a draft is still useful. */
export function findIssues(inv: InvoiceData): Issue[] {
  const { company, client, bank, tax } = inv
  const out: Issue[] = []
  const check = (bad: boolean, section: SectionId, field: string, text: string) => void (bad && out.push({ section, field, text }))
  const supply = supplyType(company.stateCode, client)

  check(!inv.number.trim(), "details", "number", "Add an invoice number")
  check(!inv.date, "details", "date", "Add an invoice date")
  check(!!inv.dueDate && inv.dueDate < inv.date, "details", "dueDate", "The due date is before the invoice date")

  check(!company.address.trim(), "company", "company-address", "Add your registered address")
  check(!company.gstin, "company", "company-gstin", "Add your GSTIN. You can't charge GST without one")
  check(!!company.gstin && !isValidGstin(company.gstin), "company", "company-gstin", "Your GSTIN isn't valid")
  check(!company.stateCode, "company", "company-state", "Choose your state, so the right GST is applied")
  check(isValidGstin(company.gstin) && !!company.stateCode && company.gstin.slice(0, 2) !== company.stateCode, "company", "company-state",
    `Your GSTIN is registered in ${findState(company.gstin.slice(0, 2))?.name}, not the state you chose`)
  check(!!company.cin && !isValidCin(company.cin), "company", "company-cin", "Your CIN isn't valid")
  check((supply === "export" || supply === "sez") && tax.underLut && !company.lutNumber.trim(), "company", "company-lut", "Add your LUT number, or turn off LUT under Tax and discount")

  check(!client.name.trim(), "client", "client-name", "Add the client's name")
  check(!client.address.trim(), "client", "client-address", "Add the client's address")
  if (client.country === "IN") {
    check(!!client.gstin && !isValidGstin(client.gstin), "client", "client-gstin", "The client's GSTIN isn't valid")
    check(!!client.pan && !isValidPan(client.pan), "client", "client-pan", "The client's PAN isn't valid")
    check(!client.placeOfSupply, "client", "client-pos", "Choose the place of supply")
  }

  inv.items.forEach((item, i) => {
    const n = inv.items.length > 1 ? `Item ${i + 1}: ` : ""
    check(!item.description.trim(), "items", `item-${item.id}-description`, n + "Describe the item")
    check(!item.hsn, "items", `item-${item.id}-hsn`, n + "Add an HSN or SAC code")
    check(!!item.hsn && !isValidHsn(item.hsn), "items", `item-${item.id}-hsn`, n + "HSN and SAC codes have 4, 6 or 8 digits")
    check(!(item.quantity > 0), "items", `item-${item.id}-quantity`, n + "Add a quantity")
    check(!(item.price > 0), "items", `item-${item.id}-price`, n + "Add a price")
  })

  check(!bank.accountNumber.trim(), "bank", "bank-number", "Add your bank account number")
  check(!!bank.ifsc && !isValidIfsc(bank.ifsc), "bank", "bank-ifsc", "The IFSC code isn't valid")
  check(!!bank.upiId && !isValidUpiId(bank.upiId.trim()), "bank", "bank-upi", "The UPI ID isn't valid")
  return out
}
