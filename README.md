# <img src="assets/icon-512.png" width="48" alt=""> Payload

[![CI](https://github.com/douggreenak/payload/actions/workflows/ci.yml/badge.svg)](https://github.com/douggreenak/payload/actions/workflows/ci.yml)

Offload drone and camera SD cards to an external drive on a field laptop. Payload
works out which device recorded each file, puts each device's files in its own
next-numbered folder, and copies and verifies them. You choose each time whether the
files stay on the card or are deleted from it afterwards. A native app on each system. Copying is fully offline; the only network use is an optional
check for a new version.

## Screenshots

### Learn: set it up from footage you already have

Point **Learn** at a folder of sorted footage. It groups the files by how they are
named, fills in the device from your folder names, and you confirm.

| macOS | Windows | Linux |
|---|---|---|
| ![macOS, Learn](docs/screenshots/macos-learn.png) | ![Windows, Learn](docs/screenshots/windows-learn.png) | ![Linux, Learn](docs/screenshots/linux-learn.png) |

### Ready to offload: where the files go

Files are grouped by how they are named. Each group is shown with the device it
goes to and the new folder that device gets. Change any group from its drop-down.

| macOS (SwiftUI) | Windows (WinUI 3) | Linux (GTK 4 / libadwaita) |
|---|---|---|
| ![macOS, ready to offload](docs/screenshots/macos.png) | ![Windows, ready to offload](docs/screenshots/windows.png) | ![Linux, ready to offload](docs/screenshots/linux.png) |

### Before anything is deleted

With **Delete them from the card** chosen, Payload lists exactly what will happen and
offers **Copy only** one last time.

| macOS | Windows | Linux |
|---|---|---|
| ![macOS, the question](docs/screenshots/macos-confirm.png) | ![Windows, the question](docs/screenshots/windows-confirm.png) | ![Linux, the question](docs/screenshots/linux-confirm.png) |

### The first time you open it

![Linux, the welcome view](docs/screenshots/linux-welcome.png)

### When it can't tell

A file type Payload has not seen before is flagged, and nothing copies until you
choose a device for it (or leave it on the card).

![Linux, a group that needs a choice](docs/screenshots/linux-choose.png)

### Big cards

With many kinds of file the map scrolls and its rows get shorter, so the Offload
button stays in view. It shows how many kinds of file and how many files there are.

![Linux, 36 groups and 1,440 files](docs/screenshots/linux-many.png)

### Finished

| macOS | Windows | Linux |
|---|---|---|
| ![macOS, offload finished](docs/screenshots/macos-done.png) | ![Windows, offload finished](docs/screenshots/windows-done.png) | ![Linux, offload finished](docs/screenshots/linux-done.png) |

### Settings

| macOS | Windows | Linux |
|---|---|---|
| ![macOS settings](docs/screenshots/macos-settings.png) | ![Windows settings](docs/screenshots/windows-settings.png) | ![Linux settings](docs/screenshots/linux-settings.png) |

### During a copy (Linux)

| Copying | Closing mid-copy | Cancelled |
|---|---|---|
| ![Copy in progress](docs/screenshots/linux-copying.png) | ![Confirmation before stopping](docs/screenshots/linux-stop.png) | ![Cancelled, card untouched](docs/screenshots/linux-cancelled.png) |

### Updates (Linux; an example with a made-up newer version)

![Update prompt](docs/screenshots/linux-update.png)

## Install

Download from the [latest release](https://github.com/douggreenak/payload/releases/latest)
**before you go into the field**. After that no internet connection is needed.

| System | File | Install |
|---|---|---|
| Windows 10 (1809+) / 11 | `...-windows-setup.exe` | Run it. It is not code-signed, so choose **More info → Run anyway** if SmartScreen asks. |
| Mac, Intel (macOS 13+) | `...-macos-intel.dmg` | Open it and drag Payload to Applications. |
| Mac, Apple silicon | `...-macos-apple-silicon.dmg` | Same. |
| Ubuntu 24.04+ / Debian 13 | `payload_..._all.deb` | `sudo apt install ./payload_*_all.deb` |

The Windows and Mac installers contain everything they need. The Linux package
uses the system's Python, GTK 4 and libadwaita, which Ubuntu Desktop already has;
on other desktops install it while online so `apt` can fetch them.

The Mac app is not notarized. The first time, macOS will block it: open
**System Settings → Privacy & Security** and choose **Open Anyway**. When macOS
asks whether Payload may access removable volumes, choose **Allow**.

## First-time setup

Plug in the external drive and choose it under **Copy to**. Then tell Payload about
your devices, in whichever way suits you:

- **You have sorted footage:** use **Learn**, below.
- **You don't:** put in a card and pick **New device…** next to each kind of file.
- **By hand:** **Settings → Devices and folder names**.

To use Learn:

1. Plug in the external drive and press **Learn**. It only looks at file names: nothing is
   copied, moved or deleted.
2. Choose the folder that holds your footage (the drive itself is fine).
3. Payload lists each kind of file name it found, with the device it thinks
   recorded it. Correct any that are wrong, leave a box empty to ignore it, and
   press **Remember these**.

It creates any devices that are missing, and remembers which names are theirs.
If no external drive folder is chosen yet and the folder you picked is on another
drive and holds numbered folders, it becomes the external drive folder. You can
press Learn again at any time, for example after buying a camera.

Where folders are not numbered, name one folder per device (`Mavic 3`, `Sony`),
put a few files in each and point Learn at the folder that holds them. If you give
a device a different name from its folders, its new folders still follow the
existing ones (`DJI Drone 14` after `DJI Drone 13`).

## Use

1. Insert the card. If it is the only card found, it is selected for you.
2. Leave **Auto-detect** on and Payload works out which device recorded each file,
   or click a device to send everything to it.
3. Look at **Where the files go**: each group of like files, its device and the
   new folder that device gets. Change a group with its drop-down, set it to
   **Leave on card**, or pick **New device…**. The full paths being copied **from**
   and **to** are always shown above the button.
4. Under **After copying**, choose **Keep the files on the card** or **Delete them
   from the card**. The line below says how many files that affects, and so does the
   button. Payload remembers the choice; a new install starts with Keep.
5. Click the button. If files would be deleted, Payload asks first and you can still
   choose **Copy only**.
6. When it says Done, it lists the new folders and what was deleted. Eject the card.

Before you start, Payload also points out anything unusual: too little space, a
"Copy to" folder that is on this computer instead of an external drive, a locked card, a drive this computer cannot write to, a "card" that looks like an ordinary drive,
or files that seem to be on the external drive already.

## Which device recorded a file

A card can hold files from several devices. Payload sorts them into groups by
how they are named and what type they are. `DJI_0042.MP4` and `DJI_0043.MP4`
are one group (`DJI_####.MP4`); `IMG_1234.CR3` is another. Each group goes to the
device that has recorded files like it before, and every device gets its own
next-numbered folder. A card with a Mini 2 and a Canon on it becomes
`DJI Mini 2 13` and `Canon 8` in one offload.

It learns from four places, strongest first:

1. Rules you write for a device (Settings → the device → **Always recognise files named**, for example `DJI_* *.LRF`).
2. What you told it with **Learn**.
3. Earlier offloads: every offload teaches it which device a group belongs to.
4. The files already in each device's folders on the external drive, so it can
   recognise your devices the first time it sees the drive.

When it can't tell (a new kind of file, or two devices that name files alike,
such as a plane and an FPV drone that both use an O4 Pro) it leaves the group
unassigned and asks you to choose. Nothing copies until every group is either
assigned or set to **Leave on card**. Choosing a device for `DJI_####.MP4` also
covers an unknown `DJI_####.JPG` next to it. A guess based only on file type is
labelled as a guess. If you pick a device yourself, that one chip sends every
file there.

## Settings

The main window is the device, the card, the drive, the map and whether to keep or
delete. Everything else is under **Settings**: your devices, their folder
names and recognition rules, a one-time folder name, other card or drive folders, and
update checks.

Nothing about your gear is built in. A new install starts with no devices; press
**Learn**, or use **Add common devices** in Settings for the usual four. Under **Advanced** you can change
the tag put on a folder while it is still copying (default `(INCOMPLETE)`), name
drives that should always count as cards (for example `EOS`), and name drives
that should never be listed (for example `Backup`). Copy verification stays on
and can't be turned off.

## Updates

When Payload starts it asks GitHub whether a newer release exists. It sends nothing
about you or your files, never does this while copying, and only looks at this
project's public releases. If there is one, it asks whether to update. Say yes
and it downloads the installer for your system, checks it against the release's
`SHA256SUMS.txt`, installs it and restarts:

- **Mac:** replaces `Payload.app` in place (it needs to be somewhere you can write to).
- **Windows:** runs the setup program quietly; Windows may ask for permission if it was installed for all users.
- **Linux:** installs the `.deb` with `apt` after a password prompt.

Turn the check off, or run it now, under **Settings → Updates**. Set the
environment variable `PAYLOAD_UPDATES=off` to disable all update traffic.

## Folder names

Each offload makes a new numbered folder. Payload looks a few levels into the
external drive and follows what is already there:

| Already on the drive | Next folder |
|---|---|
| `DJI Mini 2 12` | `DJI Mini 2 13` |
| `canon_007`, `canon_008` | `canon_009` |
| `2026-05-01 Canon 3` | `<shooting date> Canon 4` |
| `2025/Canon 8` | `<shooting year>/Canon 9` |
| `Canon/7` | `Canon/8` |

A device with nothing on the drive yet follows the style the others share, or
starts as `<name> 1`. The summary says which folder it copied the style from.

You can always override it:

- **Next copy only** (under **Settings**): type any name (or `Trips/Alaska day 1`) for this one copy.
  An existing folder is never written into.
- **Folder pattern** (under **Settings**): a fixed rule per device, built from
  `{device}`, `{n}`, `{n:03}`, `{date}`, `{year}`, `{month}`, `{day}` and `/`.
  For example `{year}/{device} {n:03}`. This is also how to keep using a folder
  name that differs from the device, such as `DJI Drone {n}`.
- **Next folder number**: the lowest number to use next.
- **File types to leave on the card**: for example `LRF THM` to skip DJI's
  preview files. Skipped files are not copied and not deleted.
- **Keep the card's folder layout**: copy `DCIM/...` as it is, not one flat folder.

With several devices on one card, a typed name only works if all the files go to
one device.

## What happens to your files

1. Files are copied into each device's new folder with ` (INCOMPLETE)` added to its name
   (the tag is editable in Settings). Existing folders are never written into.
2. Every copy is read back and compared with the original by SHA-256.
3. The ` (INCOMPLETE)` is removed.
4. **Only if you chose to delete**, and only once every file of every device has a
   checked copy, those files are deleted from the card, one at a time. Each copy is
   looked up again just before its original goes.

If anything fails, or you cancel before step 4, **nothing is deleted**. The message says
so, and names any unfinished `(INCOMPLETE)` folder, which you can remove. Cancelling
during step 4 stops the deleting: the rest of the files stay on the card.

Payload copies exactly the plan it showed you. If the card or the drive changed in the
meantime, it stops and shows the new plan instead. It never deletes anything from the
external drive, and it keeps the computer awake during a copy.

"Footage" means everything in `DCIM`, `PRIVATE` and `CONTENTS`, plus video, photo
and subtitle files elsewhere on the card. Other files are listed, and neither copied nor deleted. Files go
straight into the new folder unless names collide, in which case the card's folder
structure is kept. Each folder gets a `payload-manifest.txt` of checksums.

## Limits

- One copy on one external drive is not a backup. Make a second copy when you can.
- Format the external drive as exFAT to use it on all three systems. FAT32 cannot
  hold files over 4 GB.
- The card must be a separate disk. Payload refuses folders on the computer's own
  disk, and drives that already hold Payload folders.
- Recognition is a good guess, not a certainty. Check the map before you offload,
  especially with devices that name files alike.
- Settings and what Payload has learned are stored in `.payload.json` in your home folder.

## How it is built

`payload/core.py` does the copying, verifying and deleting, and is the only code
that touches your files. `payload/recognize.py` decides which device recorded a
file, and `payload/updater.py` is the only code that uses the network. The GTK app
calls the engine directly. The SwiftUI and WinUI apps run it as a bundled helper
and talk to it over pipes, so nothing opens a network port.

| Folder | What it is |
|---|---|
| `payload/` | Engine and the GTK app |
| `mac/` | SwiftUI app |
| `windows/` | WinUI 3 app |
| `packaging/` | `.deb`, `.dmg` and Windows installer |

## Development

    python3 -m unittest discover -s tests -t .       # unit tests
    python3 tests/fetch_samples.py samples           # real camera files
    python3 tests/e2e.py --samples samples           # card -> engine -> drive, on virtual disks
    python3 packaging/build.py                       # installer for this OS
    python3 -m payload                               # run the GTK app from source

UI tests run the installed app on virtual disks with a card from a Mini 2 and a Canon, and check that each device's files land in the right folder. `tests/ui_windows.py` operates the
real controls through Windows UI Automation; `tests/ui_linux.py` triggers the GTK
widgets from code; `tests/ui_mac.py` has the app drive itself through the same
actions its buttons call. Virtual disks need
administrator rights on Windows and passwordless sudo on Linux. CI runs all of
them with networking blocked, and pushing a `v*` tag publishes the installers.
