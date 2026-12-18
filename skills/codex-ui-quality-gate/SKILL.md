---
name: codex-ui-quality-gate
description: Verify frontend and visual changes with browser-based checks. Use when Codex edits UI, CSS, layout, responsive behavior, canvas/WebGL, images, animations, forms, navigation, accessibility, or any local web app that should be visually inspected before delivery.
---

# Codex UI Quality Gate

Use this skill after frontend changes and before the final report.

## Shared Development Contract

<!-- workflow-invariant: shared-contract -->
<!-- workflow-invariant: ui-handoff -->

Read and follow [`../../rules/development-workflow.md`](../../rules/development-workflow.md). This skill supplies UI verification evidence; durable product edits remain owned by `codex-implementation`.

## Subagent UI Checks

Check a local change directly. When authorized, delegate independent routes or device checks only if the worker can access the browser and the split saves work.

- Give the worker the URL, viewport targets, changed surfaces, interactions to exercise, and artifact rules.
- Ask for concise evidence: route, viewport, overflow status, console status, interactions tested, and screenshots path only if kept intentionally.
- Parent still decides whether visual quality is acceptable and whether more fixes are needed.

## Verification Steps

1. Start or reuse the local dev server when the app needs one.
2. Open the relevant page using the best available browser path:
   - Browser plugin / Codex in-app browser
   - Playwright
   - Puppeteer with installed Chrome
   - static DOM/CSS checks as a last resort
3. Select viewports from the product's supported devices and the change's impact. For responsive surfaces supporting desktop and mobile, cover both (for example `1280x800` and `360x720`); desktop-only products need only supported desktop targets. For a local visual edit, inspect the affected surface without expanding to unrelated devices or routes.
4. Inspect:
   - layout stability
   - text overflow
   - obvious contrast issues
   - keyboard and pointer interactions
   - loading, empty, error, and success states when applicable
   - console errors
5. For canvas, WebGL, maps, or generated media, verify pixels are nonblank and correctly framed.
6. For normal DOM UI, capture or inspect visual evidence for each changed viewport when tooling supports it.
7. Record any finding with the affected route, viewport, state, and observed evidence. Return findings that require durable edits to `codex-implementation`, then re-run this quality gate on the affected viewport and state.

## Browser Probes

Use concrete probes when possible:

- Route and viewport size.
- Console errors and warnings.
- Page-level overflow: `document.documentElement.scrollWidth > window.innerWidth`.
- Element overflow: important elements with `scrollWidth > clientWidth`.
- Bounds overflow: changed elements whose bounding box extends beyond the viewport.
- Relevant interactions or state transitions when the change affects behavior or state-dependent presentation; static content needs visual inspection only.

Be careful with mobile emulation flags; they can change the CSS viewport in ways that hide or invent responsive issues.

Reuse recorded browser evidence when the final UI, relevant environment, supported targets, and expected states are unchanged, following the shared contract. After a fix, rerun affected states/viewports and any checks whose evidence was invalidated; do not repeat unaffected coverage merely to enter the final reporting phase.

Keep browser verification artifacts tidy:

- Store screenshots under an intentional path such as `docs/qa-screenshots/` only when the project should keep them.
- Keep temporary browser profiles outside the repo, or remove them before final delivery.
- Add ignore rules for generated screenshots/profiles when they are local-only evidence.
- Do not let Chrome profile files, caches, or raw automation logs become project deliverables.

## Design Discipline

- Match the existing app conventions before adding new visual language.
- Prefer dense, usable product UI over decorative marketing layout for tools and dashboards.
- Do not hide core workflows behind explanatory text.
- Keep fixed-format controls dimensionally stable.
- Avoid text overlap and viewport-scaled font sizes.

## Final Report

Mention:

- acceptance IDs or expected outcomes covered by the UI evidence
- URL checked
- viewport sizes or device classes checked
- visible changed surfaces inspected
- console status
- interactions or states exercised
- tests or browser checks run
- any UI states not verified

Do not report the UI gate as passing while a finding has been returned for implementation and not re-verified.

If a browser check could not run, say why and provide the strongest substitute check that did run.
