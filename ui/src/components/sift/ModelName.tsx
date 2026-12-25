import { type ReactNode, useContext } from "react"

import type { TrialListItem } from "@/lib/api"
import { distinctAgents } from "@/lib/data/agents"
import { useSettings } from "@/lib/settings"
import { cn } from "@/lib/utils"
import { EvalDataContext } from "@/shell/evalData"

import { modelParts, modelTitle, programMark } from "./modelProvider"

const MARK_ADDRESSES = import.meta.glob<string>("./providers/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
})

// Kimi's brand mark is the text's black with a blue dot in the top right corner. Its colour file
// says so with `currentColor`, which an image cannot take from the page.
const TINTS: Record<string, string> = {
  kimi: "linear-gradient(225deg, #1783FF 17%, currentColor 17%)",
}

/**
 * A `-color` file holds the maker's colours and is drawn as it is. Any other is a one-colour mark,
 * used as a mask so that it takes the text's colour in both modes.
 */
function Mark({
  mark,
  label,
  className = "size-4",
}: {
  mark: string
  label: string
  className?: string
}) {
  const colored = MARK_ADDRESSES[`./providers/${mark}-color.svg`]
  if (colored) {
    return (
      <img
        src={colored}
        alt={label}
        title={label}
        className={cn("shrink-0", className)}
      />
    )
  }
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      style={{
        maskImage: `url("${MARK_ADDRESSES[`./providers/${mark}.svg`]}")`,
        background: TINTS[mark] ?? "currentColor",
      }}
      className={cn(
        "shrink-0 mask-contain mask-center mask-no-repeat",
        className
      )}
    />
  )
}

/**
 * A model's own name, then the service it was run through when the settings ask for it: its mark,
 * or its name when it has none. The whole id is read out and shown on hover.
 */
export function ModelText({
  model,
  nameClassName = "wrap-anywhere",
}: {
  model: string
  nameClassName?: string
}) {
  const { settings } = useSettings()
  const { name, host } = modelParts(model)
  const provider = settings.showProvider ? host : null
  return (
    <span className="inline-flex max-w-full min-w-0 items-center gap-1.5">
      <span title={modelTitle(model)} className={cn("min-w-0", nameClassName)}>
        {name === model ? (
          model
        ) : (
          <>
            <span aria-hidden>{name}</span>
            <span className="sr-only">{modelTitle(model)}</span>
          </>
        )}
      </span>
      {provider &&
        (provider.mark ? (
          // Raised over an agent card's link, so that the mark's own hover text shows.
          <span className="relative z-10 flex text-muted">
            <Mark
              mark={provider.mark}
              label={provider.label}
              className="size-3.5"
            />
          </span>
        ) : (
          <span className="shrink-0 text-muted">· {provider.label}</span>
        ))}
    </span>
  )
}

/** A model's name, with its maker's mark in front of it. */
export function ModelName({ model }: { model: string }) {
  const { maker, mark } = modelParts(model)
  return (
    <span className="inline-flex max-w-full items-center gap-2">
      {mark && maker && <Mark mark={mark} label={maker} />}
      <ModelText model={model} />
    </span>
  )
}

/**
 * A model printed after its `ProgramName`, which has already drawn the maker's mark for a
 * program without one of its own.
 */
export function ModelBesideProgram({
  program,
  model,
}: {
  program: string | null
  model: string
}) {
  const { mark } = modelParts(model)
  const programsMark = (program ? programMark(program, model) : null) ?? mark
  return programsMark === mark ? (
    <ModelText model={model} />
  ) : (
    <ModelName model={model} />
  )
}

/**
 * The one mark that stands for an agent: its program's own, or else its model's maker's. Draws
 * `fallback` when neither has one.
 */
export function AgentLogo({
  program,
  model,
  fallback = null,
  className,
}: {
  program: string | null
  model?: string | null
  fallback?: ReactNode
  className?: string
}) {
  const own = program ? programMark(program, model) : null
  const { maker, mark } = modelParts(model ?? "")
  const drawn = program && own ? own : mark
  const label = program && own ? program : maker
  if (!drawn || !label) return fallback
  return <Mark mark={drawn} label={label} className={cn("size-4", className)} />
}

/**
 * The mark of the agent of a config's newest trial, as the Overview table picks it. Draws
 * nothing for a name that is not a config's, as a chart's dot can be.
 */
export function ConfigLogo({
  config,
  trials,
  className,
}: {
  config: string
  /** Those the filters select, newest first. Without them, every trial of the eval. */
  trials?: readonly TrialListItem[]
  className?: string
}) {
  const data = useContext(EvalDataContext)
  const summary = data?.summary.data
  if (!summary) return null
  const own = (trials ?? data.trials.data ?? []).filter(
    (trial) => trial.config_slug === config
  )
  const [agent] = distinctAgents(own, summary)
  if (!agent) return null
  return (
    <AgentLogo
      program={agent.program}
      model={agent.model}
      className={className}
    />
  )
}

/**
 * An agent program: its own mark in place of its name. A program without one, or one that was not
 * recorded, is printed behind the mark of its model's maker.
 */
export function ProgramName({
  program,
  model,
}: {
  program: string | null
  model?: string | null
}) {
  if (program && programMark(program, model)) {
    return (
      <span title={program} className="inline-flex align-middle">
        <AgentLogo program={program} />
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-2 align-middle">
      <AgentLogo program={program} model={model} />
      {program ?? "not recorded"}
    </span>
  )
}
