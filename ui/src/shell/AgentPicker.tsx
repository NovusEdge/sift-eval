import { Menu } from "@base-ui/react/menu"
import { Check } from "lucide-react"
import type { ReactNode } from "react"

import { MENU_ROW, MenuSeparator } from "@/components/sift/ContextMenuParts"
import { HoverText } from "@/components/sift/HoverText"
import type { ConnectedAgent } from "@/lib/api"
import { isDoing } from "@/lib/data/agentCalls"
import { programName } from "@/lib/data/agentName"
import { cn } from "@/lib/utils"

import { AgentFace, AgentFaces } from "./AgentFaces"

/** No agent's id. */
const ANYONE = ""

/** The agents of the open eval as a button, which opens the choice of who gets the message. */
export function AgentPicker({
  agents,
  chosen,
  onChoose,
  hasAnyone,
  statusOf,
  now,
}: {
  agents: readonly ConnectedAgent[]
  /** Who gets the message, or null for whoever calls sift first. */
  chosen: ConnectedAgent | null
  onChoose: (id: string | null) => void
  /** Whether it can be left open who gets it. */
  hasAnyone: boolean
  statusOf: (agent: ConnectedAgent) => string
  now: number
}) {
  const names = agents.map(({ client }) => programName(client)).join(", ")
  const label = chosen
    ? `${programName(chosen.client)} gets your message`
    : `${names}. The first to call sift gets your message`

  return (
    <Menu.Root modal={false}>
      <HoverText label={label} side="top">
        <Menu.Trigger
          aria-label={`${label}. Choose an agent`}
          className="flex cursor-pointer rounded-full outline-ring focus-visible:outline-2"
        >
          <AgentFaces agents={chosen ? [chosen] : agents} now={now} />
        </Menu.Trigger>
      </HoverText>
      <Menu.Portal>
        <Menu.Positioner
          side="top"
          align="start"
          sideOffset={16}
          className="z-50"
        >
          <Menu.Popup
            aria-label="Who gets your message"
            className="max-h-(--available-height) w-80 max-w-(--available-width) overflow-y-auto rounded-xl border border-line bg-raised p-1.5 text-sm text-text shadow-lg outline-none"
          >
            <Menu.RadioGroup
              value={chosen?.id ?? ANYONE}
              onValueChange={(id: string) => onChoose(id || null)}
            >
              {hasAnyone && (
                <>
                  <Row
                    value={ANYONE}
                    face={
                      <span className="flex size-6 items-center justify-center rounded-full bg-line text-xs text-muted">
                        {agents.length}
                      </span>
                    }
                  >
                    Whoever calls sift first
                  </Row>
                  <MenuSeparator />
                </>
              )}
              {agents.map((agent) => (
                <Row
                  key={agent.id}
                  value={agent.id}
                  face={
                    <AgentFace
                      client={agent.client}
                      isWorking={isDoing(agent, now)}
                    />
                  }
                >
                  {programName(agent.client)}
                  <span className="block truncate text-xs text-muted">
                    {statusOf(agent)}
                  </span>
                </Row>
              ))}
            </Menu.RadioGroup>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  )
}

function Row({
  value,
  face,
  children,
}: {
  value: string
  face: ReactNode
  children: ReactNode
}) {
  return (
    <Menu.RadioItem value={value} closeOnClick className={cn(MENU_ROW, "py-2")}>
      <span aria-hidden className="shrink-0">
        {face}
      </span>
      <span className="min-w-0 flex-1">{children}</span>
      <Menu.RadioItemIndicator>
        <Check aria-hidden className="size-4 text-accent" />
      </Menu.RadioItemIndicator>
    </Menu.RadioItem>
  )
}
