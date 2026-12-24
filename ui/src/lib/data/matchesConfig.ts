/**
 * Whether the config filter keeps a slug. This is the server's rule for the trial list, so that
 * counts filtered here agree with it: the slug itself, or a bare name for all of its
 * `name@model` slugs. No filter keeps every slug.
 */
export function matchesConfig(
  slug: string,
  config: string | undefined
): boolean {
  return !config || slug === config || slug.split("@")[0] === config
}
