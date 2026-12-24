export const MAX_IMAGE_BYTES = 5 * 1024 * 1024
/** Enough for print at the size logos and signatures appear, and small enough for browser storage */
const MAX_SIDE = 800

/** Checks an uploaded PNG or JPG and returns it as a data URL, scaled down if it's large. */
export async function readImage(file: File): Promise<string> {
  if (file.type !== "image/png" && file.type !== "image/jpeg") throw new Error("Choose a PNG or JPG image.")
  if (file.size > MAX_IMAGE_BYTES) throw new Error("That image is over 5 MB. Choose a smaller one.")
  const url = URL.createObjectURL(file)
  try {
    const img = new Image()
    img.src = url
    await img.decode().catch(() => { throw new Error("That file couldn't be read as an image.") })
    const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight))
    const canvas = document.createElement("canvas")
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale))
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale))
    canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL(file.type, 0.92)
  } finally {
    URL.revokeObjectURL(url)
  }
}
