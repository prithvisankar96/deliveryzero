import type { InvoiceData } from "@/types"
import { isValidUpiId } from "./gst"

/** Longest reference UPI apps accept */
const NOTE_LIMIT = 50

/**
 * The payment link inside the QR code (NPCI's UPI deep link format), or "" when a UPI payment isn't possible.
 * Spaces must be %20: some UPI apps show the "+" that URLSearchParams would write.
 */
export function upiLink(inv: InvoiceData, total: number) {
  const id = inv.bank.upiId.trim()
  if (inv.currency !== "INR" || inv.client.country !== "IN" || !isValidUpiId(id) || total <= 0) return ""
  const params = {
    pn: inv.bank.accountName || inv.company.legalName || inv.company.brandName,
    am: total.toFixed(2),
    cu: "INR",
    tn: `Proforma ${inv.number}`.slice(0, NOTE_LIMIT),
  }
  return `upi://pay?pa=${id}&${Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&")}`
}
