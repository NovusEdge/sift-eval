/** What a client calls itself to an MCP server: the program's own name, and its command's. */
const PROGRAMS: Record<string, { name: string; command: string }> = {
  "claude-code": { name: "Claude Code", command: "claude" },
  "codex-mcp-client": { name: "Codex", command: "codex" },
}

export const programName = (client: string) => PROGRAMS[client]?.name ?? client

/** The name a trial records for the same program, which its logo goes by. */
export const programCommand = (client: string) =>
  PROGRAMS[client]?.command ?? client

/** A proposal's `agent` is "claude-code 2.1.355": the client, then its version if it gave one. */
export function agentNames(agent: string): {
  program: string
  full: string
  command: string
} {
  const [client, ...version] = agent.split(" ")
  const program = programName(client)
  return {
    program,
    full: [program, ...version].join(" "),
    command: programCommand(client),
  }
}
