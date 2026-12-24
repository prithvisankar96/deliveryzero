import { describe, expect, it } from "vitest"
import { findIssues } from "@/lib/checks"
import { blankInvoice, financialYear, followingInvoice, newItem, nextNumber } from "@/lib/defaults"
import { amountInWords, formatDate, money } from "@/lib/format"
import { isValidCin, isValidGstin, isValidIfsc, isValidUpiId, panFromGstin } from "@/lib/gst"
import { pdfFilename } from "@/lib/pdf"
import { computeTotals } from "@/lib/totals"
import { upiLink } from "@/lib/upi"
import type { InvoiceData } from "@/types"

const TODAY = new Date(2026, 11, 24)

function invoice(lines: [qty: number, price: number, rate: number][], change?: (i: InvoiceData) => void) {
  const inv = blankInvoice(TODAY)
  inv.company.stateCode = "29"
  inv.client.placeOfSupply = "29"
  inv.items = lines.map(([quantity, price, gstRate]) => ({ ...newItem(gstRate), quantity, price }))
  change?.(inv)
  return computeTotals(inv)
}

describe("GST", () => {
  it("splits into CGST and SGST within a state", () => {
    const t = invoice([[2, 5000, 18]])
    expect(t.taxes).toEqual([{ name: "CGST", rate: 9, amount: 900 }, { name: "SGST", rate: 9, amount: 900 }])
    expect(t.total).toBe(11800)
  })
  it("charges IGST between states", () => {
    const t = invoice([[1, 1000, 5]], (i) => { i.client.placeOfSupply = "27" })
    expect(t.taxes).toEqual([{ name: "IGST", rate: 5, amount: 50 }])
  })
  it("charges UTGST in a Union Territory without a legislature, but SGST in Delhi", () => {
    const within = (code: string) => invoice([[1, 1000, 18]], (i) => { i.company.stateCode = i.client.placeOfSupply = code }).taxes[1].name
    expect(within("04")).toBe("UTGST")
    expect(within("07")).toBe("SGST")
  })
  it("charges no GST on exports under an LUT, and IGST without one", () => {
    const abroad = (underLut: boolean) => invoice([[1, 1000, 18]], (i) => { i.client.country = "US"; i.currency = "USD"; i.tax.underLut = underLut })
    expect(abroad(true)).toMatchObject({ zeroRated: true, tax: 0, total: 1000, taxes: [] })
    expect(abroad(false)).toMatchObject({ zeroRated: false, tax: 180, total: 1180 })
  })
  it("treats an SEZ in the same state as inter-state", () => {
    const t = invoice([[1, 1000, 18]], (i) => { i.client.isSez = true; i.tax.underLut = false })
    expect(t.taxes[0].name).toBe("IGST")
  })
  it("leaves GST out of the total under reverse charge", () => {
    expect(invoice([[1, 1000, 18]], (i) => { i.tax.reverseCharge = true })).toMatchObject({ tax: 180, total: 1000 })
  })
  it("applies the discount before GST, and lists each rate", () => {
    const t = invoice([[1, 1000, 18], [1, 1000, 5]], (i) => { i.tax.discountPercent = 10; i.client.placeOfSupply = "27" })
    expect(t).toMatchObject({ subtotal: 2000, discount: 200, taxable: 1800, tax: 207, total: 2007 })
    expect(t.taxes.map((x) => [x.rate, x.amount])).toEqual([[5, 45], [18, 162]])
  })
  it("adds up to the paisa for awkward amounts", () => {
    for (let n = 0; n < 500; n++) {
      const t = invoice([[(n % 7) + 0.5, n * 1.37 + 0.01, 18], [3, n * 0.333, 5], [1, 1.005, 0.25]], (i) => {
        i.tax.discountPercent = n % 40
        i.client.placeOfSupply = n % 2 ? "29" : "27"
      })
      const paise = (x: number) => Math.round(x * 100)
      const sum = (xs: number[]) => xs.reduce((a, b) => a + paise(b), 0)
      expect(paise(t.subtotal) - paise(t.discount)).toBe(paise(t.taxable))
      expect(sum(t.taxes.map((x) => x.amount))).toBe(paise(t.tax))
      expect(sum(t.lines.map((l) => l.total))).toBe(paise(t.taxable) + paise(t.tax))
      expect(paise(t.taxable) + paise(t.tax) + paise(t.roundOff)).toBe(paise(t.total))
      expect(paise(t.total) % 100).toBe(0)
    }
  })
  it("rounds half a paisa up despite floating point", () => {
    expect(invoice([[1, 1.005, 0]]).subtotal).toBe(1.01)
  })
  it("uses whole yen", () => {
    expect(invoice([[1, 99, 18]], (i) => { i.currency = "JPY"; i.client.placeOfSupply = "27" })).toMatchObject({ tax: 18, total: 117 })
  })
})

describe("identifiers", () => {
  it("checks a GSTIN's check digit", () => {
    expect(isValidGstin("27AAPFU0939F1ZV")).toBe(true)
    expect(isValidGstin("27AAPFU0939F1ZW")).toBe(false)
    expect(isValidGstin("72AAPFU0939F1ZV")).toBe(false)
    expect(panFromGstin("27AAPFU0939F1ZV")).toBe("AAPFU0939F")
  })
  it("checks CIN, IFSC and UPI layouts", () => {
    expect(isValidCin("U72900KA2020PTC123456")).toBe(true)
    expect(isValidCin("72900KA2020PTC123456")).toBe(false)
    expect(isValidIfsc("HDFC0001234")).toBe(true)
    expect(isValidIfsc("HDFC1001234")).toBe(false)
    expect(isValidUpiId("onto@hdfcbank")).toBe(true)
    expect(isValidUpiId("onto")).toBe(false)
  })
})

describe("text", () => {
  it("writes amounts in words", () => {
    expect(amountInWords(12345678.5, "INR")).toBe("Rupees one crore twenty-three lakh forty-five thousand six hundred seventy-eight and fifty paise only")
    expect(amountInWords(0, "INR")).toBe("Rupees zero only")
    expect(amountInWords(1200000.05, "USD")).toBe("USD one million two hundred thousand and 05/100 only")
    expect(amountInWords(125000000000, "INR")).toBe("Rupees twelve thousand five hundred crore only")
  })
  it("formats money and dates", () => {
    expect(money(1234567.5, "INR")).toBe("₹12,34,567.50")
    expect(money(1234567, "JPY")).toBe("¥1,234,567")
    expect(formatDate("2026-04-01")).toBe("01 Apr 2026")
  })
  it("makes a safe PDF file name", () => {
    expect(pdfFilename("PI/26-27/001")).toBe("Invoice_PI-26-27-001.pdf")
    expect(pdfFilename("")).toBe("Invoice_draft.pdf")
  })
})

describe("numbering", () => {
  it("follows the April to March financial year", () => {
    expect(financialYear(new Date(2027, 2, 31))).toBe("26-27")
    expect(financialYear(new Date(2027, 3, 1))).toBe("27-28")
  })
  it("counts up, and restarts each year", () => {
    expect(nextNumber("PI/26-27/009", TODAY)).toBe("PI/26-27/010")
    expect(nextNumber("PI/25-26/112", TODAY)).toBe("PI/26-27/001")
    expect(nextNumber("INV-7", TODAY)).toBe("INV-8")
    expect(nextNumber("draft", TODAY)).toBe("PI/26-27/001")
  })
  it("keeps your details and clears the client's", () => {
    const inv = blankInvoice(TODAY)
    inv.client.name = "Acme"
    inv.company.gstin = "27AAPFU0939F1ZV"
    inv.tax.discountPercent = 10
    const next = followingInvoice(inv, TODAY)
    expect(next).toMatchObject({ number: "PI/26-27/002", client: { name: "" }, company: { gstin: "27AAPFU0939F1ZV" }, tax: { discountPercent: 0 } })
  })
})

describe("UPI link", () => {
  const paying = (change?: (i: InvoiceData) => void) => {
    const inv = blankInvoice(TODAY)
    inv.bank.upiId = "onto@hdfcbank"
    change?.(inv)
    return upiLink(inv, 11800)
  }
  it("carries the payee, amount and reference", () => {
    expect(paying()).toBe("upi://pay?pa=onto@hdfcbank&pn=Tasteful%20Labs%20Private%20Limited&am=11800.00&cu=INR&tn=Proforma%20PI%2F26-27%2F001")
  })
  it("is left out when UPI can't be used", () => {
    expect(paying((i) => { i.currency = "USD" })).toBe("")
    expect(paying((i) => { i.client.country = "US" })).toBe("")
    expect(paying((i) => { i.bank.upiId = "onto" })).toBe("")
  })
})

it("lists what's missing, and nothing once it's filled in", () => {
  const inv = blankInvoice(TODAY)
  expect(findIssues(inv).map((i) => i.field)).toContain("company-gstin")
  Object.assign(inv.company, { address: "Mumbai", gstin: "27AAPFU0939F1ZV", stateCode: "27" })
  Object.assign(inv.client, { name: "Acme", address: "Pune", placeOfSupply: "27" })
  Object.assign(inv.items[0], { description: "Design", hsn: "998391", price: 100 })
  inv.bank.accountNumber = "123"
  expect(findIssues(inv)).toEqual([])
})
