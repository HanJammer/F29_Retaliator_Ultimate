# F-29 Retaliator Ultimate – sampled Sound Blaster effects for F29 Retaliator on DOS, plus a resource editor

**F-29 Retaliator Ultimate** is a fan patch for the DOS version of *F29 Retaliator* (Ocean / Digital
Image Design, 1991). On the PC the game plays its effects on the PC speaker (and, in the later
release, on the AdLib chip). The patch plays them as **digitised samples through a Sound Blaster**:

* the samples come from the **FM Towns version** of the game (Imagineer, 1993), which uses the same
  effect numbers as the PC version, so every effect gets its own sound: gun, missiles, chaff, flares,
  explosions, the engine and the cockpit sounds;
* the engine pitch follows the throttle, up to four effects play at once (mixed at 10 kHz);
* the music is not touched: AdLib / OPL2 and Roland MT-32 play as before;
* without a Sound Blaster everything sounds as before (PC speaker);
* it is a patch of the original real-mode game, not a port: it is made to run on vintage hardware
  (a 286 is enough) as well as in DOSBox.

The repository also contains **F-29 Editor**, a tool for viewing and replacing the game's graphics,
palettes, 3D models, object placement and texts.

[![F-29 Retaliator Ultimate on video: the patch in DOSBox and on a real 286](https://img.youtube.com/vi/YVxfUhsFzw0/hqdefault.jpg)](https://youtu.be/YVxfUhsFzw0)

**[Watch the video on YouTube](https://youtu.be/YVxfUhsFzw0)** – the patch in DOSBox and on a real 286.

**No game data is included.** The patch reads your own copy of the PC game and your own image of the
FM Towns CD, and builds a patched copy of the game on your computer. Your original files are never
changed.

## What you need

1. **The PC (DOS) version of F29 Retaliator.** The patch knows both PC builds of `X.EXE` and stops with
   a message for anything else:
   * **v1**, `X.EXE` of 19.03.1991: the original 2 × 360K floppy release and the digital re-releases
     (e.g. the one sold [on Steam](https://store.steampowered.com/app/1302270/F29_Retaliator/));
   * **v2**, `X.EXE` of 05.04.1991: the 720K floppy release and the Ocean CD-ROM (1994/95).

   The copy protection of each release stays as it is. The original floppy releases want their key
   disk in drive A: and ask for a map square from the manual; the CD asks for the map square too.
   Disk images can't hold the key disk's protection, so in DOSBox the floppy releases stop at the
   start (with or without the patch): play the digital re-release or the CD there.
2. **The FM Towns CD of F29 Retaliator** (Imagineer, 1993) as a disc image: `.cue` / `.ccd` with their
   `.img` / `.bin`, or an `.iso`. The build checks the sample files on it against a checksum. Instead of
   the image you can use `RT.EXP` and `RT00.DAT` copied from the CD.
3. **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/). Building the patch
   needs no extra packages; the editor installs its own (see below).
4. A real DOS machine or **[DOSBox Staging](https://www.dosbox-staging.org/)** to play.

## Quick start (Windows)

1. Install **Python** (tick *Add python.exe to PATH*) and **DOSBox Staging**.
2. Download this repository (the green **Code** button, then **Download ZIP**, or `git clone`) and
   unzip it anywhere.
3. Copy the PC game files into `game\` (the contents of the game's `RETAL` folder, or of `OCEAN\F29`
   on the CD: `X.EXE`, `RETAL.00`, `RETAL.01` ...; a folder with them inside `game\` is fine too) and
   the FM Towns CD image into `fmtowns\` as it is (`.cue`/`.ccd` with `.img`/`.bin`, or `.iso`) - no need
   to unpack it, the patch reads the two files it needs straight from the image.
4. Double-click **`F29U.bat`**. It builds the patched copy in `work\RETAL` (a few seconds; it tells
   which release it found) and asks whether to start it in DOSBox Staging with a Sound Blaster 2.0
   and an AdLib.

`F29U.bat` asks before it starts the existing copy, `F29U.bat run` starts it at once, `F29U.bat build`
builds it again, `F29U.bat speaker` runs the same
copy without a Sound Blaster: the patched game then plays the PC speaker exactly like the original,
for comparison.

If DOSBox Staging is installed somewhere other than the default place, set the `DOSBOX` environment
variable to the path of `dosbox.exe`. The CPU speed is `F29_CYCLES` (10000 cycles by default). The
configs (`work\f29u_dosbox.conf`) set the Sound Blaster to port 220h, IRQ 7, DMA 1 and turn the
MPU-401 off, so the music plays on the AdLib: with an MPU-401 present the game picks the Roland
MT-32, which needs MT-32 ROMs set up in DOSBox.

Pilots and progress are saved in `RETAL.LOG` in the copy (`work\RETAL`). `F29U.bat build` makes the
copy again from `game\`, so copy `RETAL.LOG` back to `game\` first if you want to keep it.

## Running on real hardware

* **CPU:** a 286 or better, as the original game.
* **Memory:** about **496 KB of free conventional memory** (the original needs about 409 KB; the
  driver and the samples take about 87 KB more). Free memory above that is the game's resource cache,
  as before.
* **Sound:** a Sound Blaster or compatible at **port 220h, DMA 1** (fixed, the `BLASTER` variable is
  not read). The IRQ is detected at start: 3, 5, 7, 9 (2) or 10. DSP 1.x and 2.0 cards are enough
  (8-bit single-cycle transfers). If no card answers, the game uses the PC speaker exactly as before.

To install it:

1. Build the copy on a modern PC as described above (`F29U.bat build`), or only the changed files:
   `python patch/build.py GAME_FOLDER FMTOWNS_IMAGE OUT_FOLDER` writes the patched `X.EXE` and
   `RETAL.00` and the new `F29U.SND` into `OUT_FOLDER`.
2. The game always loads `\RETAL\RETAL.00`, so it must stay in `\RETAL` on its drive. Copy the folder
   `work\RETAL` there, or replace the two files of your installed game, keep the originals and add `F29U.SND`:

   ```
   ren C:\RETAL\X.EXE X.OLD
   ren C:\RETAL\RETAL.00 RETAL.OLD
   copy OUT_FOLDER\*.* C:\RETAL
   ```

   To go back, delete the three new files and rename `X.OLD` and `RETAL.OLD` back.
3. Start the game as before (`X` in `C:\RETAL`).

Tested in DOSBox Staging with Sound Blaster 1.x and 2.0 at IRQ 5, 7 and 10, with every PC release
listed above (v1 floppy, v1 Steam, v2 floppy, v2 CD). It also runs on a real 286 ([video](https://youtu.be/YVxfUhsFzw0));
reports from other machines are very welcome.

## What the patch changes

* The game's sound overlay (the last resource of `RETAL.00`) gets a Sound Blaster driver and the
  samples appended. `X.EXE` only learns the new size of `RETAL.00` and of the overlay's memory block:
  five bytes, the same in every release.
* The `Q` key works as before (engine and effects / effects only / sound off).
* Effects 28–30 (the end of a mission: the crash, the pilot shot after ejecting) use long samples
  that do not fit in the overlay's 64 KB. They are in `F29U.SND` next to `X.EXE`, which the driver
  loads at start into the overlay's (bigger) memory block. On the FM Towns CD two of them are
  encoded wrongly and play full of clicks there; the patch repairs them, filters them and keeps them
  at half the rate (5.4 kHz). Without `F29U.SND` these effects play the PC speaker tune through the
  card.
* v2 can play the effects on the AdLib chip: with the patch and a Sound Blaster they play as samples
  instead, and the AdLib keeps the music.

## Linux, macOS and running by hand

* **Linux and macOS:** `./F29U.sh` and `./F29Edit.sh` with the same options as the `.bat` files.
  DOSBox Staging is looked up as `dosbox-staging` or `dosbox` in `PATH` and, on macOS, as
  `DOSBox Staging.app` in `/Applications`; otherwise set `DOSBOX`.
* By hand, on any system:

  ```sh
  python patch/build.py --copy game fmtowns work     # game/ + fmtowns/ -> work/RETAL + DOSBox configs
  python patch/build.py GAME_FOLDER FMTOWNS_IMAGE OUT_FOLDER   # only the patched X.EXE and RETAL.00
  ```

  Then start DOSBox Staging in `work/` with the generated config: `dosbox -conf f29u_dosbox.conf`.

## F-29 Editor

```sh
F29Edit.bat                    # Windows: app window (pywebview, WebView2)
./F29Edit.sh                   # Linux / macOS
python -m f29edit              # from source; --browser opens it in the web browser instead
```

The editor needs a few Python packages. The first time, `F29Edit.bat` / `F29Edit.sh` offer to create a
private environment (`.venv` next to them) and to install the packages there (needs the internet, a
minute or two); your system Python is not changed. By hand: `python -m pip install -r requirements.txt`.
The editor opens in the web browser when pywebview has no window toolkit to use.

![F-29 Editor: graphics and palettes](docs/img/editor_title.png)
![F-29 Editor: 3D models](docs/img/editor_model.png)
![F-29 Editor: object placement in 3D](docs/img/editor_map3d.png)
![F-29 Editor: missions](docs/img/editor_missions.png)

It opens a game folder (`X.EXE`, `RETAL.00`, `RETAL.01` of any release, also the patched copy in
`work\RETAL`) and lists every resource of the game:

* **Graphics**: title and story screens, cockpit, MFD screens, sprites, fonts and maps, shown in the
  game's own palettes; save and load as PNG.
* **Palettes**: the palettes of the game (flight, maps, theatres); click a colour to change it.
* **3D models**: a 3D view of the 286 models (aircraft, vehicles, ships, buildings); export to OBJ and
  load it back after moving vertices or changing face colours (checked with Blender), or load any OBJ
  as a new shape for a model (in a mod): up to 200 vertices, face colours from materials `c00`-`c33`,
  faces that are concave, not flat or have more than 8 corners are split. The game draws the faces in
  the order of the file, each from the front only (counter-clockwise seen from outside, as Blender
  writes them), and the object's other levels of detail stay as they were. The editor refuses a model
  that would not fit in the game's library memory in some theatre. The table of face colours shared by
  all models.
* **Object placement**: the objects of every theatre and mission, drawn with their own 3D models, in a
  top view (zoom with the wheel, drag to pan) or in 3D (fly around the theatre). Click an object to see
  which object of the model libraries it is, its levels of detail and its name where the game has one
  (the mission targets). Show the scenery and any missions you pick, and give the object types your own
  names in the list (kept in the editor settings). Point at an object in the list or on the map to see
  its model; centre the view on the selected object or jump to the next one of a type. The groups
  (scenery, clouds, missions) open into the list of their objects. In a mod drag an object, type its
  position, give it another type from the list, delete it or add new ones where you click. The editor
  keeps within the game's memory and shows what is left: the placement is read to the last 5600 bytes
  of a 64 KB segment, the object types a theatre uses must fit in the library segment next to the
  others (Europe leaves about 900 bytes), and the game counts the objects of one code in a byte (255).
* **Missions**: what wins each of the 98 missions and what it scores. A condition is "destroy at least N
  objects of a kind", "destroy all of a kind" (mission objects and scenery alike) or "destroy this
  object" (a scenery object of the theatre, picked from a list and shown on the map); a mission is won
  when all its conditions hold. The lists offer only objects the game can destroy (terrain, rivers and
  roads cannot be) and show the points each target is worth. The conditions of all missions share a
  fixed area of `X.EXE`. Each mission also shows how its objects move: what every object that can move does
  in that mission (stands still, flies, fires missiles, drives a route, picks a route at random), which
  can be changed per mission, and the points of each route, which can be edited (a route may be shared
  by several missions). The map's top view draws the routes of the mission groups it shows.
* **Texts**: every text that the game prints (screens, messages, briefings, base descriptions, war
  news, mission names, medals, weapons) and the dictionary of words that the texts share.

Apart from object placement and new model shapes every change keeps the size of the data: the editor
replaces what is in the game, it does not add or remove models or texts, and a new text must fit in the bytes of the old one (the editor uses
the game's dictionary words and invisible padding codes to make it fit). Resources are packed again
with the game's own compression.

Always work on a copy: the editor never writes into the folder it opened. **Create mod…** copies the
game into a new folder (marked with `F29MOD.TXT`), and only such a mod can be edited. A mod and the
Sound Blaster patch work together in either order: make a mod of the patched copy, or patch a mod with
`python patch/build.py MOD_FOLDER FMTOWNS_IMAGE OUT_FOLDER`. To play a mod, copy it to `\RETAL` (in
DOSBox: put its files into `game\` and run `F29U.bat build`).

The user interface is in English and Polish: switch with the PL / EN buttons in the top bar (the
choice is remembered; the first start follows the system language).

## Trivia: the Steam release is a crack

`X.EXE` of the release sold [on Steam](https://store.steampowered.com/app/1302270/F29_Retaliator/) is not the
original one, but the copy cracked in 1991 by INC (International Network of Crackers). The folder still
has `READ1ST.INC` and a `RUNME.BAT` that ends with `INC '91`; it also tries to show the group's info file
`INCFO.INC`, which is missing.

The crack changes six bytes. One skips the check of the key disk. The other five make the question from
the manual ("Which sector does this mission concern?") accept any answer: the game still asks, it just
does not care what you type. Ocean's own CD release (1994) gets rid of the key disk by changing the very
same byte. The patch does not touch these places.

## For developers

* `patch/` – the Sound Blaster patch: `f29sb.asm` (NASM, one source for both releases, `VER=1` /
  `VER=2`), assembled into `f29sb.bin` and `f29sb2.bin`, which are in the repository, so NASM is only
  needed when you change the assembly (`python patch/build.py asm`); `build.py` builds the patch.
* `f29edit/` – the editor (FastAPI + static HTML/JS, window through pywebview).
* `tools/` – the game archives and their compression (`retal_archive.py`), CD images (`iso9660.py`)
  and the FM Towns sound format (`towns_pcm.py`).

## Credits and licence

Han Jammer, Rusty Bits. Created with a lot of help from Claude Code.

Some facts about the 3D model format were first found in the notes of
[AnimaInCorpore/F030F29](https://github.com/AnimaInCorpore/F030F29), a port of the game to the Atari
Falcon030; they were checked on the PC data, and no code was taken from it.

F-29 Retaliator Ultimate and F-29 Editor are free software under the GNU General Public License v3.0
or later, see [LICENSE](LICENSE).

*F29 Retaliator* © 1991 Ocean Software / Digital Image Design; FM Towns version © 1993 Imagineer.
This is a non-commercial fan project, not affiliated with or endorsed by the rights holders. You need
your own copy of the game.
