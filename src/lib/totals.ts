import type { InvoiceData } from "@/types"
import { findState, supplyType, type Supply } from "./gst"
import { decimals } from "./format"

export interface LineTotal {
  /** quantity x price */
  amount: number
  /** After the invoice discount */
  taxable: number
  rate: number
  tax: number
  /** What the client pays for this line */
  total: number
}

export interface Totals {
  supply: Supply
  /** Export or SEZ supply under an LUT: no GST is charged */
  zeroRated: boolean
  reverseCharge: boolean
  lines: LineTotal[]
  subtotal: number
  discount: number
  taxable: number
  /** One entry per tax and rate, for example CGST 9% */
  taxes: { name: string; rate: number; amount: number }[]
  tax: number
  roundOff: number
  total: number
}

/** Rounds half up, ignoring binary floating-point noise (1.005 x 100 is 100.49999999999999). */
const round = (n: number) => Math.round(Number(n.toPrecision(14)))

/** Works in whole paise (or the currency's smallest unit), so columns always add up. */
export function computeTotals(inv: InvoiceData): Totals {
  const unit = 10 ** decimals(inv.currency)
  const supply = supplyType(inv.company.stateCode, inv.client)
  const zeroRated = (supply === "export" || supply === "sez") && inv.tax.underLut
  const reverseCharge = inv.tax.reverseCharge && inv.client.country === "IN" && !zeroRated
  const keep = 1 - Math.min(Math.max(inv.tax.discountPercent, 0), 100) / 100
  const stateTax = findState(inv.client.placeOfSupply)?.ut ? "UTGST" : "SGST"
  const taxes = new Map<string, { name: string; rate: number; amount: number }>()
  const addTax = (name: string, rate: number, amount: number) => {
    const entry = taxes.get(`${name}${rate}`) ?? { name, rate, amount: 0 }
    entry.amount += amount
    taxes.set(`${name}${rate}`, entry)
  }

  const lines = inv.items.map((item) => {
    const amount = round(item.quantity * item.price * unit)
    const taxable = round(item.quantity * item.price * unit * keep)
    const rate = zeroRated ? 0 : item.gstRate
    let tax: number
    if (supply === "intra") {
      const half = round((taxable * rate) / 200)
      tax = half * 2
      if (rate) {
        addTax("CGST", rate / 2, half)
        addTax(stateTax, rate / 2, half)
      }
    } else {
      tax = round((taxable * rate) / 100)
      if (rate) addTax(supply === "unknown" ? "GST" : "IGST", rate, tax)
    }
    return { amount, taxable, rate, tax, total: reverseCharge ? taxable : taxable + tax }
  })

  const sum = (key: "amount" | "taxable" | "tax" | "total") => lines.reduce((n, l) => n + l[key], 0)
  const exact = sum("total")
  const total = inv.currency === "INR" && inv.tax.roundOff ? round(exact / unit) * unit : exact

  return {
    supply,
    zeroRated,
    reverseCharge,
    lines: lines.map((l) => ({ amount: l.amount / unit, taxable: l.taxable / unit, rate: l.rate, tax: l.tax / unit, total: l.total / unit })),
    subtotal: sum("amount") / unit,
    discount: (sum("amount") - sum("taxable")) / unit,
    taxable: sum("taxable") / unit,
    taxes: [...taxes.values()].sort((a, b) => a.rate - b.rate).map((t) => ({ ...t, amount: t.amount / unit })),
    tax: sum("tax") / unit,
    roundOff: (total - exact) / unit,
    total: total / unit,
  }
}
