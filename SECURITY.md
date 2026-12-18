# Reporting a security issue

Use [GitHub's private vulnerability report](https://github.com/pranavprasad25/ThermalCore/security/advisories/new). Include the Windows build, ThermalCore version and pack, affected component, impact and the smallest steps needed to reproduce the problem. Omit credentials, complete memory dumps, private paths and unrelated process names. Keep sensitive details out of public issues.

Security fixes target the newest Windows x64 pack. Older packs and grouped releases are kept for reference. Upgrade to the latest pack before checking whether an issue persists.

## Installing and updating

Download the complete ZIP from [ThermalCore on GitHub Pages](https://pranavprasad25.github.io/ThermalCore/). Compare the SHA-256 digest with the download page and the [catalog](docs/packs/catalog.json) before extracting. A hash checks whether the file matches the published bytes. It cannot authenticate a publisher if the file and the hash are both replaced.

ThermalCore's MSI and executables are unsigned. Pack 7 setup checks the MSI against the digest embedded during the build. First-time sensor setup downloads a separate PawnIO installer, checks its pinned SHA-256 and Windows signature, and requests administrator approval. Quit the old tray process before upgrading. Keep Windows security controls and firmware thermal protections enabled.

**Check for updates** reads a short pack number from a fixed HTTPS address on GitHub Pages. Pack 7 rejects redirects. It never downloads or executes updates automatically.

## What runs on the laptop

The Windows tray starts at sign-in. The tray asks for consent before beginning its own sensor and placement session. Closing the panel keeps monitoring active. Choose **Stop monitoring** or quit to end the session.

The on-demand service runs as LocalSystem. It reads CPU measurements and handles short in-memory scheduler traces. Its local named pipe rejects remote connections. Pack 7 limits access to interactive users, administrators and the system. Other local clients with access can request sensor data independently of the tray prompt. Trace candidates and watched threads must match the client's account and session. Clients cannot specify a driver command or register address. The service exits after a minute without a request.

The normal user process requests a temporary preferred processor. It checks processor restrictions and excludes foreground window threads and higher-priority work. Windows decides where to run the thread. The tray can show local thread and process IDs. It does not send measurements or IDs to the project or write a persistent trace file. Diagnostic scripts run separately and may save output if requested. Treat diagnostic inputs as untrusted.

## Repository and distribution

GitHub checks for secrets, vulnerable dependencies and code scanning findings. Pull requests also run dependency review. Windows CI checks setup integrity, upgrades, installed notices, scheduling policy and cleanup. The CI scheduler exercise uses test inputs on a disposable runner. It cannot establish hardware performance.

The [MIT license](LICENSE) covers ThermalCore. [Third-party notices](windows/THIRD-PARTY.txt) identify the bundled modules and the separate driver. [Privacy and download information](https://pranavprasad25.github.io/ThermalCore/security.html) describes external connections.
