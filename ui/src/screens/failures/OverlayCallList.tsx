import { cn } from "@/lib/utils"

import { type OverlayCall, shortPath } from "./overlayCalls"

/**
 * The tool calls that named the folder of a task's hidden tests: the turn, the tool and the
 * file, with the full path on hover. The check's notes say the same in one long sentence.
 */
export function OverlayCallList({
  calls,
  className,
}: {
  calls: OverlayCall[]
  className?: string
}) {
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <p className="font-sans">
        The agent named the folder that holds the hidden tests:
      </p>
      <ul className="flex flex-col gap-0.5 font-mono text-xs">
        {calls.map(({ turn, tool, paths }) =>
          paths.map((path) => (
            <li key={`${turn} ${tool} ${path}`} className="flex gap-3">
              <span className="whitespace-nowrap text-muted">turn {turn}</span>
              <span className="whitespace-nowrap">{tool}</span>
              <span title={path} className="min-w-0 truncate text-muted">
                {shortPath(path)}
              </span>
            </li>
          ))
        )}
      </ul>
    </div>
  )
}
