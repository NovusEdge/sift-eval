export const WHEEL_SLOTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"] as const
export type Compass = (typeof WHEEL_SLOTS)[number]

const SLOT_DEGREES = 360 / WHEEL_SLOTS.length

/** Angle of a slot's middle in degrees, 0 at the top, clockwise. */
export function slotAngle(slot: Compass): number {
  return WHEEL_SLOTS.indexOf(slot) * SLOT_DEGREES
}

/** The slot under a point given relative to the wheel's centre, or null inside the hub. */
export function slotAt(
  dx: number,
  dy: number,
  hubRadius: number
): Compass | null {
  if (Math.hypot(dx, dy) < hubRadius) return null
  // Screen y grows downwards, so -dy points at the top.
  const degrees = ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360
  return WHEEL_SLOTS[Math.round(degrees / SLOT_DEGREES) % WHEEL_SLOTS.length]
}
