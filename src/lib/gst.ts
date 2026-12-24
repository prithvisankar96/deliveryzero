/** Indian GST reference data and identifier checks. */

/** `ut`: a Union Territory without its own legislature, where UTGST replaces SGST. */
export const STATES: { code: string; name: string; ut?: true }[] = [
  { code: "35", name: "Andaman and Nicobar Islands", ut: true },
  { code: "37", name: "Andhra Pradesh" },
  { code: "12", name: "Arunachal Pradesh" },
  { code: "18", name: "Assam" },
  { code: "10", name: "Bihar" },
  { code: "04", name: "Chandigarh", ut: true },
  { code: "22", name: "Chhattisgarh" },
  { code: "26", name: "Dadra and Nagar Haveli and Daman and Diu", ut: true },
  { code: "07", name: "Delhi" },
  { code: "30", name: "Goa" },
  { code: "24", name: "Gujarat" },
  { code: "06", name: "Haryana" },
  { code: "02", name: "Himachal Pradesh" },
  { code: "01", name: "Jammu and Kashmir" },
  { code: "20", name: "Jharkhand" },
  { code: "29", name: "Karnataka" },
  { code: "32", name: "Kerala" },
  { code: "38", name: "Ladakh", ut: true },
  { code: "31", name: "Lakshadweep", ut: true },
  { code: "23", name: "Madhya Pradesh" },
  { code: "27", name: "Maharashtra" },
  { code: "14", name: "Manipur" },
  { code: "17", name: "Meghalaya" },
  { code: "15", name: "Mizoram" },
  { code: "13", name: "Nagaland" },
  { code: "21", name: "Odisha" },
  { code: "34", name: "Puducherry" },
  { code: "03", name: "Punjab" },
  { code: "08", name: "Rajasthan" },
  { code: "11", name: "Sikkim" },
  { code: "33", name: "Tamil Nadu" },
  { code: "36", name: "Telangana" },
  { code: "16", name: "Tripura" },
  { code: "09", name: "Uttar Pradesh" },
  { code: "05", name: "Uttarakhand" },
  { code: "19", name: "West Bengal" },
  { code: "97", name: "Other Territory", ut: true },
]

export const GST_RATES = [0, 0.25, 1.5, 3, 5, 18, 40]

export const findState = (code: string) => STATES.find((s) => s.code === code)

/** "Karnataka (29)", or "" for an unknown code */
export function stateLabel(code: string) {
  const s = findState(code)
  return s ? `${s.name} (${s.code})` : ""
}

const BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

/** Checks the layout, the state code and the check digit (the 15th character). */
export function isValidGstin(gstin: string) {
  if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z][A-Z0-9][A-Z0-9]$/.test(gstin) || !findState(gstin.slice(0, 2))) return false
  let sum = 0
  for (let i = 0; i < 14; i++) {
    const product = BASE36.indexOf(gstin[i]) * (i % 2 ? 2 : 1)
    sum += Math.floor(product / 36) + (product % 36)
  }
  return BASE36[(36 - (sum % 36)) % 36] === gstin[14]
}

export const panFromGstin = (gstin: string) => (isValidGstin(gstin) ? gstin.slice(2, 12) : "")
export const isValidPan = (v: string) => /^[A-Z]{5}\d{4}[A-Z]$/.test(v)
export const isValidCin = (v: string) => /^[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$/.test(v)
export const isValidIfsc = (v: string) => /^[A-Z]{4}0[A-Z0-9]{6}$/.test(v)
export const isValidHsn = (v: string) => /^(\d{4}|\d{6}|\d{8})$/.test(v)
export const isValidUpiId = (v: string) => /^[a-zA-Z0-9._-]{2,256}@[a-zA-Z][a-zA-Z0-9.-]{1,63}$/.test(v)

export type Supply = "intra" | "inter" | "export" | "sez" | "unknown"

/** Which GST applies, from where the supplier is and where the supply is made. */
export function supplyType(supplierState: string, client: { country: string; isSez: boolean; placeOfSupply: string }): Supply {
  if (client.country !== "IN") return "export"
  if (client.isSez) return "sez" // always inter-state: IGST Act s.7(5)
  if (!supplierState || !client.placeOfSupply) return "unknown"
  return supplierState === client.placeOfSupply ? "intra" : "inter"
}
