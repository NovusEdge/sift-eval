import { Plus } from "lucide-react"
import { useId, useState } from "react"

import { ConfigLogo } from "@/components/sift/ModelName"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

import { ConfigPicker } from "./ConfigPicker"
import { createBlocker } from "./dashboardList"
import { coveredConfigs, hasTerm, NO_SCOPE, shownTiles } from "./scope"
import { fromTemplate, TEMPLATE_NAMES, type TemplateChoice } from "./templates"

type Template = keyof typeof TEMPLATE_NAMES

const TEMPLATES = Object.keys(TEMPLATE_NAMES) as Template[]

const SENTENCES: Record<Template, string> = {
  overview: "Pass rate, cost, consistency and a tile for every config.",
  family: "The configs whose name contains a text, by batch, task and cost.",
  "head-to-head": "Two configs compared by task and over batches.",
  "one-config": "One config: its tile, its pass rate and its tasks.",
  blank: "No tiles. Add them one at a time.",
}

/** A template and what it needs to be told. */
export function NewDashboardForm({
  configs,
  count,
  onCreate,
}: {
  configs: string[]
  /** The number of saved dashboards. */
  count: number
  onCreate: (choice: TemplateChoice, name: string) => void
}) {
  const id = useId()
  const [template, setTemplate] = useState<Template>("overview")
  const [match, setMatch] = useState("")
  const [first, setFirst] = useState(configs[0])
  const [second, setSecond] = useState(configs[1] ?? configs[0])
  // Null while the name follows the template and its inputs.
  const [typedName, setTypedName] = useState<string | null>(null)

  const choices: Record<Template, TemplateChoice> = {
    overview: { template: "overview" },
    family: { template: "family", match },
    "head-to-head": { template: "head-to-head", configs: [first, second] },
    "one-config": { template: "one-config", config: first },
    blank: { template: "blank" },
  }
  const choice = choices[template]
  const name = typedName ?? fromTemplate(choice, { configs, count }).name
  const blocker = createBlocker(choice, name, configs)

  return (
    <form
      aria-labelledby={`${id}-heading`}
      className="flex min-w-0 flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (!blocker) onCreate(choice, name.trim())
      }}
    >
      <h3 id={`${id}-heading`} className="text-base font-medium">
        New dashboard
      </h3>
      <div
        role="radiogroup"
        aria-label="Template"
        className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-3"
      >
        {TEMPLATES.map((option) => (
          <label
            key={option}
            className="flex cursor-pointer flex-col gap-2 rounded-lg border border-line p-3 outline-ring hover:bg-raised has-checked:border-accent has-checked:bg-raised has-focus-visible:outline-2"
          >
            <input
              type="radio"
              name={`${id}-template`}
              checked={option === template}
              onChange={() => setTemplate(option)}
              aria-labelledby={`${id}-${option}`}
              aria-describedby={`${id}-${option}-sentence`}
              className="sr-only"
            />
            <Schematic template={option} />
            <span id={`${id}-${option}`} className="font-medium">
              {TEMPLATE_NAMES[option]}
            </span>
            <span id={`${id}-${option}-sentence`} className="text-muted">
              {SENTENCES[option]}
            </span>
          </label>
        ))}
      </div>
      {template === "family" && (
        <FamilyInput configs={configs} match={match} onChange={setMatch} />
      )}
      {template === "head-to-head" && (
        <div className="flex flex-wrap gap-3">
          <ConfigPicker
            label="First config"
            configs={configs}
            value={first}
            onChange={setFirst}
          />
          <ConfigPicker
            label="Second config"
            configs={configs}
            value={second}
            onChange={setSecond}
          />
        </div>
      )}
      {template === "one-config" && (
        <ConfigPicker
          label="Config"
          configs={configs}
          value={first}
          onChange={setFirst}
        />
      )}
      <div className="flex flex-col gap-2">
        <label htmlFor={`${id}-name`} className="text-muted">
          Name
        </label>
        <Input
          id={`${id}-name`}
          value={name}
          onChange={({ target }) => setTypedName(target.value)}
          maxLength={60}
          autoComplete="off"
          className="max-w-sm"
        />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          disabled={blocker !== null}
          aria-describedby={`${id}-blocker`}
        >
          Create dashboard
        </Button>
        <p id={`${id}-blocker`} role="status" className="text-muted">
          {blocker}
        </p>
      </div>
    </form>
  )
}

function FamilyInput({
  configs,
  match,
  onChange,
}: {
  configs: string[]
  match: string
  onChange: (match: string) => void
}) {
  const id = useId()
  // An empty scope covers every config, which is not what an empty field means here.
  const isNarrowed = hasTerm(match)
  const matched = isNarrowed
    ? coveredConfigs({ ...NO_SCOPE, match }, configs)
    : []
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-muted">
        Configs containing
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <Input
          id={id}
          value={match}
          onChange={({ target }) => onChange(target.value)}
          autoComplete="off"
          spellCheck={false}
          className="w-56 font-mono"
        />
        <span role="status" className="text-muted">
          {isNarrowed && `${matched.length} of ${configs.length} configs`}
        </span>
      </div>
      {matched.length > 0 && (
        <ul
          aria-label="Matching configs"
          className="flex max-h-24 flex-wrap gap-x-4 gap-y-1 overflow-y-auto font-mono"
        >
          {matched.map((config) => (
            <li key={config} className="flex items-center gap-1.5">
              <ConfigLogo config={config} />
              {config}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const SAMPLE = ["a", "b", "c"]

const SAMPLE_CHOICES: Record<Template, TemplateChoice> = {
  overview: { template: "overview" },
  family: { template: "family", match: SAMPLE.join() },
  "head-to-head": { template: "head-to-head", configs: ["a", "b"] },
  "one-config": { template: "one-config", config: "a" },
  blank: { template: "blank" },
}

/** The template's own tiles for a few made-up configs, so the drawing cannot drift from them. */
function Schematic({ template }: { template: Template }) {
  const context = { configs: SAMPLE, count: 0 }
  const dashboard = fromTemplate(SAMPLE_CHOICES[template], context)
  const covered = coveredConfigs(dashboard.scope ?? NO_SCOPE, SAMPLE)
  const tiles = shownTiles(dashboard, covered)
  if (tiles.length === 0) {
    return (
      <span
        aria-hidden
        className="flex h-20 items-center justify-center rounded-md border border-dashed border-muted text-muted"
      >
        <Plus className="size-4" />
      </span>
    )
  }
  const rows = Math.max(...tiles.map(({ y, h }) => y + h))
  return (
    <svg
      aria-hidden
      viewBox={`0 0 12 ${rows}`}
      preserveAspectRatio="none"
      className="h-20 w-full"
    >
      {tiles.map(({ id, x, y, w, h }) => (
        <rect
          key={id}
          x={x + 0.15}
          y={y + 0.2}
          width={w - 0.3}
          height={h - 0.4}
          // About 3px each: the drawing is stretched, so the two differ in its own units.
          rx={0.25}
          ry={rows * 0.04}
          className="fill-muted/35"
        />
      ))}
    </svg>
  )
}
