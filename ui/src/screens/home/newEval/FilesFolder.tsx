import { useCallback, useState } from "react"
import { createPortal } from "react-dom"

import { Folder } from "@/components/fabricui/folder"
import { useSettings } from "@/lib/settings"

/** Fabric Kit's Folder, open, with a paper for each file and the eval's name on its front. */
export function FilesFolder({
  name,
  files,
}: {
  name: string
  files: string[]
}) {
  const { settings } = useSettings()
  const [front, setFront] = useState<Element | null>(null)
  // The folder has no place for a title, so one is put into its front, where it tips with it.
  const findFront = useCallback((node: HTMLDivElement | null) => {
    setFront(node?.querySelector(".fdr-front") ?? null)
  }, [])

  return (
    // sift's `data-theme` is its preset and the folder's white cloth hangs on
    // `data-theme="light"`. A wrapper carries it, which the folder's picture of itself
    // keeps too; `<html data-mode>` would not reach that picture.
    <div
      ref={findFront}
      data-theme={settings.mode === "light" ? "light" : undefined}
    >
      <Folder
        label="Files to be written"
        defaultOpen
        data-named=""
        className="h-80 w-80"
      >
        {files.map((file) => (
          // Centred, where a fanned paper's tilt moves the text least.
          <span
            key={file}
            className="truncate text-center font-mono text-[11px] leading-4"
          >
            {file}
          </span>
        ))}
      </Folder>
      {front &&
        createPortal(
          // High on the front: the folder blurs its lower half away.
          <span className="absolute inset-x-4 top-4 truncate text-center font-mono text-sm text-text">
            {name}
          </span>,
          front
        )}
    </div>
  )
}
