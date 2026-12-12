# ThermalCore security

The installed Windows tray is a native process. After session consent, its service reads CPU sensors through the signed PawnIO module and returns measurements through a local pipe. The optional Python diagnostics read frames published by the tray. Run the Windows demos as a standard user in a trusted checkout. The demos change the affinity or preferred processor of their own worker thread. The Windows adapter requests read-only access to the ThermalCore session telemetry mapping and loads its Windows DLLs from System32.

## Trusting measurements

On Linux, the live worker reads kernel sensor and utilization data from sysfs and procfs and sets affinity on its own thread.

On Windows, the Python diagnostic worker expects the ThermalCore tray publisher in the current Windows session. It checks the socket and core counts, temperature range, and load percentages before using a sample. These checks can reject malformed readings. A process able to supply plausible values through that mapping could still influence placement decisions and benchmark results. Use a trusted ThermalCore installation and keep the machine's firmware thermal protections enabled.

## Automated checks

GitHub Actions runs Bandit on the Python source and pip-audit against the package versions installed for each CI test and portable-build environment. Medium- and high-severity Bandit findings, known dependency vulnerabilities, and dependency audit failures fail the corresponding job. The test workflow uses a read-only repository token and pins its actions to specific upstream release commits. Dependabot checks those action pins weekly.

## Credentials

ThermalCore runs without API keys. Keep local credentials in your OS credential store or in a local environment file if a future integration needs one. Git ignores local environment files and common private-key files. Use placeholder values in any committed `.env.example` or `.env.template`.

Store credentials required by a future CI job in GitHub Actions secrets. Treat Actions variables, console logs, workflow artifacts, and portable distributions as places where credentials can be exposed. If a credential is committed or included in a build, revoke or rotate it with the provider immediately. Removing the file alone leaves copies in Git history and past builds.
