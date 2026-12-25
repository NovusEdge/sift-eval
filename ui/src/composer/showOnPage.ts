import { goToAddress } from "@/lib/route"

import { markSelector } from "./pickable"
import type { Chosen } from "./picks"

/** A page draws its things only once its data has arrived. */
const KEEP_TRYING_MS = 3000

/** Opens the page a pick is on, if it is not open, and scrolls to the thing. */
export function showOnPage({ marks, address }: Chosen) {
  goToAddress(address)
  const giveUpAt = performance.now() + KEEP_TRYING_MS
  const selector = markSelector(marks[0])
  function look() {
    const element = document.querySelector(selector)
    if (element) {
      element.scrollIntoView({ block: "center", behavior: "smooth" })
      element.animate([{ opacity: 1 }, { opacity: 0.3 }, { opacity: 1 }], {
        duration: 500,
        delay: 300,
        iterations: 2,
      })
    } else if (performance.now() < giveUpAt) requestAnimationFrame(look)
  }
  // The page that is left can have the same thing, and it is still drawn now.
  requestAnimationFrame(look)
}
