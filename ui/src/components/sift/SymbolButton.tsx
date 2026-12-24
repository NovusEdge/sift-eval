import type { ComponentProps, ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

/** A minor action: one symbol in a grey square. `label` is its hover title and its name. */
export function SymbolButton({
  label,
  size = "default",
  className,
  children,
  ...props
}: Omit<
  ComponentProps<typeof Button>,
  "size" | "variant" | "className" | "children"
> & {
  label: string
  size?: "default" | "small"
  className?: string
  children: ReactNode
}) {
  return (
    <Button
      variant="secondary"
      size={size === "small" ? "icon-xs" : "icon-lg"}
      title={label}
      aria-label={label}
      className={cn("bg-raised hover:border-line hover:bg-raised", className)}
      {...props}
    >
      {children}
    </Button>
  )
}
