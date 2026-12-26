/** The + menu lists the kinds in this order. */
export const CARD_KINDS = [
  "task",
  "config",
  "check",
  "judge",
  "branch",
  "verdict_rule",
  "dataset",
  "files",
  "workspace",
  "trial",
  "instruction",
  "intent",
] as const

export type CardKind = (typeof CARD_KINDS)[number]
export type SketchCard = {
  id: string
  kind: CardKind
  title: string
  text: string
  x: number
  y: number
  pinned_to: string | null
}
/** An end that is not a card id names a stage of the eval. */
export type SketchLink = {
  id: string
  from: string
  to: string
  label: string
}
export type CanvasDoc = { version: 1; cards: SketchCard[]; links: SketchLink[] }

export const EMPTY_CANVAS: CanvasDoc = { version: 1, cards: [], links: [] }

export const isCardId = (id: string) => id.startsWith("c-")

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {}
}

/** The server refuses a link end or a pin that fails this. */
function namesAThing(end: string, cardIds: ReadonlySet<string>): boolean {
  return end !== "" && (!isCardId(end) || cardIds.has(end))
}

/** The card with a pin the server takes: only an instruction has one. */
function withFittingPin(
  card: SketchCard,
  cardIds: ReadonlySet<string>
): SketchCard {
  const pin = card.pinned_to
  const fits =
    pin === null || (card.kind === "instruction" && namesAThing(pin, cardIds))
  return fits ? card : { ...card, pinned_to: null }
}

const idsOf = (cards: SketchCard[]) => new Set(cards.map(({ id }) => id))

function parseCard(value: unknown): SketchCard | null {
  const { id, kind, title, text, x, y, pinned_to } = asRecord(value)
  if (typeof id !== "string" || !isCardId(id)) return null
  if (!CARD_KINDS.includes(kind as CardKind)) return null
  if (typeof title !== "string" || typeof text !== "string") return null
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null
  return {
    id,
    kind: kind as CardKind,
    title,
    text,
    x: x as number,
    y: y as number,
    pinned_to: typeof pinned_to === "string" ? pinned_to : null,
  }
}

function parseLink(
  value: unknown,
  cardIds: ReadonlySet<string>
): SketchLink | null {
  const { id, from, to, label } = asRecord(value)
  if (typeof id !== "string" || typeof label !== "string") return null
  if (typeof from !== "string" || typeof to !== "string") return null
  const isKept =
    id !== "" && namesAThing(from, cardIds) && namesAThing(to, cardIds)
  return isKept ? { id, from, to, label } : null
}

/** Drops each card or link it cannot read; a repeated id keeps the first. */
export function parseCanvas(data: unknown): CanvasDoc {
  const { version, cards, links } = asRecord(data)
  if (version !== 1 || !Array.isArray(cards) || !Array.isArray(links)) {
    return EMPTY_CANVAS
  }
  const keptCards = new Map<string, SketchCard>()
  for (const value of cards) {
    const card = parseCard(value)
    if (card && !keptCards.has(card.id)) keptCards.set(card.id, card)
  }
  const cardIds = new Set(keptCards.keys())
  const keptLinks = new Map<string, SketchLink>()
  for (const value of links) {
    const link = parseLink(value, cardIds)
    if (link && !keptLinks.has(link.id)) keptLinks.set(link.id, link)
  }
  return {
    version: 1,
    cards: [...keptCards.values()].map((card) => withFittingPin(card, cardIds)),
    links: [...keptLinks.values()],
  }
}

function randomId(prefix: string): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8))
  return prefix + Array.from(bytes, (byte) => (byte % 36).toString(36)).join("")
}

export const newCardId = () => randomId("c-")
export const newLinkId = () => randomId("l-")

/** `item` itself when the change holds nothing new, so callers can compare by identity. */
function changed<T extends object>(item: T, change: Partial<NoInfer<T>>): T {
  const differs = Object.entries(change).some(
    ([key, value]) => item[key as keyof T] !== value
  )
  return differs ? { ...item, ...change } : item
}

/** The list itself when no item changed. */
function mapChanged<T>(items: T[], edit: (item: T) => T): T[] {
  const next = items.map(edit)
  return next.some((item, index) => item !== items[index]) ? next : items
}

function withCards(doc: CanvasDoc, cards: SketchCard[]): CanvasDoc {
  return cards === doc.cards ? doc : { ...doc, cards }
}

function withLinks(doc: CanvasDoc, links: SketchLink[]): CanvasDoc {
  return links === doc.links ? doc : { ...doc, links }
}

export function addCard(
  doc: CanvasDoc,
  card: Omit<SketchCard, "id">,
  id: string = newCardId()
): { doc: CanvasDoc; id: string } {
  const cardIds = idsOf(doc.cards)
  if (cardIds.has(id)) return { doc, id }
  const added = withFittingPin({ ...card, id }, cardIds.add(id))
  return { doc: withCards(doc, [...doc.cards, added]), id }
}

export function updateCard(
  doc: CanvasDoc,
  id: string,
  change: Partial<Omit<SketchCard, "id">>
): CanvasDoc {
  const cardIds = idsOf(doc.cards)
  const cards = mapChanged(doc.cards, (card) => {
    if (card.id !== id) return card
    const next = { ...card, ...change }
    if (next.pinned_to !== null && !namesAThing(next.pinned_to, cardIds)) {
      next.pinned_to = card.pinned_to
    }
    return changed(card, withFittingPin(next, cardIds))
  })
  return withCards(doc, cards)
}

export function moveCards(
  doc: CanvasDoc,
  places: Record<string, { x: number; y: number }>
): CanvasDoc {
  const cards = mapChanged(doc.cards, (card) => {
    const place = places[card.id]
    return place ? changed(card, { x: place.x, y: place.y }) : card
  })
  return withCards(doc, cards)
}

/** Also removes their links and unpins the notes stuck to them. */
export function removeCards(doc: CanvasDoc, ids: readonly string[]): CanvasDoc {
  const gone = new Set(ids)
  const kept = doc.cards.filter((card) => !gone.has(card.id))
  if (kept.length === doc.cards.length) return doc
  return {
    ...doc,
    cards: kept.map((card) =>
      card.pinned_to && gone.has(card.pinned_to)
        ? { ...card, pinned_to: null }
        : card
    ),
    links: doc.links.filter(({ from, to }) => !gone.has(from) && !gone.has(to)),
  }
}

/** Ignores a self-link, a repeat in the same direction and an end that names nothing. */
export function addLink(
  doc: CanvasDoc,
  from: string,
  to: string,
  id: string = newLinkId()
): CanvasDoc {
  const exists = doc.links.some((link) => link.from === from && link.to === to)
  const cardIds = idsOf(doc.cards)
  const namesBoth = namesAThing(from, cardIds) && namesAThing(to, cardIds)
  if (!namesBoth || from === to || exists) return doc
  return withLinks(doc, [...doc.links, { id, from, to, label: "" }])
}

export function updateLink(
  doc: CanvasDoc,
  id: string,
  change: Partial<Pick<SketchLink, "label">>
): CanvasDoc {
  const links = mapChanged(doc.links, (link) =>
    link.id === id ? changed(link, change) : link
  )
  return withLinks(doc, links)
}

export function reverseLink(doc: CanvasDoc, id: string): CanvasDoc {
  const links = mapChanged(doc.links, (link) =>
    link.id === id ? { ...link, from: link.to, to: link.from } : link
  )
  return withLinks(doc, links)
}

export function removeLinks(doc: CanvasDoc, ids: readonly string[]): CanvasDoc {
  const kept = doc.links.filter((link) => !ids.includes(link.id))
  return kept.length === doc.links.length ? doc : { ...doc, links: kept }
}
