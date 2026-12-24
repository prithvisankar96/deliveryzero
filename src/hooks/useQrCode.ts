import { useEffect, useState } from "react"
import QRCode from "qrcode"

/** A QR code image for `text`, or "" when there's nothing to encode. */
export function useQrCode(text: string) {
  const [qr, setQr] = useState({ text: "", image: "" })
  useEffect(() => {
    if (!text) return
    let current = true
    QRCode.toDataURL(text, { width: 384, margin: 1, errorCorrectionLevel: "M" })
      .then((image) => { if (current) setQr({ text, image }) })
      .catch(() => { if (current) setQr({ text, image: "" }) })
    return () => { current = false }
  }, [text])
  // Never show a code for an older amount while the new one is being drawn
  return qr.text === text ? qr.image : ""
}
