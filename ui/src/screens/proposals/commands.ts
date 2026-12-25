import { argument } from "@/lib/data/newEval"

export const connectCommands = (path: string) =>
  ["claude", "codex"].map(
    (program) => `${program} mcp add sift -- sift mcp ${argument(path)}`
  )

/**
 * The grader that `sift grade` has to be told, from the proposal's files and the grader the
 * eval's figures use. Left out only where both are "default", so a wrong guess about the
 * eval's default cannot grade with another one.
 */
export function graderToName(
  changed: readonly string[],
  listedGrader: string | null
): string | undefined {
  const grader = changed
    .map((file) => file.match(/(?:^|[\\/])graders[\\/](.+)\.toml$/)?.[1])
    .find(Boolean)
  if (grader === "default" && listedGrader === "default") return undefined
  return grader
}

export function regradeCommand(path: string, grader?: string): string {
  const command = `sift grade ${argument(path)} --regrade`
  return grader ? `${command} -g ${argument(grader)}` : command
}

export const continuePrompt = (id: string, evalName: string) =>
  `Read the comments on proposal ${id} of the eval ${evalName}, and answer them.`
