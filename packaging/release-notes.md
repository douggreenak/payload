Payload 2.3 can update itself.

- **Update check:** at startup Payload looks for a newer release on GitHub, and asks before doing anything. It never checks during a copy and sends nothing about you or your files.
- **One-click update:** the download is verified against the release checksums, installed, and Payload restarts. Mac replaces the app, Windows runs the setup quietly, Linux installs the .deb with apt.
- **Settings → Updates:** turn the check off or run it now.

The Mac and Windows apps are not code-signed. See the README for how to open them the first time.
