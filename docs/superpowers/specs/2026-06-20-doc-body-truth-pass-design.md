# Documentation Body Truth Pass — Design

- **Date:** 2026-06-20
- **Status:** Implemented (commits `c2d059e`, `dd283c9`, `9ce8af9`, `d815d5f`; verified against live `/openapi.json` 2026-07-03)
- **Track:** Refactor phase-1 (follow-up to the doc-truth pass)
- **Branch:** `refactor/perf` (current)
- **Behavior change:** None. Documentation only; no `.py` deletions.

---

## 1. Context & Problem

The doc-truth pass (commits `b6823b7..f78e7e3`) rewrote the *heads* of the 9
backend docs to describe the real architecture. The final whole-branch review
confirmed every rewritten head is accurate — but explicitly flagged that some
doc *bodies* below the rewritten heads still carry stale content that survived
the head-only scope.

A broader body audit (run 2026-06-20) confirms the residue is small and
specific — the head rewrites already pulled most bodies into line. The
remaining confirmed inaccuracies:

| Location | Stale content | Reality |
| --- | --- | --- |
| `api/routes/CLAUDE.md` body | Documents endpoint sections for 4 route modules as if live: `kb_hooks.py`, `analytics/classifications.py`, `analytics/status.py`, `analytics/suggest_tags.py` | None are in the 18-router `_ROUTE_REGISTRY`; none are imported anywhere; `kb_hooks.py` defines no router at all. They serve no traffic. |
| `api/apps/CLAUDE.md:119` | "Stores `original_create_time` in `meta` JSONB" | `meta` columns are SQLAlchemy `JSON`, not `JSONB` (`api/models.py`) |
| `api/CLAUDE.md` body (~line 326) | References `apps/main_analyzer.py` | No such file exists in `api/apps/` |

The audit also checked for other non-existent `.py` references and stale
fact-signals (`JSONB`, `async-first`, `ondelete`/`CASCADE`, `GIN`,
`create_async_engine`, `AsyncSession` as current) across all four large docs.
Only the rows above surfaced. Note: `routes/CLAUDE.md` mentions
`routes.analytics.duplicates` — but correctly, as "optional/absent" (it is the
one deliberately known-absent router). That is accurate and is **not** a fix.

### Why the 4 route modules are a documentation problem, not just dead code

They exist on disk, so they are dead-end *removal* candidates (a separate
follow-up). But the doc presents them as **live, traffic-serving endpoints**
with full request/response tables. A developer reading the body would call
`GET /api/analytics/status/health` and get a 404 — it is the one place the doc
head tells the truth (lists 18 routers) while the body still misleads.

Verified status (2026-06-20):

| Module | Defines router? | Endpoints | Imported anywhere? | In `_ROUTE_REGISTRY`? |
| --- | --- | --- | --- | --- |
| `routes/kb_hooks.py` | no | 0 | no | no |
| `routes/analytics/classifications.py` | yes | 1 | no | no |
| `routes/analytics/status.py` | yes | 1 | no | no |
| `routes/analytics/suggest_tags.py` | yes | 1 | no | no |

---

## 2. Goals

1. Make the doc *bodies* tell the truth, matching the already-correct heads.
2. Ensure `api/routes/CLAUDE.md` documents only routes that actually serve
   traffic (the live 18), with endpoint paths matching real `@router`
   decorators.
3. Hand the 4 dead route modules off to the dead-end removal pass so the `.py`
   files are not silently forgotten when their doc sections are removed.

## 3. Non-Goals (scope fences)

- ❌ **No `.py` deletions.** Removing the 4 dead route files is the dead-end
  removal pass's job, not this one. This pass only edits docs.
- ❌ **No Clean Architecture.** Same standing constraint.
- ❌ **No behavior change.**
- ❌ **No line-by-line full-body audit** of all docs. The 2026-06-20 audit
  showed low yield; this pass fixes the confirmed inaccuracies plus a light
  verification sweep, not an exhaustive re-read.
- ❌ **No head rewrites.** The heads are already correct (doc-truth pass).

---

## 4. Scope of changes

### 4.1 `api/routes/CLAUDE.md` (the main work)

- **Remove** the body endpoint sections for the 4 dead modules
  (`kb_hooks`, `analytics/classifications`, `analytics/status`,
  `analytics/suggest_tags`) entirely — per the user decision, no "orphaned"
  note is left in the doc. (The handoff in §5 preserves the removal signal
  elsewhere.)
- **Align** the remaining endpoint documentation to the live 18 registered
  routers: verify each documented endpoint path/method against the actual
  `@router.<method>(...)` decorators in the corresponding live route file, and
  correct any drift (stale paths, renamed endpoints, removed handlers).
- Keep the already-correct head (the 18-router registry description).

### 4.2 `api/apps/CLAUDE.md`

- Line ~119: change "`meta` JSONB" → "`meta` (SQLAlchemy `JSON`)".
- Light scan of the rest of the body for other stale fact-signals; fix any
  found (audit suggests none remain, but confirm during implementation).

### 4.3 `api/CLAUDE.md`

- Remove the `apps/main_analyzer.py` reference (~line 326). If it sits in a
  command/example, rewrite the example to use a real module or drop it.
- Light scan for other non-existent file references.

### 4.4 `docs/CLAUDE.md` + `api/CLAUDE.md` bodies (light sweep)

- Verification sweep only: confirm no remaining non-existent `.py` reference,
  no `JSONB`/`async-first`/FK-cascade/`GIN` presented as current, no surviving
  Clean-Architecture framing in the bodies. Fix anything found. The audit
  indicates little-to-none here — this is a confirmation step, not a rewrite.

---

## 5. Coordination handoff (to the dead-end removal pass)

Removing the 4 dead modules' doc sections must not erase the fact that the
`.py` files still exist and need deletion. Record them where the removal pass
already looks — the **phase-1 spec's dead-end inventory (§5.1)** of
`docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md`,
not in any CLAUDE.md:

Add to §5.1 (confirmed dead, remove in follow-up):

| Path | Evidence | Status |
| --- | --- | --- |
| `api/routes/kb_hooks.py` | 0 importers, defines no router, not in `_ROUTE_REGISTRY` | DEAD |
| `api/routes/analytics/classifications.py` | 0 importers, router defined but never registered | DEAD |
| `api/routes/analytics/status.py` | 0 importers, router defined but never registered | DEAD |
| `api/routes/analytics/suggest_tags.py` | 0 importers, router defined but never registered | DEAD |

This edit to the phase-1 spec is the one allowed change outside the four doc
bodies, because it is the coordination record that the chosen "remove
entirely" option depends on.

---

## 6. Verification (grep-based, per the doc-truth-pass pattern)

- No CLAUDE.md references a non-existent `.py` file:
  `grep -roE 'apps/[a-z_]+\.py|routes/[a-z_/]+\.py'` over the docs → every hit
  resolves to a real file (except the deliberately-absent
  `routes/analytics/duplicates.py`, which appears only in the "optional/absent"
  context).
- No `JSONB` presented as current in any doc body (only truthful negations like
  "not `JSONB`").
- `api/routes/CLAUDE.md` contains no endpoint section for `kb_hooks`,
  `classifications`, `status`, or `suggest_tags`.
- Spot-check: a sample of documented endpoint paths in `routes/CLAUDE.md` match
  real `@router` decorators in the live route files.

---

## 7. Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Removing doc sections loses the removal signal for the 4 dead files | §5 handoff records them in the phase-1 dead-end inventory |
| "Align endpoints to reality" balloons into rewriting all of `routes/CLAUDE.md` | Scope is: remove the 4 dead sections + correct drift in existing live sections, not re-author them |
| Mistaking a deliberately-absent router for a dead one | `routes.analytics.duplicates` is known-absent/optional and already documented correctly — do not touch it |
| Body audit misses a stale claim | The light sweep (§4.4) is a net; remaining bodies were already pulled into line by the head rewrites |

---

## 8. Acceptance Criteria

- [ ] `api/routes/CLAUDE.md` documents only the live 18 routers; no endpoint
      section remains for `kb_hooks`, `classifications`, `status`, or
      `suggest_tags`.
- [ ] `api/apps/CLAUDE.md` no longer says `JSONB`; says `JSON`.
- [ ] `api/CLAUDE.md` no longer references `apps/main_analyzer.py` (or any other
      non-existent module).
- [ ] No CLAUDE.md body presents a non-existent file or a stale fact as current.
- [ ] The 4 dead route modules are recorded in the phase-1 spec's §5.1 dead-end
      inventory.
- [ ] No `.py` file changed; no file deleted.
