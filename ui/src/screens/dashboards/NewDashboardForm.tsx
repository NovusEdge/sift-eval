import { type ReactNode, useId, useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

import { TEMPLATE_NAMES, type TemplateChoice } from "./templates"

type Template = keyof typeof TEMPLATE_NAMES

/** A template and what it needs to be told. */
export function NewDashboardForm({
  configs,
  onCreate,
  onCancel,
}: {
  configs: string[]
  onCreate: (choice: TemplateChoice) => void
  onCancel: () => void
}) {
  const matchId = useId()
  const [template, setTemplate] = useState<Template>("overview")
  const [match, setMatch] = useState("")
  const [first, setFirst] = useState(configs[0])
  const [second, setSecond] = useState(configs[1] ?? configs[0])

  const choices: Record<Template, TemplateChoice> = {
    overview: { template: "overview" },
    family: { template: "family", match },
    "head-to-head": { template: "head-to-head", configs: [first, second] },
    "one-config": { template: "one-config", config: first },
    blank: { template: "blank" },
  }
  const isIncomplete =
    (template === "family" && !match.trim()) ||
    (template === "head-to-head" && first === second) ||
    (template === "one-config" && !first)

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (!isIncomplete) onCreate(choices[template])
      }}
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-muted">Template</legend>
        {(Object.keys(TEMPLATE_NAMES) as Template[]).map((id) => (
          <label key={id} className="flex cursor-pointer items-center gap-2">
            <input
              type="radio"
              name="template"
              // The popover's first control is what gets the focus when the form replaces it.
              autoFocus={id === template}
              checked={id === template}
              onChange={() => setTemplate(id)}
              className="accent-accent"
            />
            {TEMPLATE_NAMES[id]}
          </label>
        ))}
      </fieldset>
      {template === "family" && (
        <div className="flex flex-col gap-2">
          <label htmlFor={matchId} className="text-muted">
            Configs containing
          </label>
          <Input
            id={matchId}
            value={match}
            onChange={({ target }) => setMatch(target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        </div>
      )}
      {template === "head-to-head" && (
        <>
          <ConfigSelect
            label="First config"
            configs={configs}
            value={first}
            onChange={setFirst}
          />
          <ConfigSelect
            label="Second config"
            configs={configs}
            value={second}
            onChange={setSecond}
          />
        </>
      )}
      {template === "one-config" && (
        <ConfigSelect
          label="Config"
          configs={configs}
          value={first}
          onChange={setFirst}
        />
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={isIncomplete}>
          Create dashboard
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

function ConfigSelect({
  label,
  configs,
  value,
  onChange,
}: {
  label: ReactNode
  configs: string[]
  value: string
  onChange: (config: string) => void
}) {
  const id = useId()
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-muted">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={({ target }) => onChange(target.value)}
        className="h-8 rounded-sm border border-line bg-raised px-2 font-mono outline-ring focus-visible:outline-2"
      >
        {configs.map((config) => (
          <option key={config}>{config}</option>
        ))}
      </select>
    </div>
  )
}
