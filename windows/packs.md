# Publishing Windows builds

Each pack is a complete installer. Local builds require Windows x64, PowerShell, MinGW-w64 GCC and windres, and the WiX 5 command-line tool. Set the next pack number, product version and matching numeric file version in `pack.h`. The update feed compares pack numbers. The MSI and both executables use the product version. Increase it with every pack and give the last pack in a group the intended release version.

1. Build using `windows/build-monitor.ps1 -OutputDirectory <new-directory>`, or download the tested **ThermalCore-Windows** artifact from the Windows monitor workflow. For an Actions artifact, ZIP its extracted installer files at the archive root.
2. From the repository root, run `python windows/packs.py pack <setup.zip>`. You can pass several successive ZIPs in ascending pack order with the final pack number in the header. This checks the ZIPs, records each SHA-256 and updates the Pages download and update feed. Commit and push the generated Pages files.
3. After at least three further packs, run `python windows/packs.py version X.Y.Z` to group them under a named version. The last cumulative installer in that group contains all its updates. Commit and push the updated catalog and Pages index, then publish that installer as a GitHub Release for the named version. Individual packs are distributed on Pages.

The last three named versions appear at the bottom of the site. Older downloads retain their original filenames and checksums.

Before pushing the download, run `python -B windows/packs.py verify`. It checks the catalog against every published ZIP, checks the feed and current download, and verifies the current installer digest and notices. Run the Windows monitor workflow against the source before distributing its artifact. The build fills in the MSI digest in Setup.cmd, so a checkout's template cannot install an arbitrary MSI. Keep the public source link and module archive hash current when changing modules.
