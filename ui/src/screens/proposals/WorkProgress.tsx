import { Progress } from "@/components/fabricui/progress"

export function WorkProgress({
  title,
  done,
  total,
  note,
}: {
  title: string
  done: number
  total: number
  note: string
}) {
  return (
    <div className="flex flex-col gap-2.5 text-sm">
      <p className="flex justify-between gap-4">
        <span className="font-medium">{title}</span>
        <span className="font-mono">
          {done} of {total}
        </span>
      </p>
      <Progress
        size="lg"
        value={total > 0 ? (done / total) * 100 : 0}
        aria-label={title}
        aria-valuetext={`${done} of ${total}`}
      />
      <p className="text-muted">{note}</p>
    </div>
  )
}
