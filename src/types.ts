export const CURRENCIES = ["INR", "USD", "EUR", "GBP", "CAD", "AUD", "JPY", "CHF", "CNY", "SGD", "SAR"] as const
export type Currency = (typeof CURRENCIES)[number]

export interface LineItem {
  id: string
  description: string
  /** HSN code for goods, SAC code for services */
  hsn: string
  quantity: number
  /** Price per unit, before GST */
  price: number
  /** GST rate in percent */
  gstRate: number
}

export interface Company {
  brandName: string
  legalName: string
  address: string
  email: string
  phone: string
  gstin: string
  cin: string
  /** Two-digit GST state code */
  stateCode: string
  /** Letter of Undertaking reference, for exports and SEZ supplies without IGST */
  lutNumber: string
  /** Images are data URLs, or "" when there is none */
  logo: string
  signature: string
}

export interface Client {
  name: string
  address: string
  email: string
  gstin: string
  pan: string
  /** Two-digit GST state code. Ignored when the country isn't India */
  placeOfSupply: string
  /** ISO 3166 country code */
  country: string
  isSez: boolean
}

export interface BankDetails {
  bankName: string
  accountName: string
  accountNumber: string
  ifsc: string
  accountType: string
  swift: string
  upiId: string
}

export interface TaxSettings {
  discountPercent: number
  /** Rate given to newly added items */
  defaultGstRate: number
  /** Zero-rate exports and SEZ supplies under a Letter of Undertaking */
  underLut: boolean
  reverseCharge: boolean
  /** Round an INR total to the nearest rupee */
  roundOff: boolean
}

export interface Theme {
  headerBg: string
  headerText: string
  tableHeaderBg: string
  tableText: string
  signatureBg: string
}

export interface InvoiceData {
  number: string
  /** Dates are YYYY-MM-DD */
  date: string
  dueDate: string
  currency: Currency
  /** INR per unit of the invoice currency; 0 when not given */
  exchangeRate: number
  issuedBy: string
  company: Company
  client: Client
  items: LineItem[]
  bank: BankDetails
  tax: TaxSettings
  theme: Theme
  notes: string
}
