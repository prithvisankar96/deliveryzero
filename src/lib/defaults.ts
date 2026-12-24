import type { InvoiceData, LineItem, Theme } from "@/types"
import { toIsoDate } from "./format"

export const DEFAULT_THEME: Theme = {
  headerBg: "#16181d",
  headerText: "#ffffff",
  tableHeaderBg: "#eceef1",
  tableText: "#16181d",
  signatureBg: "#f5f6f8",
}

const PAYMENT_DAYS = 15

/** "26-27" for any date from 1 April 2026 to 31 March 2027 */
export function financialYear(d: Date) {
  const start = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1
  return `${String(start % 100).padStart(2, "0")}-${String((start + 1) % 100).padStart(2, "0")}`
}

/** PI/26-27/009 becomes PI/26-27/010, and restarts at 001 in a new financial year. */
export function nextNumber(current: string, today: Date) {
  const fy = financialYear(today)
  const m = /^(.*?)(\d+)$/.exec(current)
  if (!m) return `PI/${fy}/001`
  const [, prefix, digits] = m
  const oldFy = /\d\d-\d\d(?=\D*$)/.exec(prefix)?.[0]
  if (oldFy && oldFy !== fy) return prefix.replace(oldFy, fy) + "1".padStart(digits.length, "0")
  return prefix + String(Number(digits) + 1).padStart(digits.length, "0")
}

export const newItem = (gstRate: number): LineItem => ({ id: crypto.randomUUID(), description: "", hsn: "", quantity: 1, price: 0, gstRate })

const dates = (today: Date) => ({
  date: toIsoDate(today),
  dueDate: toIsoDate(new Date(today.getFullYear(), today.getMonth(), today.getDate() + PAYMENT_DAYS)),
})

export function blankInvoice(today = new Date()): InvoiceData {
  return {
    number: `PI/${financialYear(today)}/001`,
    ...dates(today),
    currency: "INR",
    exchangeRate: 0,
    issuedBy: "",
    company: {
      brandName: "Onto", legalName: "Tasteful Labs Private Limited", address: "", email: "", phone: "",
      gstin: "", cin: "", stateCode: "", lutNumber: "", logo: "", signature: "",
    },
    client: { name: "", address: "", email: "", gstin: "", pan: "", placeOfSupply: "", country: "IN", isSez: false },
    items: [newItem(18)],
    bank: { bankName: "", accountName: "Tasteful Labs Private Limited", accountNumber: "", ifsc: "", accountType: "Current", swift: "", upiId: "" },
    tax: { discountPercent: 0, defaultGstRate: 18, underLut: true, reverseCharge: false, roundOff: true },
    theme: DEFAULT_THEME,
    notes: "",
  }
}

/** The next invoice: your own details stay, the client, items, discount and notes are cleared. */
export function followingInvoice(prev: InvoiceData, today = new Date()): InvoiceData {
  const blank = blankInvoice(today)
  return {
    ...blank,
    number: nextNumber(prev.number, today),
    issuedBy: prev.issuedBy,
    company: prev.company,
    bank: prev.bank,
    theme: prev.theme,
    items: [newItem(prev.tax.defaultGstRate)],
    tax: { ...prev.tax, discountPercent: 0, reverseCharge: false },
  }
}
