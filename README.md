# TIH story pipeline

Turns a series brief into finished vertical drama episodes (1080×1920, H.264,
60–100 s), with the same faces and voices in every shot and every API call
logged. Video is made with Seedance 2.0 on Higgsfield, from words plus locked
face and place pictures. An episode is a script, a shot plan and one command.

## Setup

```bash
poetry install
```

Put the keys in `.env` (never committed):

```
CLAUDE_API_KEY=...       # writer, director, historian, showrunner
Higgsfield_API_KEY=...   # Seedance 2.0 video
ELEVENLABS_API_KEY=...   # narration, voices, sound effects, music
FAL_KEY=...              # speech-to-text check and image models
```

The ledger redacts `FAL_KEY` and `CLAUDE_API_KEY`. Needs `ffmpeg` and `ffprobe`
on the path.

## What a series is made of

| File | What it holds |
|---|---|
| `series/<s>/series.yaml` | title, episode count, budget (warn / stop), paywalls, held-back beats, knowledge rules, tone, ending convention, story notes and the per-episode `script_notes` the writer follows |
| `series/<s>/source/brief.txt` | the source facts and season outline (parsed by `record`) |
| `series/<s>/bible.yaml` | every character's look and voice, places (with optional `reference_image`), style, banned words, overlay style |
| `series/<s>/faces.yaml` | each character's locked face frame (a frame cut from a clip), with a hash guard |
| `series/<s>/locks.yaml` | the chosen voice id per character and the narrator |
| `series/<s>/assets/references/` | the locked face pictures (`faces/`) and place pictures (`places/`) |
| `series/<s>/pipeline.yaml` | which model does each step, its arguments and cost estimate |
| `series/<s>/models.yaml` | prices used to log the cost of every call |
| `runs/<s>/epNN/` | everything an episode makes (script, shot plan, clips, narration, cut); not committed |

`series.yaml` is read by the pipeline but never written by it. Edit it by hand,
and keep edits as targeted text changes, so a notes change shows up as a notes-only diff.

## The stages

| # | Stage | What it does | Cost |
|---|---|---|---|
| 1 | `writers_room` | writes the script from the season plan, `script_notes` and the source facts | text model |
| 2 | `historians_desk` | checks the script against the sources (at most three flags) | text model |
| gate | **script** | you approve the script | – |
| 3 | `director` | turns the script into shots | text model |
| 4 | `shotplan` | checks timings, faces, places, beds; groups shots into clips of up to 15 s | free |
| gate | **look** | you approve faces, place pictures and prompts | – |
| 5 | `narration` | records the narrator, checks each line word for word | cents |
| 6 | `scenes_seedance` | makes each clip on Higgsfield (two tries per take, speech checked) | about $0.17 per second at 720p |
| 7 | `sound` | ambience beds and effects | cents |
| 8 | `cut_seedance` | assembles the film, moves the narrator into gaps in dialogue, runs the master check | free |

Once per season: `tih run season --stage story_room`, then `tih approve season story`.

## Make an episode

```bash
S="--series lincoln"
tih run 1 --stage writers_room $S      # the episode script (after the season story is approved)
tih approve 1 script $S                # Script Lock
tih run 1 --stage director $S          # the shot plan, written from the locked script and checked
tih run 1 --stage shotplan $S          # resolve the plan against script and bible (free)
tih approve 1 look $S                  # Look Lock: bible, locks, faces and the shot plan
tih episode 1 $S --flow seedance       # narration, scenes_seedance, sound, cut_seedance
```

The finished file is `runs/<s>/ep01/cut_seedance/final.mp4`. The cut fails unless
`validate_master` passes (codec, size, frame rate, runtime, audio).

### First appearances

A character with no locked face gets one from their own first clip, so that
clip is made first and never paid for twice:

```bash
tih episode 4 $S --flow seedance --introduce   # makes only the first-appearance clips and stops
tih lock face-reference atzerodt --from-clip <clip.mp4> --at 5.2 --crop 720:900:0:60 $S
tih episode 4 $S --flow seedance               # the full run reuses that clip and face
```

Pick a frame that is not a close-up. Locking, or changing, a face asks for the Look Lock again.

### Series setup (once)

```bash
tih lock voice narrator --voice-id <id> $S     # voices are chosen from ElevenLabs stock voices
tih lock voice booth --voice-id <id> $S
```

A place picture for Seedance is a file under `series/<s>/assets/references/places/` named in the place's
`reference_image` in `bible.yaml`. It is passed into every clip set there. Changing it asks for the Look Lock again.

## Rehearse first ($0)

```bash
tih rehearse 1 $S --flow seedance
```

Needs the Writer and Director to have run for the episode. Copies the locked
script and the shot plan into `runs-dry/`, then runs every video stage with
placeholder media (flat frames, tones).
You get a real-length cut with the real captions, cards and timing, and the
estimated cost of the real run from `models.yaml`.

## Re-run one episode from its script

```bash
tih episode 1 $S --flow seedance --from director --force
```

A finished stage is skipped on a plain rerun, so use `--force` after an
upstream change. Every stage runs again, but each generation call is matched to
the earlier one by its fingerprint (endpoint, settings, prompt, input hashes)
and reused, so nothing is paid twice. Only shots whose prompt or inputs
changed cost money.

To swap one take: `tih pick 1 scenes_seedance 2.1 1`, then
`tih episode 1 $S --flow seedance --from scenes_seedance --force`.

## Safety rails

- Editing the script, shot plan, bible, faces or locks after approval stops every
  paid stage until it is approved again.
- Shot lines must be exact pieces of the script; overlay text must come from
  the script; banned words (`forbidden` in the bible) stop the plan.
- The season plan is checked against `held_back` and `knowledge_rules` in `series.yaml`.
- Each spoken take is transcribed and must match the script word for word.
- Budget: warn and hard stop come from `series.yaml`; every call reserves its
  estimate first.
- A Higgsfield account with no credit fails with "credit balance is too low";
  failed tries are not charged.

## The log

```bash
tih log $S --out generation_log.csv
```

One row per API call with the brief's fields (time, episode, clip, shot, step,
model, settings, prompt, inputs, output file, cost, time taken, kept, reason).

## Flows

`--flow seedance` is the only flow built. The earlier keyframe, motion and
lip-sync stages remain in the code but are not used by `tih episode`;
`--flow veo` is not built.

## Tests

```bash
poetry run pytest            # fast suite
poetry run pytest -m slow    # full Ep 1 rehearsal (about a minute)
```
