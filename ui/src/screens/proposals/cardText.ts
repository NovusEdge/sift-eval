const sentences = new Intl.Segmenter("en", { granularity: "sentence" })

/** Text that came without a title: its first sentence stands in for one. */
export function titleAndRest(text: string): { title: string; rest: string } {
  const whole = text.trim()
  const [first] = sentences.segment(whole)
  const end = first?.segment.length ?? 0
  return {
    title: whole.slice(0, end).trim().replace(/\.$/, ""),
    rest: whole.slice(end).trim(),
  }
}
