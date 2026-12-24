import { motion, useReducedMotion } from "motion/react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrial } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { ScreenFrame } from "@/shell/ScreenFrame"

export function TrialPanel({
  task,
  configSlug,
  trialId,
}: {
  task: string
  configSlug: string
  trialId: string
}) {
  const { data, loading, error } = useApi(
    () => fetchTrial(task, configSlug, trialId),
    [task, configSlug, trialId]
  )
  const prefersReducedMotion = useReducedMotion()

  return (
    <motion.aside
      initial={{ x: "100%" }}
      animate={{ x: 0 }}
      exit={{ x: "100%" }}
      transition={{
        duration: prefersReducedMotion ? 0 : 0.25,
        ease: "easeOut",
      }}
      className="fixed inset-y-0 right-0 z-40 w-[560px] max-w-full border-l border-line bg-surface"
    >
      <ScreenFrame
        title="Trial"
        showFilters={false}
        loading={loading && <Skeleton shape="block" height={320} />}
        error={error}
        data={data}
      />
    </motion.aside>
  )
}
