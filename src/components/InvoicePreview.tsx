import type { Ref } from "react"
import { useQrCode } from "@/hooks/useQrCode"
import { amountInWords, countryName, formatDate, money, plain } from "@/lib/format"
import { panFromGstin, stateLabel } from "@/lib/gst"
import type { Totals } from "@/lib/totals"
import { upiLink } from "@/lib/upi"
import type { InvoiceData } from "@/types"

const TERMS = [
  "This is a proforma invoice, issued before supply. It is not a tax invoice under section 31 of the CGST Act, 2017, and can't be used to claim input tax credit.",
  "A tax invoice will be issued for the supply as GST law requires.",
  "Please quote the invoice number with your payment.",
]

/** Statements modelled on rule 46 of the CGST Rules, 2017 */
function endorsement({ supply, zeroRated }: Totals) {
  if (supply === "export") {
    return zeroRated
      ? "Supply meant for export under bond or letter of undertaking without payment of integrated tax"
      : "Supply meant for export on payment of integrated tax"
  }
  if (supply === "sez") {
    return `Supply to SEZ unit or SEZ developer for authorised operations ${zeroRated ? "under bond or letter of undertaking without payment of integrated tax" : "on payment of integrated tax"}`
  }
  return ""
}

function Detail({ label, value }: { label: string; value: string }) {
  return value ? <p><span className="soft">{label}</span> {value}</p> : null
}

export function InvoicePreview({ invoice, totals, ref }: { invoice: InvoiceData; totals: Totals; ref?: Ref<HTMLDivElement> }) {
  const { company, client, bank, theme, currency } = invoice
  const inIndia = client.country === "IN"
  const qr = useQrCode(upiLink(invoice, totals.total))
  const note = endorsement(totals)
  const tableHead = { background: theme.tableHeaderBg, color: theme.tableText }
  const bankRows = [
    ["Bank", bank.bankName], ["Account name", bank.accountName], ["Account number", bank.accountNumber], ["Account type", bank.accountNumber && bank.accountType],
    ["IFSC", bank.ifsc], ["SWIFT/BIC", inIndia && currency === "INR" ? "" : bank.swift], ["UPI ID", qr ? bank.upiId : ""],
  ].filter(([, v]) => v)
  const contact = [company.email, company.phone].filter(Boolean).join(" or ")

  return (
    <div className="invoice" ref={ref}>
      <header className="inv-head" style={{ background: theme.headerBg, color: theme.headerText }}>
        <h1>Proforma Invoice</h1>
        {company.logo ? <img src={company.logo} alt={company.brandName || company.legalName} /> : <div className="wordmark">{company.brandName || company.legalName}</div>}
      </header>

      <section className="inv-three">
        <div><p className="soft">Invoice number</p><p className="strong">{invoice.number || "–"}</p></div>
        <div><p className="soft">Invoice date</p><p className="strong">{formatDate(invoice.date) || "–"}</p></div>
        <div><p className="soft">Due date</p><p className="strong">{formatDate(invoice.dueDate) || "–"}</p></div>
      </section>

      <section className="inv-two">
        <div>
          <h2>Billed by</h2>
          <p className="name">{company.legalName || company.brandName || "–"}</p>
          <p className="lines">{company.address}</p>
          <Detail label="State" value={stateLabel(company.stateCode)} />
          <Detail label="GSTIN" value={company.gstin} />
          <Detail label="PAN" value={panFromGstin(company.gstin)} />
          <Detail label="CIN" value={company.cin} />
          {totals.zeroRated && <Detail label="LUT" value={company.lutNumber} />}
        </div>
        <div>
          <h2>Billed to</h2>
          <p className="name">{client.name || "–"}</p>
          <p className="lines">{client.address}</p>
          <Detail label="Email" value={client.email} />
          {inIndia && <Detail label="GSTIN" value={client.gstin} />}
          {inIndia && <Detail label="PAN" value={client.pan || panFromGstin(client.gstin)} />}
        </div>
      </section>

      <section className="inv-supply">
        <Detail label="Place of supply" value={inIndia ? stateLabel(client.placeOfSupply) || "–" : "Outside India (96)"} />
        <Detail label="Country of supply" value={countryName(client.country)} />
        <Detail label="Reverse charge" value={totals.reverseCharge ? "Yes" : "No"} />
      </section>

      <table className="inv-table">
        <colgroup>
          <col style={{ width: "5%" }} /><col /><col style={{ width: "9%" }} /><col style={{ width: "7%" }} /><col style={{ width: "12.5%" }} />
          <col style={{ width: "13%" }} /><col style={{ width: "7%" }} /><col style={{ width: "11.5%" }} /><col style={{ width: "14.5%" }} />
        </colgroup>
        <thead style={tableHead}>
          <tr>
            <th>#</th><th className="left">Description</th><th className="left">HSN/SAC</th><th>Qty.</th><th>Price</th>
            <th>Taxable value</th><th>GST %</th><th>GST</th><th>Amount ({currency})</th>
          </tr>
        </thead>
        <tbody style={{ color: theme.tableText }}>
          {invoice.items.map((item, i) => {
            const line = totals.lines[i]
            return (
              <tr key={item.id}>
                <td>{i + 1}</td>
                <td className="left lines">{item.description || "–"}</td>
                <td className="left">{item.hsn}</td>
                <td>{item.quantity}</td>
                <td>{plain(item.price, currency)}</td>
                <td>{plain(line.taxable, currency)}</td>
                <td>{line.rate}%</td>
                <td>{plain(line.tax, currency)}</td>
                <td>{plain(line.total, currency)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <section className="inv-sum keep-together">
        <div>
          <p className="soft">Total in words</p>
          <p>{amountInWords(totals.total, currency)}</p>
          {note && <p style={{ marginTop: 10 }}>{note}.</p>}
          {totals.reverseCharge && <p style={{ marginTop: 10 }}>GST of {money(totals.tax, currency)} is payable by the recipient under reverse charge, and isn't included in the total.</p>}
        </div>
        <table className="inv-totals">
          <tbody>
            <tr><td>Sub total</td><td>{money(totals.subtotal, currency)}</td></tr>
            {totals.discount > 0 && <tr><td>Discount ({invoice.tax.discountPercent}%)</td><td>−{money(totals.discount, currency)}</td></tr>}
            <tr><td>Taxable amount</td><td>{money(totals.taxable, currency)}</td></tr>
            {!totals.reverseCharge && totals.taxes.map((t) => (
              <tr key={t.name + t.rate}><td>{t.name} ({t.rate}%)</td><td>{money(t.amount, currency)}</td></tr>
            ))}
            {totals.zeroRated && <tr><td>IGST (zero-rated)</td><td>{money(0, currency)}</td></tr>}
            {totals.roundOff !== 0 && <tr><td>Round off</td><td>{totals.roundOff < 0 ? "−" : ""}{money(Math.abs(totals.roundOff), currency)}</td></tr>}
            <tr className="before-grand"><td /><td /></tr>
            <tr className="grand"><td>{totals.reverseCharge ? "Total (excl. GST)" : "Total (incl. GST)"}</td><td>{money(totals.total, currency)}</td></tr>
            {currency !== "INR" && invoice.exchangeRate > 0 && (
              <tr><td className="soft">At ₹{invoice.exchangeRate} per {currency}</td><td className="soft">{money(totals.total * invoice.exchangeRate, "INR")}</td></tr>
            )}
          </tbody>
        </table>
      </section>

      <section className="inv-pay keep-together">
        <div>
          <h2>Bank and payment details</h2>
          <table className="inv-bank"><tbody>{bankRows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody></table>
        </div>
        {qr && <div className="inv-qr"><img src={qr} alt="UPI payment QR code" /><p>Scan to pay by UPI</p></div>}
      </section>

      {invoice.notes.trim() && (
        <section className="inv-text keep-together"><h2>Additional notes</h2><p className="lines">{invoice.notes.trim()}</p></section>
      )}

      <section className="inv-foot keep-together">
        <div>
          <h2>Terms and conditions</h2>
          <ol>{TERMS.map((t, i) => <li key={t}><span>{i + 1}.</span><span>{t}</span></li>)}</ol>
          {contact && <p className="gap">For questions about this invoice, contact {contact}.</p>}
          {invoice.issuedBy && <p className="gap"><span className="soft">Issued by</span> <span className="strong">{invoice.issuedBy}</span></p>}
        </div>
        <div className="inv-sign" style={{ background: theme.signatureBg }}>
          <p>For {company.legalName || company.brandName}</p>
          <div className="space">{company.signature && <img src={company.signature} alt="Signature or stamp" />}</div>
          <p className="soft">Authorised signatory</p>
        </div>
      </section>
    </div>
  )
}
