import { Plus, RotateCcw, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { InvoiceActions } from "@/hooks/useInvoice"
import { countryCodes } from "@/lib/countries"
import { DEFAULT_THEME } from "@/lib/defaults"
import { countryName, currencySymbol, money } from "@/lib/format"
import { GST_RATES, isValidCin, isValidGstin, isValidHsn, isValidIfsc, isValidPan, isValidUpiId, STATES } from "@/lib/gst"
import type { Totals } from "@/lib/totals"
import { CURRENCIES, type Currency, type InvoiceData } from "@/types"
import { AreaField, ColorField, ImageField, NumberField, SelectField, SwitchField, TextField } from "./fields"

export interface SectionProps { invoice: InvoiceData; totals: Totals; actions: InvoiceActions }

/** Errors wait until something has been typed, so an empty form isn't covered in red. */
const invalid = (value: string, valid: (v: string) => boolean, message: string) => (value && !valid(value) ? message : undefined)
const gstinError = (v: string) => (v.length < 15 ? (v ? `${v.length} of 15 characters` : undefined) : invalid(v, isValidGstin, "This GSTIN isn't valid. Check for a typing mistake"))

const stateOptions = [<option key="" value="">Choose a state</option>, ...STATES.map((s) => <option key={s.code} value={s.code}>{s.name} ({s.code})</option>)]
const rateOptions = GST_RATES.map((r) => <option key={r} value={r}>{r}%</option>)
const currencyNames = new Intl.DisplayNames("en", { type: "currency" })

export function DetailsSection({ invoice, actions: { update } }: SectionProps) {
  return (
    <>
      <TextField id="number" label="Invoice number" value={invoice.number} maxLength={40} onChange={(number) => update({ number })} />
      <SelectField id="currency" label="Currency" value={invoice.currency} onChange={(c) => update({ currency: c as Currency, exchangeRate: 0 })}>
        {CURRENCIES.map((c) => <option key={c} value={c}>{c} ({currencyNames.of(c)})</option>)}
      </SelectField>
      <TextField id="date" label="Invoice date" type="date" value={invoice.date} onChange={(date) => update({ date })} />
      <TextField id="dueDate" label="Due date" type="date" value={invoice.dueDate} onChange={(dueDate) => update({ dueDate })}
        error={invoice.dueDate && invoice.dueDate < invoice.date ? "Before the invoice date" : undefined} />
      {invoice.currency !== "INR" && (
        <NumberField id="exchangeRate" wide label={`Rupees per ${invoice.currency} (optional)`} value={invoice.exchangeRate} onChange={(exchangeRate) => update({ exchangeRate })}
          hint="Adds the total in rupees to the invoice" />
      )}
      <TextField id="issuedBy" wide label="Issued by" placeholder="Name of the person issuing it" value={invoice.issuedBy} onChange={(issuedBy) => update({ issuedBy })} />
    </>
  )
}

export function CompanySection({ invoice, totals, actions: { updateGroup } }: SectionProps) {
  const c = invoice.company
  const t = invoice.theme
  const set = (patch: Partial<typeof c>) => updateGroup("company", patch)
  const color = (key: keyof typeof t, label: string) => <ColorField label={label} value={t[key]} onChange={(v) => updateGroup("theme", { [key]: v })} />
  return (
    <>
      <TextField id="company-legal" label="Legal name" value={c.legalName} onChange={(legalName) => set({ legalName })} />
      <TextField id="company-brand" label="Brand name" value={c.brandName} onChange={(brandName) => set({ brandName })} />
      <AreaField id="company-address" wide label="Registered address" value={c.address} onChange={(address) => set({ address })} />
      <TextField id="company-gstin" wide label="GSTIN" upper maxLength={15} value={c.gstin} error={gstinError(c.gstin)} hint="Sets your state, and adds your PAN to the invoice"
        onChange={(gstin) => set(isValidGstin(gstin) ? { gstin, stateCode: gstin.slice(0, 2) } : { gstin })} />
      <SelectField id="company-state" label="State" value={c.stateCode} onChange={(stateCode) => set({ stateCode })}>{stateOptions}</SelectField>
      <TextField id="company-cin" label="CIN" upper maxLength={21} value={c.cin} onChange={(cin) => set({ cin })} error={c.cin.length === 21 ? invalid(c.cin, isValidCin, "This CIN isn't valid") : undefined} />
      <TextField id="company-email" label="Email" type="email" value={c.email} onChange={(email) => set({ email })} />
      <TextField id="company-phone" label="Phone" type="tel" value={c.phone} onChange={(phone) => set({ phone })} />
      {(totals.supply === "export" || totals.supply === "sez") && (
        <TextField id="company-lut" wide label="LUT number (ARN)" value={c.lutNumber} onChange={(lutNumber) => set({ lutNumber })} hint="Lets you export or supply an SEZ without charging IGST. Renewed each financial year" />
      )}
      <ImageField id="company-logo" label="Logo" value={c.logo} onChange={(logo) => set({ logo })} background={t.headerBg} />
      <ImageField id="company-signature" label="Signature or stamp" value={c.signature} onChange={(signature) => set({ signature })} background={t.signatureBg} />
      <fieldset className="col-span-2 grid gap-3">
        <legend className="mb-3 text-sm font-medium">Invoice colours</legend>
        <div className="grid grid-cols-2 gap-3">
          {color("headerBg", "Header")}
          {color("headerText", "Header text")}
          {color("tableHeaderBg", "Table header")}
          {color("tableText", "Table text")}
          {color("signatureBg", "Signature area")}
        </div>
        {JSON.stringify(t) !== JSON.stringify(DEFAULT_THEME) && (
          <Button type="button" variant="ghost" size="sm" className="justify-self-start" onClick={() => updateGroup("theme", DEFAULT_THEME)}><RotateCcw />Reset colours</Button>
        )}
      </fieldset>
    </>
  )
}

export function ClientSection({ invoice, actions: { updateGroup } }: SectionProps) {
  const c = invoice.client
  const set = (patch: Partial<typeof c>) => updateGroup("client", patch)
  const inIndia = c.country === "IN"
  return (
    <>
      <TextField id="client-name" wide label="Client name" value={c.name} onChange={(name) => set({ name })} />
      <AreaField id="client-address" wide label="Address" value={c.address} onChange={(address) => set({ address })} />
      <TextField id="client-email" label="Email" type="email" value={c.email} onChange={(email) => set({ email })} />
      <SelectField id="client-country" label="Country of supply" value={c.country} onChange={(country) => set({ country })}>
        {countryCodes.map((code) => <option key={code} value={code}>{countryName(code)}</option>)}
      </SelectField>
      {inIndia ? (
        <>
          <TextField id="client-gstin" label="GSTIN" upper maxLength={15} value={c.gstin} error={gstinError(c.gstin)} hint="Leave empty if unregistered"
            onChange={(gstin) => set(isValidGstin(gstin) ? { gstin, placeOfSupply: gstin.slice(0, 2) } : { gstin })} />
          <TextField id="client-pan" label="PAN" upper maxLength={10} value={c.pan} onChange={(pan) => set({ pan })} placeholder={isValidGstin(c.gstin) ? c.gstin.slice(2, 12) : undefined}
            error={c.pan.length === 10 ? invalid(c.pan, isValidPan, "This PAN isn't valid") : undefined} />
          <SelectField id="client-pos" wide label="Place of supply" value={c.placeOfSupply} onChange={(placeOfSupply) => set({ placeOfSupply })}
            hint="Usually the state in the client's GSTIN">{stateOptions}</SelectField>
          <SwitchField id="client-sez" label="Client is an SEZ unit or developer" checked={c.isSez} onChange={(isSez) => set({ isSez })} />
        </>
      ) : <p className="col-span-2 text-sm text-muted-foreground">Treated as an export, with the place of supply outside India. If the place of supply is actually in India, set the country to India and choose the state.</p>}
    </>
  )
}

export function ItemsSection({ invoice, totals, actions: { updateItem, addItem, removeItem } }: SectionProps) {
  const symbol = currencySymbol(invoice.currency)
  return (
    <div className="col-span-2 grid gap-5">
      {invoice.items.map((item, i) => {
        const id = `item-${item.id}`
        return (
          <div key={item.id} role="group" aria-label={`Item ${i + 1}`} className="grid grid-cols-6 items-start gap-3 border-b pb-5">
            <div className="col-span-6 flex items-start gap-3">
              <span className="w-4 pt-7.5 text-sm text-muted-foreground tabular-nums" aria-hidden>{i + 1}</span>
              <div className="flex-1"><AreaField id={`${id}-description`} label="Description" rows={1} value={item.description} onChange={(description) => updateItem(item.id, { description })} /></div>
              <Button type="button" variant="ghost" size="icon" className="mt-5 text-muted-foreground" disabled={invoice.items.length === 1} aria-label={`Remove item ${i + 1}`} onClick={() => removeItem(item.id)}><Trash2 /></Button>
            </div>
            <div className="col-span-3 pl-7"><TextField id={`${id}-hsn`} label="HSN or SAC" inputMode="numeric" maxLength={8} value={item.hsn} onChange={(v) => updateItem(item.id, { hsn: v.replace(/\D/g, "") })}
              error={item.hsn.length > 4 ? invalid(item.hsn, isValidHsn, "4, 6 or 8 digits") : undefined} /></div>
            <div className="col-span-3"><SelectField id={`${id}-gst`} label="GST rate" value={String(item.gstRate)} onChange={(v) => updateItem(item.id, { gstRate: Number(v) })}>{rateOptions}</SelectField></div>
            <div className="col-span-3 pl-7 sm:col-span-2"><NumberField id={`${id}-quantity`} label="Quantity" value={item.quantity} onChange={(quantity) => updateItem(item.id, { quantity })} /></div>
            <div className="col-span-3 sm:col-span-2"><NumberField id={`${id}-price`} label={`Price (${symbol})`} value={item.price} onChange={(price) => updateItem(item.id, { price })} /></div>
            <div className="col-span-6 flex justify-between gap-1.5 pl-7 sm:col-span-2 sm:grid sm:justify-stretch sm:pl-0 sm:text-right">
              <span className="text-sm leading-none font-medium">Amount</span>
              <span className="text-sm tabular-nums sm:pt-2">{money(totals.lines[i].amount, invoice.currency)}</span>
            </div>
          </div>
        )
      })}
      <Button type="button" variant="outline" className="justify-self-start" onClick={addItem}><Plus />Add item</Button>
    </div>
  )
}

export function BankSection({ invoice, totals, actions: { updateGroup } }: SectionProps) {
  const b = invoice.bank
  const set = (patch: Partial<typeof b>) => updateGroup("bank", patch)
  const upiHint = invoice.currency !== "INR" || invoice.client.country !== "IN" ? "The QR code only appears on rupee invoices to clients in India"
    : totals.total > 100_000 ? "Many UPI payments are capped at ₹1 lakh a day, so this client may need to pay by bank transfer"
    : "Adds a QR code with the amount filled in"
  return (
    <>
      <TextField id="bank-name" label="Bank name" value={b.bankName} onChange={(bankName) => set({ bankName })} />
      <SelectField id="bank-type" label="Account type" value={b.accountType} onChange={(accountType) => set({ accountType })}>
        {["Current", "Savings", "EEFC", "Cash credit"].map((x) => <option key={x}>{x}</option>)}
      </SelectField>
      <TextField id="bank-account-name" wide label="Account name" value={b.accountName} onChange={(accountName) => set({ accountName })} />
      <TextField id="bank-number" label="Account number" autoComplete="off" value={b.accountNumber} onChange={(accountNumber) => set({ accountNumber })} />
      <TextField id="bank-ifsc" label="IFSC code" upper maxLength={11} value={b.ifsc} onChange={(ifsc) => set({ ifsc })} error={b.ifsc.length === 11 ? invalid(b.ifsc, isValidIfsc, "This IFSC isn't valid") : undefined} />
      {(invoice.currency !== "INR" || invoice.client.country !== "IN") && (
        <TextField id="bank-swift" wide label="SWIFT/BIC code" upper maxLength={11} value={b.swift} onChange={(swift) => set({ swift })} hint="For payments from abroad" />
      )}
      <TextField id="bank-upi" wide label="UPI ID" placeholder="name@bank" autoComplete="off" value={b.upiId} onChange={(upiId) => set({ upiId })} hint={upiHint}
        error={b.upiId.includes("@") && !b.upiId.endsWith("@") ? invalid(b.upiId.trim(), isValidUpiId, "This UPI ID isn't valid") : undefined} />
    </>
  )
}

const EXPLAIN: Record<Totals["supply"], string> = {
  intra: "You and the place of supply are in the same state, so GST is split equally into CGST and SGST (UTGST in some Union Territories).",
  inter: "The place of supply is in another state, so IGST applies.",
  export: "The client is outside India, so this is an export.",
  sez: "Supplies to an SEZ always count as inter-state.",
  unknown: "Choose your state and the place of supply to split GST into CGST and SGST, or IGST.",
}

export function TaxSection({ invoice, totals, actions: { updateGroup, setAllRates } }: SectionProps) {
  const t = invoice.tax
  const set = (patch: Partial<typeof t>) => updateGroup("tax", patch)
  const overseasOrSez = totals.supply === "export" || totals.supply === "sez"
  const mixed = invoice.items.some((i) => i.gstRate !== t.defaultGstRate)
  return (
    <>
      <NumberField id="tax-discount" label="Discount (%)" value={t.discountPercent} max={100} onChange={(discountPercent) => set({ discountPercent })} hint="Taken off before GST" />
      <SelectField id="tax-rate" label="Default GST rate" value={String(t.defaultGstRate)} onChange={(v) => set({ defaultGstRate: Number(v) })} hint="Used for new items">{rateOptions}</SelectField>
      {mixed && <Button type="button" variant="outline" size="sm" className="col-span-2 justify-self-start" onClick={() => setAllRates(t.defaultGstRate)}>Use {t.defaultGstRate}% for every item</Button>}
      <p className="col-span-2 rounded-md bg-muted px-3 py-2.5 text-sm">{EXPLAIN[totals.supply]}</p>
      {overseasOrSez
        ? <SwitchField id="tax-lut" label="Supply under LUT, without IGST" hint="Turn off if you pay IGST and claim it back" checked={t.underLut} onChange={(underLut) => set({ underLut })} />
        : null}
      {invoice.client.country === "IN" && !totals.zeroRated && (
        <SwitchField id="tax-rcm" label="Reverse charge" hint="The client pays the GST to the government, so it's left out of the total" checked={t.reverseCharge} onChange={(reverseCharge) => set({ reverseCharge })} />
      )}
      {invoice.currency === "INR" && <SwitchField id="tax-round" label="Round the total to the nearest rupee" checked={t.roundOff} onChange={(roundOff) => set({ roundOff })} />}
    </>
  )
}

export function NotesSection({ invoice, actions: { update } }: SectionProps) {
  return <AreaField id="notes" wide rows={4} label="Notes and payment terms" value={invoice.notes} onChange={(notes) => update({ notes })} placeholder="50% in advance, the rest on delivery" />
}
