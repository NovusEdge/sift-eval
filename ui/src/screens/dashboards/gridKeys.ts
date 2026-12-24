type Cell = { offsetLeft: number; offsetTop: number }

/**
 * The cell an arrow key, Home or End moves to, or null where it moves nowhere. Rows are read
 * from where the cells are drawn, since the column count follows the window and a group can
 * end part way along a row.
 */
export function nextCell(
  cells: readonly Cell[],
  from: number,
  key: string
): number | null {
  const current = cells[from]
  if (!current) return null
  const byKey: Record<string, number> = {
    ArrowLeft: from - 1,
    ArrowRight: from + 1,
    Home: 0,
    End: cells.length - 1,
  }
  if (key in byKey) return cells[byKey[key]] ? byKey[key] : null
  if (key !== "ArrowUp" && key !== "ArrowDown") return null

  const direction = key === "ArrowDown" ? 1 : -1
  const beyond = cells.filter(
    ({ offsetTop }) => (offsetTop - current.offsetTop) * direction > 0
  )
  if (beyond.length === 0) return null
  const distance = ({ offsetTop, offsetLeft }: Cell) => [
    Math.abs(offsetTop - current.offsetTop),
    Math.abs(offsetLeft - current.offsetLeft),
  ]
  const nearest = beyond.reduce((best, cell) => {
    const [rows, columns] = distance(cell)
    const [bestRows, bestColumns] = distance(best)
    return rows < bestRows || (rows === bestRows && columns < bestColumns)
      ? cell
      : best
  })
  return cells.indexOf(nearest)
}
