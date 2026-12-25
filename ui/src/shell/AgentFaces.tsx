import type { CSSProperties } from "react"

import { Avatar, AvatarStack } from "@/components/fabricui/avatar"
import { AgentLogo } from "@/components/sift/ModelName"
import { programMark } from "@/components/sift/modelProvider"
import type { ConnectedAgent } from "@/lib/api"
import { isDoing } from "@/lib/data/agentCalls"
import { programCommand, programName } from "@/lib/data/agentName"

import { facesOf } from "./connectedAgents"

/**
 * The mark of a connected agent: its program's logo, or initials for a program without one. The
 * dot is lit while it works. What it sits in names it for a screen reader.
 */
export function AgentFace({
  client,
  isWorking,
  style,
}: {
  client: string
  isWorking: boolean
  style?: CSSProperties
}) {
  const command = programCommand(client)
  return (
    <Avatar
      size="xs"
      name={programName(client)}
      decorative
      aria-hidden
      status={isWorking ? "online" : "away"}
      style={style}
    >
      {programMark(command) ? (
        <AgentLogo program={command} className="pointer-events-none size-3.5" />
      ) : undefined}
    </Avatar>
  )
}

/** Overlapping, the last to act on top. They slide apart under the pointer. */
export function AgentFaces({
  agents,
  now,
}: {
  agents: readonly ConnectedAgent[]
  now: number
}) {
  const { faces, more } = facesOf(agents)
  const count = faces.length + (more > 0 ? 1 : 0)
  return (
    <AvatarStack
      // The kit slides them past the stack's end, over whatever comes next.
      style={{ "--fan": `${(count - 1) * 9}px` } as CSSProperties}
      className="isolate shrink-0 transition-[padding] duration-300 hover:pr-(--fan) motion-reduce:transition-none"
    >
      {faces.map((agent, index) => (
        <AgentFace
          key={agent.id}
          client={agent.client}
          isWorking={isDoing(agent, now)}
          // The kit puts the last on top, where it would cover the dot of the one before it.
          style={{ zIndex: count - index }}
        />
      ))}
      {more > 0 && (
        <Avatar
          size="xs"
          decorative
          aria-hidden
          className="avatar--more"
          // The kit's 7px cannot be read, and the face on top of it covers its left side.
          style={{ fontSize: 10, paddingLeft: 6 }}
        >
          +{more}
        </Avatar>
      )}
    </AvatarStack>
  )
}
