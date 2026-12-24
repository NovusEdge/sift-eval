import type { FilterName } from "@/lib/filters"

/** The DOM id of a filter's control in the filter bar. */
export const filterControlId = (name: FilterName) => `filter-${name}`

/** For a click that sets a filter and removes what was clicked: the focus follows the change. */
export function focusFilter(name: FilterName) {
  document.getElementById(filterControlId(name))?.focus()
}
