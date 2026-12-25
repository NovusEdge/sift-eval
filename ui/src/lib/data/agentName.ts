/** What a client calls itself to an MCP server, in the program's own name. */
const PROGRAMS: Record<string, string> = {
  "claude-code": "Claude Code",
  "codex-mcp-client": "Codex",
}

export const programName = (client: string) => PROGRAMS[client] ?? client

/** A proposal's `agent` is "claude-code 2.1.355": the client, then its version if it gave one. */
export function agentNames(agent: string): { program: string; full: string } {
  const [client, ...version] = agent.split(" ")
  const program = programName(client)
  return { program, full: [program, ...version].join(" ") }
}
