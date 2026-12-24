# Frontend

The site is one Next.js app in `frontend/`: the start page at `/` and ten app pages under
`app/(app)/` that share the rack sidebar. Its idea is that you stand in the machine room you are
investigating, so every 3D object stands for something real in the data.

## The 3D parts

| Part | Where | What it shows | Code |
| --- | --- | --- | --- |
| Machine hall | `/` | The sample incident told while you walk: alert, faulty rack, evidence, abstention gate, results, app | `components/hall`, `components/landing` |
| Wall of drives | `/`, results | One drive per recorded benchmark incident; red ones are the wrong first guesses. Pointing at one names it | `components/hall/scene.ts` |
| Machine room | `/command`, `/topology`, reports | One cabinet per service. The light behind its door is the strength of its metrics, logs and traces findings, cables are observed calls, never proof of cause | `components/room` |
| Rack sidebar | all app pages | One blade per page. Hover and focus slide it out and show the page's photograph; the patch cable marks the current page | `components/rack` |
| Photo wall | page headers | A photograph cut into drives that react to the pointer | `components/photo-wall` |
| Plates, keys, sleds, drawers | all app pages | Plain CSS depth, no canvas | `components/depth.tsx`, `app/globals.css` |

The start page's figures come from `public/demo/landing.json`. Nothing in it is typed by hand: after
`scripts/export_static_demo.py`, run `scripts/export_landing_facts.py`, which runs the real pipeline
on the sample incident and recounts the benchmark cases.

## When there is no 3D

`lib/can-3d.ts` decides once per page. Reduced motion, a missing WebGL 2 or a browser that would
draw on the processor get still versions with the same content: rendered pictures on the start page,
cabinets without a canvas in the machine room. A lost graphics context falls back the same way.
Add `?3d=off` or `?3d=on` to an address to force either version, for example to compare them or in
tests.

## The Evidence Gate page

`/workbench` shows made-up recordings with real results. `scripts/export_workbench_demo.py` builds the
recordings and runs the product's own code on them. Run it again after a change to `diff`, `verify`,
`doctor`, `memory` or their thresholds: `tests/unit/test_m36_workbench_demo.py` fails until then.

- In the demo the page shows those results. Only drafts are checked in the browser (`lib/verify.ts`),
  since visitors write their own. `tests/e2e/verify.spec.ts` compares that checker with the Python one,
  so change both together.
- With a backend, `useAnswer()` in `lib/workbench.ts` sends the recording there. Errors are shown, and
  the demo's results never stand in for a missing answer.
- `components/ledger.tsx` is the table to sort, filter and open. In a narrow space its rows become cards.

## Rules worth keeping

- A scene is loaded with `import()`, draws only while it is on screen, and is disposed on leaving.
- Everything that can be done in a scene can be done with a button: cabinets, blades and chapters
  are normal links and buttons in reading order.
- What a page draws may depend on demo mode only through `useDemo()` in `lib/queries.ts`. The public
  site learns from its address that it is a demo, so the server cannot know it for certain.
- `lib/signals.ts` holds the colours of metrics, logs and traces, their plain wording, and the
  measured limits below which a finding is no more than healthy systems show.
- `lib/readings.ts` names the ranker's inputs. A new input needs a name there.
- Photographs are real, openly licensed and served from this repository. Sources, licences and
  changes: [ATTRIBUTION.md](../../frontend/public/photos/ATTRIBUTION.md). The textures are rebuilt
  with `frontend/scripts/build-hall-images.mjs`.

## Tests

`npm run e2e` in `frontend/` builds the public demo as it is deployed, without any settings, and
checks every page on a desktop and a phone:
no console errors, no sideways scrolling, no serious accessibility findings, plus the main paths.
`tests/e2e/3d.spec.ts` forces 3D on and checks that the hall, the room and the photo wall are drawn.
`npx playwright test -c playwright.live.config.ts` runs the app against a real backend on port 8000.
Start that backend as the `live-e2e` job in `.github/workflows/ci.yml` does: read only, with an
analyst key in `OPSWEAVE_API_KEY_ANALYST`. Without the key, the upload test is skipped.
