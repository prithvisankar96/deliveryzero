import type { Currency } from "@/types"

export const decimals = (currency: Currency) => (currency === "JPY" ? 0 : 2)

const locale = (currency: Currency) => (currency === "INR" ? "en-IN" : "en-US")

/** With the currency symbol, and lakh/crore grouping for INR: ₹1,23,456.00 */
export function money(amount: number, currency: Currency) {
  return new Intl.NumberFormat(locale(currency), { style: "currency", currency }).format(amount)
}

/** Digits only, for table columns */
export function plain(amount: number, currency: Currency) {
  const d = decimals(currency)
  return new Intl.NumberFormat(locale(currency), { minimumFractionDigits: d, maximumFractionDigits: d }).format(amount)
}

export function currencySymbol(currency: Currency) {
  return new Intl.NumberFormat(locale(currency), { style: "currency", currency }).formatToParts(0).find((p) => p.type === "currency")!.value
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

/** "2026-12-24" to "24 Dec 2026", without time zones getting involved */
export function formatDate(iso: string) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(iso)
  return m ? `${m[3]} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : ""
}

export function toIsoDate(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

const regions = new Intl.DisplayNames("en", { type: "region" })
export const countryName = (code: string) => (code ? (regions.of(code) ?? code) : "")

const ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
  "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
const TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

function words(n: number, scales: [number, string][]): string {
  if (n < 20) return ONES[n]
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? `-${ONES[n % 10]}` : "")
  const [size, name] = scales.find(([s]) => n >= s)!
  return `${words(Math.floor(n / size), scales)} ${name}${n % size ? ` ${words(n % size, scales)}` : ""}`
}

const INDIAN: [number, string][] = [[1e7, "crore"], [1e5, "lakh"], [1e3, "thousand"], [100, "hundred"]]
const WESTERN: [number, string][] = [[1e12, "trillion"], [1e9, "billion"], [1e6, "million"], [1e3, "thousand"], [100, "hundred"]]

/** "Rupees one lakh twenty thousand and fifty paise only", or "USD one hundred and 50/100 only" */
export function amountInWords(amount: number, currency: Currency) {
  const unit = 10 ** decimals(currency)
  const minor = Math.round(amount * unit)
  const whole = Math.floor(minor / unit)
  const part = minor % unit
  const inr = currency === "INR"
  const main = whole ? words(whole, inr ? INDIAN : WESTERN) : "zero"
  const rest = !part ? "" : inr ? ` and ${words(part, INDIAN)} paise` : ` and ${String(part).padStart(2, "0")}/100`
  return `${inr ? "Rupees" : currency} ${main}${rest} only`
}
