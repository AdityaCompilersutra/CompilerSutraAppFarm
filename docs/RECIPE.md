# SPDX-License-Identifier: Apache-2.0

# Recipe authoring

A version lives at `apps/<type>/<name>/versions/<ver>/recipe.json`.
Schema: [`schemas/recipe.schema.json`](../schemas/recipe.schema.json).

## Minimum

```json
{
  "version": "1.0.0",
  "source": { "kind": "archive", "url": "https://example.com/app-1.0.0.tar.gz", "ref": "" },
  "build": { "system": "configure", "args": [] },
  "test": { "command": ["./app", "--version"], "timeout_sec": 60 }
}
```

## Source

| `kind` | When |
|--------|------|
| `git` (default) | `url` + `ref` (tag/commit). Submodules are fetched shallow. |
| `archive` | Release tarball. Prefer this when git needs autotools bootstrap or baseruby. |
| `local` | Path relative to the version dir (e.g. `"url": "tree"`) — used by in-tree apps like `hpc/saxpy`. |

## Dual backend (`targets`)

Most apps are CPU-only. For the same app under CPU and a GPU backend:

1. Set `backends: ["cpu", "hip"]` (concrete names only — not `gpu`) in `app.json`.
2. Use `schema_version: 2` and a `targets` map in `recipe.json` with per-backend `build` / `test` / `perf` overrides.
3. Run with `csfarm run <app>@<ver> --backend cpu` or `--backend hip`.
4. If readiness fails (no HIP runtime/device), the cell is **UNAVAILABLE** — AppFarm does **not** silently fall back to CPU under a HIP label.

Example: `apps/hpc/saxpy/`. Normative contracts: [`DESIGN-CPU-GPU-MATRIX.md`](DESIGN-CPU-GPU-MATRIX.md).

## Build systems

`cmake` · `configure` · `make` · `meson` · `custom` (`commands` is a list of argv lists).

`meson` builds need `meson` and `ninja`. Both are installed with csfarm, and meson builds look for them in the interpreter's script dir, in `tools/bin`, on `PATH`, and in the `pip install --user` and Homebrew dirs. `build.args` is passed to `meson setup`.

Set `build.platforms` (for example `["linux"]`) when an app only builds on certain host OSes. Allowed values are `linux`, `darwin`, `windows`, `freebsd`, `openbsd`, and `netbsd`. On any other host `csfarm run` reports `unavailable` (exit 2) without fetching, and `scripts/batch_run.py` records the app as skipped. Example: `apps/systems/busybox/versions/1.37.0/recipe.json`.

Use `build.platform_args` to append build args only on one host OS. Example: `apps/graphics/cairo/versions/1.18.2/recipe.json` disables the X11 backends and other optional features on `darwin`.

Use `build.platform_targets` to compile only some meson targets on one host OS. The cairo recipe builds only `src/cairo` on `darwin`.

Keep builds CI-friendly: no network after fetch, no `sudo`, no full `make check` unless that is the point.

## Test

- **Functional** (tier-1): round-trip, eval, or `nginx -t` with a local prefix.
- **Smoke**: `--version` / artifact `test -f` — say so in the version README.
- Timeouts: 30–120s for smoke; longer only if the binary is slow to start.

## Perf

`perf.csperf.workload` should do a little work, not only `--version`, when you care about timing.
Without `csperf` on `PATH`, AppFarm writes **wall-clock** samples (`tool: csfarm`, `hardware_counters: false`).
That is not a hardware performance claim. See [PERF.md](PERF.md).

## Checklist

- [ ] `csfarm plan type/name@version --flags baseline` resolves
- [ ] `csfarm run type/name@version --flags baseline --skip-perf` is green
- [ ] Do not commit `cache/`, `work/`, or `results/`
