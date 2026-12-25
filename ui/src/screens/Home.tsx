import { Plus } from "lucide-react"
import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { Button } from "@/components/ui/button"
import type { EvalEntry, EvalList } from "@/lib/api"
import { byLastRun } from "@/lib/data/evalList"
import { useSettingsFiles } from "@/lib/settingsFile"
import type { ApiState } from "@/lib/useApi"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { EvalCard } from "./home/EvalCard"
import { NewEvalDialog } from "./home/newEval/NewEvalDialog"

const GRID = "grid grid-cols-[repeat(auto-fill,minmax(22rem,1fr))] gap-4"

export function Home({
  evals: list,
  onCreated,
}: {
  evals: ApiState<EvalList>
  onCreated: (entry: EvalEntry) => void
}) {
  // No eval's settings here, only the person's.
  useSettingsFiles(undefined)
  const [isCreateOpen, setCreateOpen] = useState(false)
  const evals = list.data?.evals ?? []
  const folders = list.data?.new_eval_folders ?? []
  const canAdd = list.data?.can_add_folders ?? false
  const canCreate = folders.length > 0 || canAdd
  const create = canCreate && (
    <Button size="lg" onClick={() => setCreateOpen(true)}>
      <Plus aria-hidden />
      New eval
    </Button>
  )
  const isEmpty = list.data !== null && evals.length === 0

  return (
    <>
      <ScreenFrame
        title="Evals"
        showFilters={false}
        actions={!isEmpty && create}
        error={list.error}
        data={list.data}
        loading={list.loading && <CardSkeletons />}
        empty={isEmpty && !create && "No evals"}
      >
        {isEmpty ? (
          // With nothing to list, creating one is what the screen is for.
          <div className="m-auto flex flex-col items-center gap-4">
            <p className="text-muted">No evals</p>
            {create}
            <p className="font-mono text-xs break-all text-muted">
              {folders[0]}
            </p>
          </div>
        ) : (
          <div className={GRID}>
            {byLastRun(evals).map((entry) => (
              <EvalCard key={entry.path} entry={entry} />
            ))}
          </div>
        )}
      </ScreenFrame>
      {canCreate && (
        <NewEvalDialog
          isOpen={isCreateOpen}
          onOpenChange={setCreateOpen}
          folders={folders}
          canAdd={canAdd}
          evals={evals}
          onCreated={onCreated}
        />
      )}
    </>
  )
}

function CardSkeletons() {
  return (
    <div className={GRID}>
      {[0, 1, 2].map((card) => (
        <Skeleton key={card} shape="block" height={288} />
      ))}
    </div>
  )
}
