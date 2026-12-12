# Publishing Windows builds

Each pack is a complete installer. Increment the integer in `pack.h` before building a new pack. The app’s update check, the MSI upgrade number and the pack label use that integer.

1. Build using `windows/build-monitor.ps1 -OutputDirectory <new-directory>`, or download the tested **ThermalCore-Windows** artifact from the Windows monitor workflow. For an Actions artifact, ZIP its extracted installer files at the archive root.
2. From the repository root, run `python windows/packs.py pack <setup.zip>`. This checks the ZIP, records its SHA-256 and updates the Pages download and update feed. Commit and push the generated Pages files.
3. After at least three further packs, run `python windows/packs.py version X.Y.Z` to group them under a named version. The last cumulative installer in that group contains all its updates. Commit and push the updated catalog and Pages index, then publish that installer as a GitHub Release for the named version. Individual packs are distributed on Pages.

The last three named versions appear at the bottom of the site. Older downloads retain their original filenames and checksums.
