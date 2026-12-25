import { useSyncExternalStore } from "react"

/** State by key that outlives the screens, which unmount when the person opens another one. */
export function keptState<Value extends object>(initial: Value) {
  const values = new Map<string, Value>()
  const listeners = new Set<() => void>()

  function subscribe(listener: () => void) {
    listeners.add(listener)
    return () => void listeners.delete(listener)
  }
  const read = (key: string) => values.get(key) ?? initial

  return {
    read,
    change(key: string, change: Partial<Value>) {
      values.set(key, { ...read(key), ...change })
      listeners.forEach((listener) => listener())
    },
    use: (key: string) => useSyncExternalStore(subscribe, () => read(key)),
  }
}
