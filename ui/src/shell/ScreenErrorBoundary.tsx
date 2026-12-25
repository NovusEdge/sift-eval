import { Component, type ReactNode } from "react"

import { ScreenError } from "./ScreenFrame"

type Props = {
  /** The address of the screen. A new one clears the error and draws the screen again. */
  address: string
  children: ReactNode
}
type State = { error: Error | null; address: string }

/**
 * Keeps an error thrown while a screen draws inside `<main>`, so the sidebar still works.
 * It is not reset by a key on the address, which would mount the trial screen again for each trial.
 */
export class ScreenErrorBoundary extends Component<Props, State> {
  state: State = { error: null, address: this.props.address }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error }
  }

  static getDerivedStateFromProps(
    { address }: Props,
    state: State
  ): State | null {
    return address === state.address ? null : { error: null, address }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <section aria-label="Screen error" className="flex h-svh flex-col p-10">
        <ScreenError title="Could not show this screen" error={error} />
      </section>
    )
  }
}
