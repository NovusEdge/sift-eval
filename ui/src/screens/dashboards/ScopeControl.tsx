import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import { Popover } from "@base-ui/react/popover"
import { ChevronDown } from "lucide-react"
import { useId } from "react"

import { Button } from "@/components/ui/button"
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
} from "@/components/ui/combobox"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

import {
  coveredConfigs,
  include,
  leaveOut,
  listedConfigs,
  putBack,
  type Scope,
} from "./scope"

/** The text a dashboard matches config names against, and the exceptions to it. */
export function ScopeControl({
  scope,
  configs,
  onChange,
}: {
  scope: Scope
  /** Every config of the eval. */
  configs: string[]
  onChange: (scope: Scope) => void
}) {
  const matchId = useId()
  const listed = listedConfigs(scope, configs)
  const covered = coveredConfigs(scope, configs)
  const others = configs.filter((config) => !listed.includes(config))
  const count = `${covered.length} of ${configs.length} configs`

  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label htmlFor={matchId} className="text-muted">
        Configs containing
      </label>
      <Input
        id={matchId}
        value={scope.match}
        onChange={({ target }) => onChange({ ...scope, match: target.value })}
        autoComplete="off"
        spellCheck={false}
        className="w-48 font-mono"
      />
      <Popover.Root>
        <Popover.Trigger render={<Button variant="outline" size="sm" />}>
          {count}
          <ChevronDown aria-hidden />
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Positioner sideOffset={8} align="start" className="z-50">
            <Popover.Popup
              aria-label="Configs on this dashboard"
              className="flex w-80 flex-col gap-3 rounded-sm border border-line bg-raised p-4 text-sm text-text outline-none"
            >
              <ul className="flex max-h-72 [scrollbar-width:thin] flex-col overflow-y-auto">
                {listed.map((config) => {
                  const isLeftOut = !covered.includes(config)
                  const action = isLeftOut ? "Put back" : "Leave out"
                  return (
                    <li key={config} className="flex items-center gap-2">
                      <span
                        title={config}
                        className={cn(
                          "min-w-0 flex-1 truncate font-mono",
                          isLeftOut && "text-muted line-through"
                        )}
                      >
                        {config}
                      </span>
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`${action} ${config}`}
                        onClick={() =>
                          onChange(
                            (isLeftOut ? putBack : leaveOut)(scope, config)
                          )
                        }
                      >
                        {action}
                      </Button>
                    </li>
                  )
                })}
              </ul>
              {others.length > 0 && (
                <Combobox
                  items={others}
                  value={null}
                  onValueChange={(config: string | null) =>
                    config && onChange(include(scope, config))
                  }
                  autoHighlight
                >
                  <ComboboxPrimitive.Trigger
                    render={<Button variant="outline" size="sm" />}
                  >
                    Add a config
                  </ComboboxPrimitive.Trigger>
                  <ComboboxContent className="w-72">
                    <ComboboxInput
                      showTrigger={false}
                      aria-label="Find a config to add"
                    />
                    <ComboboxEmpty>No match</ComboboxEmpty>
                    <ComboboxList>
                      {(config: string) => (
                        <ComboboxItem key={config} value={config}>
                          <span className="font-mono">{config}</span>
                        </ComboboxItem>
                      )}
                    </ComboboxList>
                  </ComboboxContent>
                </Combobox>
              )}
            </Popover.Popup>
          </Popover.Positioner>
        </Popover.Portal>
      </Popover.Root>
    </div>
  )
}
