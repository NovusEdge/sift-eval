import { Skeleton } from "@/components/fabricui/skeleton"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

export function Failures() {
  const { summary } = useEvalData()
  return (
    <ScreenFrame
      title="Failures"
      loading={summary.loading && <Skeleton shape="block" height={320} />}
      error={summary.error}
      data={summary.data}
    />
  )
}
