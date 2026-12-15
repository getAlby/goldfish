# Goldfish · Less to trust.

![Goldfish with its screen on and the orange case visible beside the words “Less to trust.”](out/Goldfish-Cover.jpg)

[Opening frame](out/Goldfish-Cover.jpg) · [English descriptions](descriptions/Goldfish.en.vtt)

The first frame pairs the lit signer with “Less to trust.” As Goldfish turns, the view moves past its new lens collar to the board, camera and case. A die rolls out of frame as the handwritten backup slides in. The rear camera lines up with a transaction QR, then the screen turns towards us for review and signing. Unplugging cuts the music. Four case colours return on the downbeat and the Goldfish mark assembles from 22 moving pieces.

## Watch and edit

The repository includes the Blender scene generators, simulator artwork, typography, sound effects, mix instructions and English video descriptions. The high-resolution frame sequences, private music inputs and editing packages stay outside Git. The table lists the files generated for production.

| File in `exports/` | Use |
| --- | --- |
| `Goldfish-4K.mp4` | 38-second master, 3840 × 2160 at 30 fps |
| `Goldfish-1080p.mp4` | Full film for sharing, 1920 × 1080 |
| `Goldfish-Portrait.mp4` | 26-second edit with its own camera framing, type and music, 1080 × 1920 |
| `Goldfish-On-Purpose.mp4` | 15-second feed spot with a different ElevenLabs take, 1080 × 1350 |
| `Goldfish-Orbit.mp4` | Eight-second silent loop, 1440 × 1440 |
| `Goldfish-Orbit-Alpha.mov` | Transparent ProRes 4444 loop for editing |
| `Goldfish-Orbit-Alpha.webm` | Transparent VP9 loop for compatible web players |
| `Goldfish-Cover.jpg`, `Goldfish-Portrait-Cover.jpg`, `Goldfish-On-Purpose-Cover.jpg` | Covers for the three edits |
| `Goldfish-Device-Clean.jpg`, `Goldfish-Parts-Clean.jpg`, `Goldfish-Cases-Clean.jpg` | 4K stills without titles |
| `Goldfish-Edit.zip` | Private Blender timelines, 57 editable titles and separate music and effects for all three cuts |
| `Goldfish-Clean-4K.mov` | ProRes 422 HQ for recutting, with brand marks and effects only |
| `Goldfish-Studio.blend` | Five editable 3D scenes with packed images, cameras and markers |
| `Goldfish-Audio.zip` | Private 24-bit full mixes plus separate, synchronized music and effects for all three edits |
| `Goldfish-Source.zip` | Private production files with Blender project, code and inputs |

Use the 1080p film for a [regular X upload](https://help.x.com/en/using-x/x-videos). The HD encode limits video bursts and the verification step measures the busiest second with audio against 25 Mbps. Frame zero shows the lit device, logo and headline. The logo and both lines stay still for 2.4 seconds as the device moves, then fade out before the lens close-up. The platform may select another frame. Where a cover upload is available, choose the matching JPEG.

The three edits use stereo AAC at 48 kHz. The titles carry the story when muted. The English WebVTT descriptions in `descriptions/` include the essential actions and sound cues. Use `Goldfish.en.vtt` with either widescreen size.

The source ZIP contains the Blender project and the inputs for rebuilding the films. The final videos and the intermediate frame sequences are separate.

### Change a headline or recut the film

Extract `Goldfish-Edit.zip` and open `Goldfish Edit.blend` in Blender 5.1.1. Choose a scene in the top bar. The three timelines use finished picture tracks, so changing a line or remixing the audio takes no 3D rendering. Each timeline starts at frame 1. Select the text strip above Picture, open the Strip tab and edit the Text field. Press N over the timeline if the sidebar is hidden. Render Animation outputs an MP4 under `Renders/`.

The project keeps media paths relative. Keep `Media/` beside the Blender file when moving it. Each picture track includes the screens, brand marks and particle effects. The native titles closely match the master, with slight differences in letter spacing. Use the script-based finish below for exact tracking or the full 4K master.

For other editors, the clean 4K movie has a synchronized 24-bit effects track. Add Music from the widescreen audio folder at the start of the clip to restore the score. Mute the movie audio if you use Full mix instead.

### Change the 3D animation

Open `exports/Goldfish-Studio.blend` in Blender 5.1.1. Switch scenes in the top bar and use the timeline markers to select a shot. The studio opens on the assembled device in camera view. One Blender unit equals 10 mm. The screen uses a padded atlas of simulator captures. The LCD shader adds a subtle 240 × 320 pixel grid in the close-up of the slider. All animation is keyed and runs without scripts.

| Scene | Inclusive frames | Role |
| --- | --- | --- |
| 01 Widescreen | 0–1034 | Product and props |
| 02 Widescreen logo | 1020–1068 | Overlapping 3D logo pass |
| 03 Portrait | 0–674 | Reframed product shots |
| 04 Portrait logo | 1035–1068 | Subtract 360 to place these in the portrait cut |
| 05 Continuous orbit | 0–239 | Repeat at frame 0, with no duplicate frame |

The studio renders transparent PNGs. The Python finish adds the studio backgrounds, shadows, lettering, particles, logo transition and score. For new shots, change `stage.py` and `shoot.py` or render your edited scene into a fresh frame folder. `build_studio.py` rebuilds the entire Blender file, so save manual edits under a different name.

## Rebuild locally

From the checkout or extracted archive, work in `marketing/film`. The tested environment used Python 3.13, the Blender Python module, FFmpeg and ffprobe 8.0, and rsvg-convert from librsvg 2.61.3. FFmpeg needs the libx264 and libvpx encoders.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python prepare.py
python foley.py
```

This is enough to render the full 3D scenes, stills, orbit and any individual frame with titles. A code-only checkout also produces the synced hardware and interface sounds. To review a complete widescreen edit without the private music, add `--audio work/foley.wav` to the `finish.py` command and use a different output filename. The portrait equivalent is `--audio work/foley-portrait.wav`.

The private source ZIP includes both ElevenLabs instrumentals in `marketing/film/work/music/`. To rebuild the released mixes, use these files or specify their locations with `--take /path/to/Break.mp3` on the first command and `--take /path/to/Click.mp3` on the second.

```sh
python score.py
python spot.py --mix
python deliver.py audio
```

The edits are specific to these performances. The scripts work offline and make no paid requests. The music edits and separate effects tracks appear in `work/` as 32-bit float WAVs. The finished mixes are `score.wav`, `score-portrait.wav` and `score-spot.wav` at 24-bit PCM. The video encoders also accept the corresponding `Full mix.wav` from the audio ZIP via `--audio`.

For a quick widescreen review, render a few shots first.

```sh
python shoot.py --folder check --width 960 --samples 8 --frames 0,115,191,410,483,544,803,865,993
python finish.py --folder check --width 960 --frames 0,115,191,410,483,544,803,865,993
```

Review `work/check-titles/`. For a full rebuild with music, render one sequence at a time. Cycles uses a supported GPU when available. Add `--cpu` to the 3D commands to use CPU rendering. The renderers skip completed frames. Choose a fresh folder after editing the scene, or use `--force` to replace the frames you selected. Use the same folder and width for a product pass and its logo.

```sh
python shoot.py --folder uhd --width 3840 --samples 24
python mark.py --folder uhd --width 3840 --samples 24
python finish.py --folder uhd --width 3840 --crf 15 --preset medium --output exports/Goldfish-4K.mp4
python deliver.py hd posters cover

python shoot.py --portrait --folder mobile --width 1080 --samples 24
python mark.py --portrait --folder mobile --width 1080 --samples 24
python portrait.py --folder mobile --width 1080 --output exports/Goldfish-Portrait.mp4
python deliver.py vertical descriptions

python orbit.py --width 1440 --samples 24
python orbit_finish.py

python spot.py
python deliver.py social

python build_studio.py
python deliver.py source

# Optional editorial files, using the rendered sequences and audio stems above
python edit_media.py create
python edit_media.py clean
```

The `create` command makes the three clean HD plates, records the timing of each title and builds editable Blender strips with the fonts packed. To adjust the timeline construction without regenerating the picture tracks, edit `build_edit.py` and run `python edit_media.py assemble`. The `clean` command makes the 4K ProRes movie. Use `python edit_media.py clean --test` for a ten-frame codec check in `work/`.

For title or score changes, rerun the matching finish and delivery steps with the existing plates. The scripts use zero-based frame numbers. `timeline.py` maps both edits, `finish.py` and `portrait.py` set type, and `score.py` conforms the beat and automates the drop at 28.64 s or 19.64 s.

The shorter spot, **On purpose**, uses the assembly take from the orbit followed by the review, signature, cable and logo from the tall camera. Run `spot.py` after rendering these two sets of shots. It uses its own title timing and music edit, with power dropping at 10.14 s.

### Verify the exports

```sh
python qc.py exports/Goldfish-4K.mp4 exports/Goldfish-1080p.mp4 exports/Goldfish-Portrait.mp4
python qc.py exports/Goldfish-On-Purpose.mp4
python qc.py exports/Goldfish-Orbit.mp4 exports/Goldfish-Orbit-Alpha.mov exports/Goldfish-Orbit-Alpha.webm
```

The check decodes the edits, checks all 72 opening frames for title movement or flicker in the widescreen and portrait cuts, measures loudness and peaks, tests the unplug pause, looks for blank or stuck frames, and compares decoded QR bytes to the simulator input and eight primary output fragments. The 15-second spot joins at review, so it only tests the output fragments. It also checks the orbit join against neighbouring motion and decodes each transparent format’s alpha channel.

## Production notes

- The original reference was the 25-second Goldfish launch edit. The copy and sequence were checked against [Goldfish](https://goldfish.getalby.com/) and [the parts guide](https://goldfish.getalby.com/parts/). The price applies to the board bundled with its camera. Cable, case and shipping are separate.
- The exterior follows the [current case with the 5 mm camera opening and collar](https://github.com/getAlby/goldfish/blob/f4dc4d4b72fcf05bc0ec9a5ebd2eb3093fc14372/case/exports/case.stl). The case with cover glass is 58.7 × 37.1 × 18 mm. Internals and assembly motion are visual approximations, including the ribbon and contact geometry. The case colours illustrate filament choices.
- The LCD uses Goldfish v0.5.2 simulator images and captures, including the swipe and animated signature. Events are compressed for the edit. The word card and example transaction come from the public simulator. The coin is fictitious. Never use these public words for funds.
- The power claim describes normal signing. USB data is used for firmware installation. The filmed transaction is a single-sig example.
- Both instrumentals were made with ElevenLabs Music v2.5 through BlockRun, then recut to picture. The cable, housing, paper, die and interface accents are synthesized separately. The SHA-256 hashes are `00787251eaa18de02080e53d3d37890092df7ee6ab22c6398c00a8f161437ee2` for Break and `7c965913302ea89d2639362927ff5111a1596978ce562368757b9686a45cf063` for Click.
- The production ZIP is for internal editing. Its music inputs are outside the project code license. The provider response identified the model without specifying the underlying plan. See the [ElevenLabs music terms](https://elevenlabs.io/music-terms) and [BlockRun terms](https://blockrun.ai/terms) for usage. The project license and font notices are in the archive.
