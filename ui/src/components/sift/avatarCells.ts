/** Yes or no, the same sequence for the same seed. */
function coinFlips(seed: string): () => boolean {
  // FNV-1a, then mulberry32: spread enough that ids one character apart look unrelated.
  let state = 2166136261
  for (let index = 0; index < seed.length; index++) {
    state = Math.imul(state ^ seed.charCodeAt(index), 16777619)
  }
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let mixed = Math.imul(state ^ (state >>> 15), state | 1)
    mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61)
    return ((mixed ^ (mixed >>> 14)) >>> 0) % 2 === 1
  }
}

/**
 * A seven by seven creature for a seed, as rows of filled cells. The head, the two eyes
 * and the mirror symmetry are fixed, which is what makes it read as a face. The antennae,
 * ears, mouth and feet come from the seed.
 */
export function avatarCells(seed: string): boolean[][] {
  const flip = coinFlips(seed)
  // The left four columns of each row. The fourth is the middle one.
  const leftHalf = [
    [false, flip(), false, flip()],
    [false, flip(), true, true],
    [flip(), true, false, true],
    [flip(), true, true, true],
    [false, true, flip(), flip()],
    [flip(), flip(), true, flip()],
    [flip(), flip(), flip(), false],
  ]
  return leftHalf.map((row) => [...row, row[2], row[1], row[0]])
}
