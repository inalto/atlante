# Atlante — UX + visual design spec (original design; research verified 2026-12-08)

## 0. Verified facts
- **WCAG 2.2** (W3C Rec, 12 Dec 2024, https://www.w3.org/TR/WCAG22/): text contrast 4.5:1, large text 3:1 (1.4.3); non-text 3:1 (1.4.11); resize text to 200% (1.4.4); multipoint/path gestures need a single-pointer alternative (2.5.1); target min 24x24 CSS px (2.5.8, AA), 44x44 enhanced (2.5.5).
- **Android**: touch target >= 48x48dp; text contrast 4.5:1, or 3:1 at >=18sp / bold >=14sp (https://developer.android.com/guide/topics/ui/accessibility/apps).
- **Apple HIG** accessibility JSON (https://developer.apple.com/tutorials/data/design/human-interface-guidelines/accessibility.json) contains "44x44 pt", "28x28 pt", "60x60 pt", "4.5:1". Platform mapping (iOS 44 / macOS 28 / visionOS 60) is from memory, not parsed.
- **Window size classes** (https://developer.android.com/develop/ui/compose/layouts/adaptive/use-window-size-classes): width compact <600dp, medium 600-839, expanded 840-1199, large 1200-1599, XL >=1600; height compact <480dp (phones in landscape), medium 480-899, expanded >=900.
- **Grip** (Hoober 2013, http://www.uxmatters.com/mt/archives/2013/02/how-do-users-really-hold-mobile-devices.php): of 780 users touching the screen, 49% one-handed, 36% cradled, 15% two-handed; one-handed use was 67% right thumb. So primary actions go bottom-centre and must not be handed.
- **Fonts**: Inter v4.1 (2024-11-16, https://github.com/rsms/inter) and Source Serif 4.005R (2023-01-20, https://github.com/adobe-fonts/source-serif, Reserved Font Name "Source") are both SIL OFL 1.1; licence files read directly. IBM Plex is also OFL 1.1.
- **Not verified**: m3.material.io pages (404 or empty to the fetcher), so the M3 easing values and bottom-sheet numbers below are from memory. Okabe-Ito hex values were not confirmed at https://jfly.uni-koeln.de/color/ (palette is an image there).
- All contrast ratios below were computed locally with the WCAG relative-luminance formula.

## 1. Information architecture
Five top-level destinations: **Esplora** (3D, home), **Cerca**, **Sfoglia** (segmented: Sistemi | Regioni | Movimenti), **Studio** (Preferiti, Quiz), **Altro** (Impostazioni, Crediti e licenze).
- **Structure detail** is a contextual panel over the 3D view, never a separate page, so the model stays visible.
- **Muscle card** order: Italian name + Latin (TA2) name, system chip, then Origine / Inserzione / Azione / Innervazione / Vascolarizzazione, then "Movimenti a cui partecipa" (deep links), then per-item source and licence.
- **Movimenti**: Articolazione -> Movimento -> three groups (Agonisti / Sinergisti / Antagonisti). Tapping a group colours the model by role; "Mostra nel 3D" isolates the set.
- **Crediti** lists every dataset with licence, author and link (required by CC-BY / CC-BY-SA attribution).

## 2. Adaptive layouts
**Compact (<600dp): bottom bar + three-detent standard (non-modal) sheet at 96dp / 45% / 92%.**
```
+--------------------------+
| [=]  Regione v     [?]   |
|                      [L] | L=layers
|       3D VIEWPORT    [R] | R=reset
|                      [U] | U=undo hide
|  (chip) Bicipite brachiale|
+--== sheet 96dp/45%/92% ==+
| Bicipite brachiale    *  |
| [Isola][Nascondi][Sfuma] |
+--------------------------+
|Esplora Cerca Sfoglia Studio Altro|
```
**Phone landscape (height <480dp)**: no bottom sheet; 56dp rail on the left and a 320dp side sheet on the right.

**Medium (600-839dp): 80dp rail + viewport + 360dp collapsible side panel.**
```
+--+----------------+---------+
|E |                | Scheda  |
|C |   3D VIEWPORT  | Origine |
|S |          [L]   | Inserz. |
|St|          [R]   | Azione  |
|A | [Isola][Nasc.] | Innerv. |
+--+----------------+---------+
```
**Expanded and up (>=840dp): three panes, 280 / flexible / 380dp; a fourth quiz or compare pane at >=1600dp.**
```
+--+---------+------------------+----------+
|  | Albero  | toolbar: Isola Nascondi Sfuma Strati Reset |
|R | Sistemi |                  | Scheda   |
|A | >Muscoli|   3D VIEWPORT    | muscolo  |
|I | >Ossa   |            [cube]| + Movim. |
|L | Regioni |  breadcrumb      |          |
+--+---------+------------------+----------+
```
- Targets: 48dp on touch, 32px with a pointer (above the 24px AA minimum), 8dp gaps.
- Viewport floating buttons sit on the right edge in the lower two-thirds, mirrorable via "Mano sinistra".

## 3. 3D interaction model
| Action | Touch | Mouse + keyboard |
|---|---|---|
| Orbit | 1-finger drag | Left drag |
| Pan | 2-finger drag | Right or middle drag, Shift+left drag |
| Zoom | Pinch | Wheel (towards cursor), +/- |
| Roll | none (kept upright) | none |
| Select | Tap | Click; Ctrl+click multi-select |
| Focus | Double-tap a structure | Double-click, F |
| Context menu | Long-press 500ms + haptic | Right-click |
| Deselect | Tap empty space | Esc |
| Isolate / Hide / Ghost | Sheet buttons | I / H / G |
| Show all | "Mostra tutto" | Shift+H |
| Peel layer | Strati stepper (-/+) | [ and ] |
| Undo / Reset | Buttons | Ctrl+Z / R or Home |
| Standard views | View-cube chips | 1 / 3 / 7 front / side / top |

- Every gesture has a visible button equivalent (WCAG 2.5.1 / 2.5.7).
- Turntable orbit, elevation clamped to +/-89 degrees, pivot on the selection centroid.
- Tap vs drag threshold: 8dp movement.
- Focus animation: 450ms, camera frames the bounding sphere at 60% of the free viewport, excluding the area covered by the sheet.
- Ghosted structures: 12% opacity, desaturated, not pickable (toggle "Seleziona attraverso").
- Peel order: cute -> fascia -> superficial muscles -> deep muscles -> vessels and nerves -> bones. Layers fade over 200ms, staggered.
- Reduced motion: camera cuts with a 120ms cross-fade.

## 4. Design tokens
**UI colours (ratios on bg0 / bg1 / bg2):**
| Token | Dark | Ratios | Light | Ratios |
|---|---|---|---|---|
| bg0 / bg1 / bg2 / bg3 | #0F1418 / #161D23 / #1F2830 / #2A3540 | n/a | #F6F4EF / #FFFFFF / #ECE9E2 / #DEDAD1 | n/a |
| text | #E8EDF1 | 15.7 / 14.4 / 12.7 | #1A2127 | 14.8 / 16.3 / 13.4 |
| text-2 | #A9B4BE | 8.8 / 8.1 / 7.1 | #4A5661 | 6.8 / 7.5 / 6.2 |
| text-3 | #7F8C98 | 5.4 / 5.0 / 4.35 (not on bg2) | #5F6B76 | 5.0 / 5.5 / 4.5 |
| accent | #5CC8D6 | 9.4 / 8.7 / 7.6 | #0B6E7C | 5.4 / 5.9 / 4.9 |
| on-accent | #06262B | 8.1 on accent | #FFFFFF | 5.9 on accent |
| selection | #FFB84D | 10.8 / 9.9 / 8.7 | #A85400 | 4.9 / 5.3 / 4.4 (large text only on bg2) |
| danger | #FF8A80 | 8.1 / 7.5 / 6.6 | #B3261E | 6.0 / 6.5 / 5.4 |
| success | #6FD39A | 10.1 / 9.3 / 8.2 | #1B7A47 | 4.9 / 5.4 / 4.4 |
| border | #6B7C8B | n/a / 3.96 / 3.48 | #7A858F | 3.4 / 3.8 / 3.1 |

**System tints** — the dark value is also the 3D material albedo; the light value is for chips and text on light surfaces. Ratios are on bg1.
| System | Dark | Ratio | Light | Ratio |
|---|---|---|---|---|
| Ossa | #E3D9C3 | 12.1 | #7A6A45 | 5.3 |
| Muscoli | #C96F5E | 4.8 | #A8442F | 5.9 |
| Nervi | #E6C445 | 10.0 | #7D6400 | 5.7 |
| Arterie | #EC6A62 | 5.5 | #B8261F | 6.3 |
| Vene | #5B8FD9 | 5.2 | #2B5FAE | 6.3 |
| Linfatico | #7CC08A | 7.9 | #2E7A45 | 5.3 |
| Organi | #B88BC9 | 6.1 | #7D4B94 | 6.4 |
| Legamenti | #9FB7C4 | 8.1 | #4B6B7C | 5.7 |
| Cute | #D9A98C | 8.1 | #9A5A38 | 5.4 |

- **Selection in the viewport cannot rely on hue.** Measured tint-on-tint contrast is far below 3:1: amber on bone 1.23, cyan on muscle 1.81, amber on muscle 2.06.
- Use a double outline instead: 2px white inner + 1.5px #06262B outer. One of the two always reaches >=3:1 (white on muscle 3.55, dark on bone 11.35, white on the dark background 13.5).
- Arteries vs veins and the kinesiology roles also carry icon and text: Agonista #EC6A62 filled, Sinergista #E6C445 hatched, Antagonista #5B8FD9 outline. Red/blue/yellow is the safest triad for colour-blind users.
- **Type scale** (sp, line height): 12/16, 14/20 (body), 16/24, 18/26, 22/28, 28/34. Weights 400 / 500 / 600; tabular numerals; UI must survive 200% text scale (sheets scroll, no truncation of anatomical terms, wrap allowed).
- **Spacing**: 4, 8, 12, 16, 24, 32, 48.
- **Radii**: 6 (chips), 10 (controls), 16 (cards), 24 (sheet top), full (pills).
- **Elevation**: dark theme uses surface steps bg1 -> bg2 -> bg3 plus a 1px border; light theme uses shadows 0 1 2 / 0 4 12 / 0 12 32 at 8-14% of #1A2127.
- **Motion**: 100ms (press), 200ms (fade, chip), 300ms (sheet, panel), 450ms (camera). Easing: standard cubic-bezier(0.2, 0, 0, 1), exit (0.4, 0, 1, 1), camera easeInOutCubic.

## 5. Fonts
- **Inter 4.1** (variable, OFL 1.1) for UI; covers Italian accents (à è é ì ò ù) and Latin.
- **Source Serif 4** (OFL 1.1) for Latin nomenclature in italic and card titles, giving the scientific-plate feel.
- Bundle both TTFs for identical rendering on all five OSes. Ship OFL.txt in Crediti, and do not rename modified builds with "Source".

## 6. Italian microcopy
- **Navigation**: Esplora · Cerca · Sfoglia · Sistemi · Regioni · Movimenti · Studio · Preferiti · Quiz · Impostazioni · Crediti e licenze.
- **3D actions**: Isola · Nascondi · Sfuma le altre · Mostra tutto · Strati · Togli uno strato · Rimetti uno strato · Ripristina vista · Annulla · Inquadra.
- **Muscle card**: Origine · Inserzione · Azione · Innervazione · Vascolarizzazione · Agonisti · Sinergisti · Antagonisti · Mostra nel 3D · Aggiungi ai preferiti.
- **Search**: placeholder "Cerca muscoli, ossa, movimenti…"; empty result "Nessun risultato per «{q}». Prova con il nome latino."
- **Empty states**: "Tocca una struttura per vedere la scheda." · "Non hai ancora preferiti."
- **Quiz**: "Quale muscolo è evidenziato?" · Verifica · Avanti · "Corretto" · "Non proprio: è il {nome}."
- **Settings**: Tema (Chiaro / Scuro / Sistema) · Dimensione testo · Riduci animazioni · Mano sinistra · Lingua dei nomi (Italiano / Latino).
- **Licences**: "Dati aperti: {fonte}, licenza {licenza}."

## 7. Rendering look
- **Shading**: stylised, non-photoreal. Use a matcap or a simple half-Lambert with a 3-light rig rather than full PBR + IBL — cheaper on mobile GPUs and reads as an illustration. Roughness about 0.7, no specular sparkle; a faint fibre-direction normal map on muscles is optional.
- **Lighting**: warm key from upper-left front (about 4500K, intensity 1.0), cool fill (0.35), a cool rim from behind for silhouette, hemispheric ambient, plus SSAO or baked vertex AO for depth.
- **Background**: radial gradient with a soft vignette, no grid. Dark #243039 centre -> #0F1418 edge. Light #CBD2D8 -> #AEB8C0, deliberately mid-tone because bone on a near-white background measures 1.1:1.
- **Outlines**: 1px screen-space depth/normal silhouette line on all structures (#06262B at 60%), which is what gives the plate look; double outline for selection; hover on desktop is a +8% brightness rim only.
- **Ghosting**: 12% alpha with a fresnel edge, depth pre-pass to avoid sorting artefacts.
- **Output**: mild filmic tonemap, sRGB, 4x MSAA or FXAA; no bloom or depth of field.

Scratch files (contrast calculator only): C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/uxspec/c.py. Nothing in D:/Apps/atlante was touched.