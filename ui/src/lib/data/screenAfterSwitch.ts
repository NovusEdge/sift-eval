import { matchRoute, screenPathIn } from "@/lib/route"

/** The screen stays, but one eval's trial or proposal is no other's. */
export function screenAfterSwitch(pathname: string): string {
  const path = screenPathIn(pathname)
  const { screen } = matchRoute(path)
  if (screen === "trial") return "/observations"
  if (screen === "proposal") return "/eval/proposals"
  return screen === "not-found" ? "/" : path
}
