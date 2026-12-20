# Spec: interactive 3D part viewer (from the reel Seif sent, 16 Dec 2026)

Source: instagram.com/reel/Dg7wFn-tIfX (35 s, watched frame by frame). Seif: "top priority
addition, especially the animations". Build GEARHEAD's own version; do not copy assets.

## What the reel shows

**Step 1, 0 to 24 s: diagnosis from a recording.**
- Chat window titled "Diagnose car from recording".
- The user's message: "What's wrong with this car? Use only what you hear." The audio is attached as a
  card: orange play button, `car_5.mp3 · 0:11`, white waveform bars with an orange playhead moving across.
- The model row shows animated orange dots and "Listening…" while the clip plays.
- The answer: "Best guess" (bold), **"Worn outer CV joint"** (large, orange), "Confidence: 80%, based
  solely on the recording", and a blue link "Open the interactive 3D model".

**Step 2, 25 to 35 s: "Then it built this." (the animations Seif wants)**
- Big serif heading "Then it built this.", small gold caps label "STEP 2 · IT BUILT THE PART".
- A white canvas card with a 3D model of the wheel end: brake disc, hub and knuckle (blue/grey), the
  outer CV joint (bright orange), the driveshaft with dark ribbed rubber boots, and the inner joint.
- View tabs, top left: **Auto · Separated · Assembled · Joint only**.
- Buttons, top right: **Show boot**, **Reset view**. Steering readout with a small arc icon: "Steering 27°".
- A red pill label **"replace this"** with a leader line to a small ring pinned on the faulty part.
- Animations seen:
  1. Exploded view: the hub, joint and shaft slide apart along the axle and back together.
  2. The model rotates (orbit). The wheel end steers to 27° while the shaft keeps spinning.
  3. The camera zooms into the joint ("Joint only"): a cutaway shows the ball bearings, cage and inner
     race, with an orange glow ring pulsing around it.
  4. An orange pulse on the joint each time a click is detected in the audio.
- Under the model: a ↺ button, a **Play** button, a **Sound off** toggle, and the clip's waveform as a
  timeline (blue bars) with a red playhead. Orange tick marks under the waveform = detected clicks. The
  time readout shows something like "2.900 / 10.720 s · Clicks 23".
- Hint text: "Drag or use arrow keys to rotate. Use + and − to zoom." Zoom buttons − and +.
- Caption lines that change with the view: "The hub steers while the shaft keeps turning. The flexible
  boot covers the joint at the wheel end." / "Each orange pulse marks a detected click."
- Under the card: "…own interactive 3D model, synced to the clicks it heard".

## For GEARHEAD

- Phase A (build first): the 3D part viewer with all four views, the "replace this" callout, the
  exploded/steer/spin/zoom animations, the click-pulse sync, and a waveform timeline. Open it from a
  diagnosis result ("Open the interactive 3D model"). Start with the outer CV joint on the Patrol; make
  parts data-driven so more parts can follow.
- Phase B: diagnosis from a recording (upload or record audio, show the waveform, find click events).
  The local model cannot hear, so click detection must be signal processing (onset/transient detection),
  and any verdict must say it is a guess from sound only and stay grounded in the manual.
- Respect prefers-reduced-motion. Works offline (vendor Three.js locally, no CDN at runtime).
