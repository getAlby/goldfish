# Goldfish · Less to trust.

[![Goldfish with its screen on and the orange case visible beside the words “Less to trust.”](out/Goldfish-Cover.jpg)](out/Goldfish-1080p.mp4?raw=true)

**[Watch the 38-second launch film with music](out/Goldfish-1080p.mp4?raw=true)** · [Blender project](out/Goldfish-HD.blend?raw=true) · [Opening frame](out/Goldfish-Cover.jpg) · [English descriptions](descriptions/Goldfish.en.vtt)

The lit signer turns from its screen to its camera. The shot moves into the lens, cuts to the board and pulls back as the parts click together. A die rolls away as a handwritten backup slides in. Goldfish scans a transaction, displays the details for review and signs. Unplugging cuts the music. Four case colours return on the downbeat as the Goldfish mark assembles from 22 moving pieces.

## Share the film

The finished [1080p MP4](out/Goldfish-1080p.mp4) is 1920 × 1080 at 30 fps, with stereo AAC at 48 kHz. The titles carry the story when muted. The [English WebVTT](descriptions/Goldfish.en.vtt) describes the action and key sounds.

Frame zero shows the lit device, logo and headline. The logo and both lines stay fixed for 2.4 seconds as the device moves, then fade out before the lens close-up. The [regular X uploader](https://help.x.com/en/using-x/x-videos) may select another frame. Where a cover upload is available, choose the [matching JPEG](out/Goldfish-Cover.jpg).

## Rebuild locally

From the checkout or extracted archive, work in `marketing/film`. The tested environment used Python 3.13, the Blender 5.1.1 Python module, FFmpeg and ffprobe 8.0, and rsvg-convert from librsvg 2.61.3. FFmpeg needs the libx264 encoder.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python prepare.py
python qc.py out/Goldfish-1080p.mp4
```

The check decodes the film and tests the logo, headline and subtitle for movement and flicker in all 72 opening frames. It measures the busiest second with audio against the 25 Mbps limit, tests the unplug pause, looks for blank or stuck frames, and compares the QR data with the simulator transaction and all eight primary signed fragments.

### Render the picture

For a quick check, render individual frames and inspect `work/check-titles/`.

```sh
python shoot.py --folder check --width 960 --samples 8 --frames 0,115,191,410,483,544,803,865,993
python finish.py --folder check --width 960 --frames 0,115,191,410,483,544,803,865,993
```

To rebuild the 38-second film, render the product pass and logo into the same folder. Cycles uses a supported GPU when available. Add `--cpu` to the 3D commands for CPU rendering. The renderers skip completed frames. After changing a scene, choose a fresh folder or add `--force` for the frames to replace.

```sh
python shoot.py --folder wide-hd --width 1920 --samples 18
python mark.py --folder wide-hd --width 1920 --samples 18
python finish.py --folder wide-hd --width 1920 --crf 17 --preset slow --audio out/Goldfish-1080p.mp4 --output exports/Goldfish-1080p.mp4
python qc.py exports/Goldfish-1080p.mp4
```

The finish step takes picture from the newly rendered frames and copies the original AAC stream from the release. Keep the 38-second timing to preserve sync. The scripts run offline and require no paid calls. For a review with only the hardware and interface sounds, run `python foley.py` and substitute `--audio work/foley.wav`. Run `python deliver.py cover` to refresh the repository JPEG if the opening changes.

### Edit the headlines in Blender

Once the HD frames and logo exist, build an editable 1080p timeline.

```sh
python edit_media.py create --hd
```

Extract `exports/Goldfish-Edit.zip` and open `Goldfish Edit.blend` in Blender 5.1.1. Keep the Media folder beside the project. Press Home over the timeline to see the full cut, then use the markers to jump to a shot. The fonts are packed.

The picture track includes the screens, brand marks and particles. All 28 text strips can be edited without rendering the 3D animation again. Select a strip above Picture, open the Strip tab and edit the Text field. Press N over the timeline if the sidebar is hidden. Render Animation outputs an MP4 under `Renders/`. Native letter spacing can differ slightly from the master. For exact tracking, edit `finish.py` and run the finish step again.

The repository build uses the finished stereo mix. If the private `exports/Goldfish-Audio.zip` is present, the timeline uses separate 24-bit Music and Effects tracks. Both start at frame 1. Play them together at unity gain for the original mix.

### Edit the 3D scenes

Open [Goldfish-HD.blend](out/Goldfish-HD.blend?raw=true) in Blender 5.1.1. The two HD scenes include the device, materials, moving camera, lighting, simulator screens and animated logo. The textures are packed. Choose a scene in the top bar and use the timeline markers to select a shot. The soundtrack and final titles are in the finished MP4.

To regenerate the two scenes from code, run `python build_studio.py --hd` after the setup steps. The new file goes in `exports/`.

One Blender unit equals 10 mm. The LCD uses an atlas of simulator captures and a 240 × 320 pixel grid in the close-up of the slider. The animated scenes are keyed and run without Python drivers. They render transparent PNGs. The Python finish adds the studio backgrounds, shadows, lettering, particles, logo transition and score.

| Scene | Inclusive frames | Role |
| --- | --- | --- |
| 01 Widescreen | 0–1034 | Product and props, 1920 × 1080 |
| 02 Widescreen logo | 1020–1068 | Overlapping 3D logo pass, 1920 × 1080 |

The two HD scenes write PNG sequences to `renders/01/` and `renders/02/` beside the Blender file. To use them with the finish command, put the device frames in `work/wide-hd/` and the logo frames in `work/wide-hd-logo/`. The scripts use zero-based frame numbers. The editable video timeline starts at frame 1. The source of the camera motion is `shoot.py`, the geometry and lighting live in `stage.py` and `hardware.py`, and `timeline.py` sets the cut points.

<details>
<summary>Optional production formats and private audio workflow</summary>

The release in this folder is the 1080p widescreen film. The following commands are for producing other formats or rebuilding the original audio stems. The music inputs and intermediate frames stay outside Git.

Run `python build_studio.py` without the HD flag to generate the extended studio. It adds these scenes to the two listed above.

| Scene | Inclusive frames | Role |
| --- | --- | --- |
| 03 Portrait | 0–674 | Optional tall camera |
| 04 Portrait logo | 1035–1068 | Subtract 360 to place these in the tall edit |
| 05 Continuous orbit | 0–239 | Repeat at frame 0, with no duplicate frame |

The private source ZIP includes both ElevenLabs instrumentals in `marketing/film/work/music/`. To rebuild the mixes, use these files or specify their locations with `--take /path/to/Break.mp3` on the first command and `--take /path/to/Click.mp3` on the second.

```sh
python foley.py
python score.py
python spot.py --mix
python deliver.py audio
```

The edits are specific to these performances. The scripts work offline and make no paid requests. The music edits and separate effects tracks appear in `work/` as 32-bit float WAVs. The finished mixes are `score.wav`, `score-portrait.wav` and `score-spot.wav` at 24-bit PCM. The video encoders also accept the corresponding `Full mix.wav` from the audio ZIP via `--audio`.

Run one sequence at a time. The transparent WebM loop requires libvpx.

```sh
python shoot.py --folder uhd --width 3840 --samples 24
python mark.py --folder uhd --width 3840 --samples 24
python finish.py --folder uhd --width 3840 --crf 15 --preset medium --output exports/Goldfish-4K.mp4
python deliver.py posters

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

</details>

## Production notes

- The original reference was the 25-second Goldfish launch edit. The copy and sequence were checked against [Goldfish](https://goldfish.getalby.com/) and [the parts guide](https://goldfish.getalby.com/parts/). The price applies to the board bundled with its camera. Cable, case and shipping are separate.
- The exterior follows the [current case with the 5 mm camera opening and collar](https://github.com/getAlby/goldfish/blob/f4dc4d4b72fcf05bc0ec9a5ebd2eb3093fc14372/case/exports/case.stl). The case with cover glass is 58.7 × 37.1 × 18 mm. Internals and assembly motion are visual approximations, including the ribbon and contact geometry. The case colours illustrate filament choices.
- The LCD uses Goldfish v0.5.2 simulator images and captures, including the swipe and animated signature. Events are compressed for the edit. The word card and example transaction come from the public simulator. The coin is fictitious. Never use these public words for funds.
- The power claim describes normal signing. USB data is used for firmware installation. The filmed transaction is a single-sig example.
- The soundtrack in the distributed MP4 is a final mix. The repository’s MIT software license does not grant separate rights to its music. Both instrumentals were made with ElevenLabs Music v2.5 through BlockRun, then recut to picture. The cable, housing, paper, die and interface accents are synthesized separately. The SHA-256 hashes are `00787251eaa18de02080e53d3d37890092df7ee6ab22c6398c00a8f161437ee2` for Break and `7c965913302ea89d2639362927ff5111a1596978ce562368757b9686a45cf063` for Click.
- The production ZIP is for internal editing. Its music inputs are outside the project code license. The provider response identified the model without specifying the underlying plan. See the [ElevenLabs music terms](https://elevenlabs.io/music-terms) and [BlockRun terms](https://blockrun.ai/terms) for usage. The project license and font notices are in the archive.
