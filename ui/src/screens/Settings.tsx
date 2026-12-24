import { Check } from "lucide-react"
import { type ReactNode, useId, useState } from "react"

import type { ThemeMode, ThemeName } from "@/components/theme-provider"
import { Input } from "@/components/ui/input"
import { formatCost } from "@/lib/data/cost"
import { isThreshold, useSettings } from "@/lib/settings"
import { useLocalOnlyReason } from "@/lib/settingsFile"
import { cn } from "@/lib/utils"
import { ScreenFrame } from "@/shell/ScreenFrame"

const THEMES: { name: ThemeName; label: string }[] = [
  { name: "periwinkle", label: "Periwinkle" },
  { name: "lavender", label: "Lavender" },
]

const MODES: { name: ThemeMode; label: string }[] = [
  { name: "dark", label: "Dark" },
  { name: "light", label: "Light" },
]

export function Settings() {
  const { settings, isSaved, updateSettings } = useSettings()
  const { theme, mode, regressionThreshold, currency, showProvider } = settings
  const localOnlyReason = useLocalOnlyReason()

  return (
    <ScreenFrame title="Settings" showFilters={false}>
      <div className="flex flex-col gap-4">
        <SettingRow data-block="settings.theme" title="Theme" role="radiogroup">
          <div className="flex flex-wrap gap-4">
            {THEMES.map(({ name, label }) => (
              <ThemeSwatch
                key={name}
                name={name}
                label={label}
                isSelected={name === theme}
                onSelect={() => updateSettings({ theme: name })}
              />
            ))}
          </div>
        </SettingRow>

        <SettingRow title="Mode" role="radiogroup">
          <div className="flex flex-wrap gap-6">
            {MODES.map(({ name, label }) => (
              <label
                key={name}
                className="flex cursor-pointer items-center gap-2 text-sm"
              >
                <input
                  type="radio"
                  name="mode"
                  value={name}
                  checked={name === mode}
                  onChange={() => updateSettings({ mode: name })}
                  className="size-4 accent-accent"
                />
                {label}
              </label>
            ))}
          </div>
        </SettingRow>

        <SettingRow title="Regression threshold">
          <NumberField
            label="Threshold in points"
            value={regressionThreshold}
            max={100}
            isAllowed={isThreshold}
            requirement="Enter a number from 0 to 100."
            onChange={(points) =>
              updateSettings({ regressionThreshold: points })
            }
          />
          <Note>
            Sets this UI&apos;s warning marks only. A pass rate is marked when
            its range is wider than this.
          </Note>
        </SettingRow>

        <SettingRow data-block="settings.currency" title="Currency">
          <div className="flex flex-wrap items-start gap-4">
            <SymbolField
              value={currency.symbol}
              onChange={(symbol) =>
                updateSettings({ currency: { ...currency, symbol } })
              }
            />
            <NumberField
              label="Rate per US dollar"
              value={currency.rate}
              isAllowed={(rate) => rate > 0}
              requirement="Enter a number above 0."
              onChange={(rate) =>
                updateSettings({ currency: { ...currency, rate } })
              }
            />
          </div>
          <Note>
            sift records dollars. A cost of 1 dollar shows as{" "}
            <span className="font-mono text-text">
              {formatCost(1, currency)}
            </span>
            .
          </Note>
        </SettingRow>

        <SettingRow title="Provider">
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={showProvider}
              onChange={({ target }) =>
                updateSettings({ showProvider: target.checked })
              }
              className="size-4 accent-accent"
            />
            Show the provider a model was run through
          </label>
          <Note>
            Such as Nebius or opencode, as its logo after the model&apos;s name.
          </Note>
        </SettingRow>

        {/* Last, so that they do not move the field in use. */}
        <Note>
          {localOnlyReason === null
            ? "sift saves these settings to a file."
            : `These settings are kept in this browser only: ${localOnlyReason}.`}
        </Note>
        {!isSaved && (
          <p role="alert" className="text-sm">
            Could not save: the browser refused. These settings will be lost on
            reload.
          </p>
        )}
      </div>
    </ScreenFrame>
  )
}

function SettingRow({
  title,
  role = "group",
  children,
  "data-block": block,
}: {
  /** The name the prune panel hides the row by. */
  "data-block"?: string
  title: string
  role?: "group" | "radiogroup"
  children: ReactNode
}) {
  const titleId = useId()
  return (
    <div
      data-block={block}
      role={role}
      aria-labelledby={titleId}
      className="grid gap-4 rounded-md border border-line p-6 md:grid-cols-[14rem_1fr]"
    >
      <h2 id={titleId}>{title}</h2>
      <div className="flex min-w-0 flex-col gap-4">{children}</div>
    </div>
  )
}

function Note({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted">{children}</p>
}

function ThemeSwatch({
  name,
  label,
  isSelected,
  onSelect,
}: {
  name: ThemeName
  label: string
  isSelected: boolean
  onSelect: () => void
}) {
  return (
    <label title={`${label} theme`} className="w-48 cursor-pointer">
      <input
        type="radio"
        name="theme"
        value={name}
        checked={isSelected}
        onChange={onSelect}
        className="peer sr-only"
      />
      <span
        data-theme={name}
        className={cn(
          "block rounded-md border-2 bg-surface p-4 peer-focus-visible:ring-3 peer-focus-visible:ring-ring/50",
          isSelected ? "border-accent" : "border-line"
        )}
      >
        <svg
          aria-hidden
          viewBox="0 0 160 64"
          className="block w-full fill-none stroke-accent stroke-2"
        >
          <polyline points="0,52 32,46 64,50 96,30 128,22 160,12" />
        </svg>
      </span>
      <span
        className={cn(
          "mt-2 flex items-center gap-2 text-sm",
          isSelected ? "text-text" : "text-muted"
        )}
      >
        {isSelected && <Check aria-hidden className="size-4 text-accent" />}
        {label}
      </span>
    </label>
  )
}

function Field({
  label,
  children,
}: {
  label: string
  children: (inputId: string) => ReactNode
}) {
  const id = useId()
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-sm text-muted">
        {label}
      </label>
      {children(id)}
    </div>
  )
}

/** Saves each keystroke. The store reads an empty symbol as `$`. */
function SymbolField({
  value,
  onChange,
}: {
  value: string
  onChange: (symbol: string) => void
}) {
  /** What is typed. Without it, emptying the field to type another symbol would fill in `$`. */
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <Field label="Symbol">
      {(id) => (
        <Input
          id={id}
          value={draft ?? value}
          maxLength={8}
          autoComplete="off"
          onChange={({ target }) => {
            setDraft(target.value)
            onChange(target.value)
          }}
          onBlur={() => setDraft(null)}
          className="w-24 font-mono"
        />
      )}
    </Field>
  )
}

/**
 * Saves on blur or Enter. Saving each keystroke would store numbers nobody chose: emptying
 * a field that holds 10.92 passes through 10 and 1.
 */
function NumberField({
  label,
  value,
  max,
  isAllowed,
  requirement,
  onChange,
}: {
  label: string
  value: number
  /** Where the field's own up and down controls stop. */
  max?: number
  isAllowed: (value: number) => boolean
  requirement: string
  onChange: (value: number) => void
}) {
  const problemId = useId()
  /** What is typed, while it can differ from the saved value. */
  const [draft, setDraft] = useState<string | null>(null)
  const [isInvalid, setIsInvalid] = useState(false)

  // valueAsNumber is NaN for an empty field, where Number("") would be 0.
  const accepts = (input: HTMLInputElement) =>
    Number.isFinite(input.valueAsNumber) && isAllowed(input.valueAsNumber)

  const save = (input: HTMLInputElement) => {
    if (!accepts(input)) {
      setIsInvalid(true)
      return
    }
    setDraft(null)
    onChange(input.valueAsNumber)
  }

  return (
    <Field label={label}>
      {(id) => (
        <div className="flex flex-wrap items-center gap-4">
          <Input
            id={id}
            type="number"
            min={0}
            max={max}
            step="any"
            value={draft ?? value}
            aria-invalid={isInvalid}
            aria-describedby={isInvalid ? problemId : undefined}
            onChange={({ target }) => {
              setDraft(target.value)
              if (accepts(target)) setIsInvalid(false)
            }}
            onBlur={({ target }) => save(target)}
            onKeyDown={({ key, currentTarget }) => {
              if (key === "Enter") save(currentTarget)
            }}
            // The stock invalid state is red, which here means a failed trial.
            className="w-32 font-mono aria-invalid:border-text aria-invalid:ring-text/20 dark:aria-invalid:border-text dark:aria-invalid:ring-text/20"
          />
          {isInvalid && (
            <p id={problemId} role="alert" className="text-sm">
              {requirement} Still using {value}.
            </p>
          )}
        </div>
      )}
    </Field>
  )
}
