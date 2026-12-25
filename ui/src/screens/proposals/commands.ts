import { argument, isWindowsPath } from "@/lib/data/newEval"

/** Registers sift's tools with each agent program the person has, and remembers the eval. */
export const connectCommand = (path: string) =>
  `sift connect --evals ${argument(path)}`

/**
 * The grader that `sift grade` has to be told, from the proposal's grader and the one the
 * eval's figures use. Left out only where both are "default", so a wrong guess about the
 * eval's default cannot grade with another one. Null when the proposal's does not load:
 * no command can be given, as one without `-g` would grade with the default.
 */
export function graderToName(
  grader: string | null,
  listedGrader: string | null
): string | null | undefined {
  if (grader === "default" && listedGrader === "default") return undefined
  return grader
}

export function regradeCommand(path: string, grader?: string): string {
  const command = `sift grade ${argument(path)} --regrade`
  if (!grader) return command
  return `${command} -g ${argument(grader, isWindowsPath(path))}`
}

export const requestPrompt = (id: string, evalName: string) =>
  `Read request ${id} of the eval ${evalName} with sift's read_requests, and answer it.`

export const continuePrompt = (id: string, evalName: string) =>
  `Read the comments on proposal ${id} of the eval ${evalName}, and answer them.`
