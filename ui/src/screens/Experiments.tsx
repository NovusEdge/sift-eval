import { Skeleton } from "@/components/fabricui/skeleton"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

export function Experiments() {
  const { summary } = useEvalData()
  return (
    <ScreenFrame
      title="Experiments"
      loading={summary.loading && <Skeleton shape="block" height={320} />}
      error={summary.error}
      data={summary.data}
    />
  )
}
