# sift UI

A web UI for the results of your evals: pass rates, failures, single trials, agents and experiments. It reads them from `sift serve`, on one eval or several, on its default port 7438, and keeps its terminal:

```bash
sift serve <eval> [<eval> ...]
```

Then, in a second terminal, from this `ui/` directory:

```bash
pnpm install
pnpm dev
```

The dev server prints its address and passes `/api` on to port 7438, or to the address in `SIFT_URL`. Add `?fixtures=1` to the address to see sample data without a server. An installed sift that carries the built UI serves it itself; a checkout serves its own older page until the build is copied to `src/sift_eval/ui/`.

Checks, which CI runs too: `pnpm typecheck`, `pnpm lint`, `pnpm test` and `pnpm build`.

The types of the server's answers are generated from the models in `src/sift_eval/api_models.py`. After a change to an answer, change its model, run `pnpm gen:api` (it needs `uv`) and commit `openapi.json` and `src/lib/api.generated.ts`. CI fails when they are out of date.
