import { describe, expect, it } from "vitest"

import { pageBounds, positionText, tickedText } from "./paging"

const words = (total: number, page: number) => {
  const { start, end } = pageBounds(total, page, 25)
  return positionText(start, end, total)
}

describe("pageBounds", () => {
  it("splits rows into pages with a short last one", () => {
    expect(pageBounds(68, 1, 25)).toEqual({
      page: 1,
      pageCount: 3,
      start: 0,
      end: 25,
    })
    expect(pageBounds(68, 3, 25)).toMatchObject({ start: 50, end: 68 })
  })

  it("goes to the last page once rows are removed from under the page", () => {
    expect(pageBounds(51, 3, 25).page).toBe(3)
    expect(pageBounds(50, 3, 25)).toMatchObject({ page: 2, start: 25, end: 50 })
    expect(pageBounds(0, 3, 25)).toMatchObject({
      page: 1,
      pageCount: 1,
      end: 0,
    })
  })
})

describe("positionText", () => {
  it("says where the page is", () => {
    expect(words(68, 1)).toBe("1 to 25 of 68")
    expect(words(26, 2)).toBe("26 of 26")
    expect(words(1, 1)).toBe("1 of 1")
    expect(words(0, 1)).toBe("0 of 0")
    expect(positionText(0, 10, 31, "batches")).toBe("1 to 10 of 31 batches")
  })
})

describe("tickedText", () => {
  it("counts every ticked line and names those on other pages", () => {
    const page = new Set(["a", "b"])
    expect(tickedText(["a", "b"], page)).toBe("2 ticked")
    expect(tickedText(["a", "c", "d"], page)).toBe("3 ticked, 2 on other pages")
  })
})
