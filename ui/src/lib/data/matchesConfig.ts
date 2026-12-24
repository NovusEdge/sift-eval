/**
 * Whether the config filter keeps a slug: exactly the chosen one, as the server's
 * `config_slug` does, so that counts filtered here agree with the trial list. No filter keeps
 * every slug.
 */
export function matchesConfig(
  slug: string,
  config: string | undefined
): boolean {
  return !config || slug === config
}
