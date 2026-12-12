# <img src="assets/icon-512.png" width="48" alt=""> Payload

[![CI](https://github.com/douggreenak/payload/actions/workflows/ci.yml/badge.svg)](https://github.com/douggreenak/payload/actions/workflows/ci.yml)

Offload drone and camera SD cards to an external drive on a field laptop
(Windows, macOS, Linux). Works offline.

## Install

Download from the [latest release](https://github.com/douggreenak/payload/releases/latest).
Do this before you go into the field. Nothing else needs to be installed.

| System | File | Install |
|---|---|---|
| Windows 10/11 | `...-windows-setup.exe` | Run it. It is not code-signed, so choose **More info → Run anyway** if SmartScreen asks. |
| Mac, Intel | `...-macos-intel.dmg` | Open it and drag Payload to Applications. |
| Mac, Apple silicon | `...-macos-apple-silicon.dmg` | Same. |
| Linux (Debian, Ubuntu) | `payload_..._amd64.deb` | `sudo apt install ./payload_*_amd64.deb` |

The Mac app is not notarized. The first time, macOS will block it: open
**System Settings → Privacy & Security** and choose **Open Anyway**. When macOS
asks whether Payload may access removable volumes, choose **Allow**.

Payload opens in your web browser and only listens on the laptop itself. Close
the page or click **Quit** to exit; a copy in progress finishes first.

To run from source instead (Python 3.9+, no packages), use `Payload.bat`,
`Payload.command`, or `python3 -m payload`.

## Use

1. Click the device the card came from.
2. Insert the card. If it is the only card detected, it is selected for you.
3. Choose the folder on the external drive (remembered next time).
4. Check the summary line and click **Offload**.
5. When it says Done, eject the card.

Each offload makes a new folder such as `DJI Mini 2 1`, `DJI Mini 2 2`. Rename
devices or set the next number under **Devices and folder names**.

The plane and the FPV drone both use an O4 Pro, so their cards look alike.
Check which device is selected before you offload.

## What happens to your files

1. Footage is copied into `<name> <number> (INCOMPLETE)`.
2. Every copy is read back and compared with the original by SHA-256.
3. The folder is renamed to `<name> <number>`.
4. Only then are those files deleted from the card.

If anything fails or you cancel, nothing is deleted. You can remove the
`(INCOMPLETE)` folder and run it again.

"Footage" means everything in `DCIM`, `PRIVATE` and `CONTENTS`, plus video, photo
and subtitle files elsewhere on the card. Other files are left alone. Files go
straight into the new folder unless names collide, in which case the card's folder
structure is kept. Each folder gets a `payload-manifest.txt` of checksums.

## Limits

- One copy on one external drive is not a backup. Make a second copy when you can.
- Format the external drive as exFAT to use it on all three systems. FAT32 cannot
  hold files over 4 GB.
- The card must be a separate disk. Payload refuses folders on the computer's own
  disk, and drives that already hold Payload folders.
- Settings are stored in `.payload.json` in your home folder.

## Development

    python3 -m unittest discover -s tests -t .       # unit tests
    python3 tests/fetch_samples.py samples           # real camera files
    python3 tests/e2e.py --samples samples           # card -> app -> drive, on virtual disks
    pip install pyinstaller && python3 packaging/build.py   # installer for this OS

The end-to-end test needs administrator rights on Windows and passwordless sudo on
Linux. Pushing a `v*` tag builds, tests and publishes the installers.
