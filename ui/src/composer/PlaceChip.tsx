import { AppWindow } from "lucide-react"

import {
  Attachment,
  AttachmentContent,
  AttachmentDescription,
  AttachmentMedia,
  AttachmentTitle,
} from "@/components/ui/attachment"

import { type Place, placeText } from "./place"

/** The screen a message goes with. It has no cross: the screen is always sent. */
export function PlaceChip({ place }: { place: Place }) {
  return (
    <Attachment
      size="xs"
      title={`Sent with your message: ${placeText(place)}`}
      className="min-w-0 flex-nowrap gap-0 rounded-full border-dashed bg-transparent pr-2.5 pl-1.5"
    >
      <AttachmentMedia className="mx-1 aspect-auto w-auto! overflow-visible bg-transparent">
        <AppWindow aria-hidden className="text-muted" />
      </AttachmentMedia>
      <AttachmentContent className="flex max-w-96 items-baseline gap-2">
        <span className="sr-only">Sent with your message:</span>
        <AttachmentTitle className="shrink-0">{place.screen}</AttachmentTitle>
        {place.filters.length > 0 && (
          <AttachmentDescription className="mt-0">
            {place.filters.join(" · ")}
          </AttachmentDescription>
        )}
      </AttachmentContent>
    </Attachment>
  )
}
