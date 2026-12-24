import { TriangleAlert } from "lucide-react"

/** Says that a part of the trial's record is missing, or that its grade is out of date. */
export function Warning({ children }: { children: string }) {
  return (
    <span className="inline-flex items-center gap-2 align-top font-mono text-undecided">
      <TriangleAlert role="img" aria-label="Warning" className="size-4" />
      {children}
    </span>
  )
}
