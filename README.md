# Onto proforma invoices

Creates proforma invoices for Onto (Tasteful Labs Private Limited) with Indian GST, a live A4 preview and PDF export.
Everything runs in the browser. The draft is kept in that browser's storage and isn't sent anywhere.

```bash
npm install
npm run dev      # http://localhost:5173
npm test
npm run build    # static site in dist/
```

## How GST is worked out

| Situation | Tax |
|---|---|
| Your state is the place of supply | CGST and SGST, half each (UTGST in Union Territories without a legislature) |
| Another state | IGST |
| SEZ unit or developer | IGST, or none under an LUT |
| Client outside India | IGST, or none under an LUT |
| Reverse charge | Shown, but left out of the total |

The discount is taken off before GST. Tax is rounded to the paisa on each line, so the columns add up to the totals.

The QR code is a UPI payment code with the amount filled in. It isn't a GST e-invoice code: those come from the government's
Invoice Registration Portal, and only for tax invoices. A proforma invoice isn't a tax invoice and can't be used to claim input tax credit.

## Where things are

- `src/lib/gst.ts`: states, GST rates, and GSTIN, CIN, IFSC and UPI checks. Update `GST_RATES` when rates change
- `src/lib/totals.ts`: all the calculations
- `src/lib/checks.ts`: the "things to check" list
- `src/lib/defaults.ts`: default details, colours and invoice numbering
- `src/components/InvoicePreview.tsx`, `src/invoice.css`: the invoice itself. Use hex colours only, because the PDF renderer can't read `oklch()`
