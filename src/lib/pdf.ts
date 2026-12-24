export const PAGE_MARGIN_MM = 12

/** Invoice_PI-26-27-001.pdf: slashes aren't allowed in file names. */
export const pdfFilename = (number: string) => `Invoice_${number.trim().replace(/[^\w.-]+/g, "-") || "draft"}.pdf`

export async function exportPdf(element: HTMLElement, number: string) {
  const [{ default: html2pdf }] = await Promise.all([import("html2pdf.js"), document.fonts.ready])
  const options = {
    margin: PAGE_MARGIN_MM,
    filename: pdfFilename(number),
    image: { type: "jpeg" as const, quality: 0.98 },
    html2canvas: { scale: 2, useCORS: true, logging: false },
    jsPDF: { unit: "mm", format: "a4", orientation: "portrait" as const },
    pagebreak: { mode: ["css"], avoid: ["tr", ".keep-together"] }, // missing from the library's types
  }
  const worker = html2pdf().set(options).from(element).toPdf()
  const pdf = await worker.get("pdf")
  const pages = pdf.internal.getNumberOfPages()
  if (pages > 1) {
    pdf.setFontSize(8).setTextColor(100)
    for (let p = 1; p <= pages; p++) {
      pdf.setPage(p)
      pdf.text(`Page ${p} of ${pages}`, 210 - PAGE_MARGIN_MM, 297 - 5, { align: "right" })
    }
  }
  await worker.save()
}
