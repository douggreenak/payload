Payload 2.6.0 makes it plain where files go and what is deleted.

**You always choose what happens to the card**
- **Keep the files on the card** or **Delete them from the card** is on the main window, next to the button. New installs start with Keep.
- A copy that deletes asks first. It lists the folders and the number of files, and offers **Copy only**.
- The full paths, the number of files that will be deleted and what stays behind are always in view.

**Fixed**
- With several devices on one card, the first device's files were deleted before the second device's were copied. If that second copy was cancelled or failed, Payload wrongly said nothing had been deleted. (Every deleted file did have a verified copy.) Now nothing is deleted until everything is copied and checked.
- Cancel did nothing while files were being deleted. It now stops, and the rest stay on the card.
- Files added to the card after the plan was shown could be copied and deleted. Payload now refuses and shows the new plan.
- Two devices with the same folder pattern were shown the same new folder.
- Renaming a device made Payload forget how it names its files.
- On Windows, drives now show their names instead of only a letter, and the drive-name settings work.
- An update check on a slow connection no longer blocks a copy.

**Easier to use**
- A welcome view for new users, and **New device…** right in the map.
- Warnings before you start: too little space, a locked card, a read-only drive, a drive that is not a camera card, or files that seem to be on the drive already.
- One progress bar with the time left. The computer stays awake during a copy.
- A finished view with **Open folder**, and errors in plain words.

The Mac and Windows apps are not code-signed. See the README for how to open them the first time.
