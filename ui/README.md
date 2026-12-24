# sift UI

A web UI for the results of one eval: pass rates, failures, single trials, agents and experiments. It reads them from `sift serve`, which must run on exactly one eval, on port 8765, and keeps its terminal:

```bash
sift serve <eval> --port 8765
```

Then, in a second terminal, from this `ui/` directory:

```bash
pnpm install
pnpm dev
```

The dev server prints its address and passes `/api` on to port 8765. Add `?fixtures=1` to the address to see sample data without a server. `sift serve` still shows its own older page at `/`, not this UI.

Checks, which CI runs too: `pnpm typecheck`, `pnpm lint`, `pnpm test` and `pnpm build`.
