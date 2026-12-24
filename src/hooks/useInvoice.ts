import { useCallback, useEffect, useMemo, useState } from "react"
import { blankInvoice, followingInvoice, newItem } from "@/lib/defaults"
import { computeTotals } from "@/lib/totals"
import type { InvoiceData, LineItem } from "@/types"

const KEY = "onto-proforma:v1"

function load(): InvoiceData {
  const blank = blankInvoice()
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null")
    if (!saved || !Array.isArray(saved.items) || !saved.items.length) return blank
    // Merged section by section, so a draft saved before a field existed still opens
    return {
      ...blank, ...saved,
      company: { ...blank.company, ...saved.company },
      client: { ...blank.client, ...saved.client },
      bank: { ...blank.bank, ...saved.bank },
      tax: { ...blank.tax, ...saved.tax },
      theme: { ...blank.theme, ...saved.theme },
    }
  } catch {
    return blank
  }
}

type Group = "company" | "client" | "bank" | "tax" | "theme"

/** The invoice being edited, kept in this browser between visits. */
export function useInvoice() {
  const [invoice, setInvoice] = useState(load)
  const [saved, setSaved] = useState(true)

  useEffect(() => {
    const timer = setTimeout(() => {
      try {
        localStorage.setItem(KEY, JSON.stringify(invoice))
        setSaved(true)
      } catch {
        setSaved(false)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [invoice])

  const update = useCallback((patch: Partial<InvoiceData>) => setInvoice((i) => ({ ...i, ...patch })), [])
  const updateGroup = useCallback(
    <G extends Group>(group: G, patch: Partial<InvoiceData[G]>) => setInvoice((i) => ({ ...i, [group]: { ...i[group], ...patch } })), [])
  const updateItem = useCallback(
    (id: string, patch: Partial<LineItem>) => setInvoice((i) => ({ ...i, items: i.items.map((x) => (x.id === id ? { ...x, ...patch } : x)) })), [])
  const addItem = useCallback(() => setInvoice((i) => ({ ...i, items: [...i.items, newItem(i.tax.defaultGstRate)] })), [])
  const removeItem = useCallback(
    (id: string) => setInvoice((i) => (i.items.length > 1 ? { ...i, items: i.items.filter((x) => x.id !== id) } : i)), [])
  const setAllRates = useCallback(
    (gstRate: number) => setInvoice((i) => ({ ...i, items: i.items.map((x) => ({ ...x, gstRate })) })), [])
  const startNext = useCallback(() => setInvoice((i) => followingInvoice(i)), [])

  return { invoice, saved, update, updateGroup, updateItem, addItem, removeItem, setAllRates, startNext }
}

export type InvoiceActions = Omit<ReturnType<typeof useInvoice>, "invoice" | "saved">

export const useTotals = (invoice: InvoiceData) => useMemo(() => computeTotals(invoice), [invoice])
