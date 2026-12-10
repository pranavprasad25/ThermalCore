# ThermalCore security

ThermalCore runs as a local Python program. Run the Windows demos as a standard user in a trusted checkout. The demos change the affinity or preferred processor of their own worker thread. The Windows adapter requests read-only access to the Core Temp shared-memory mapping and loads its Windows DLLs from System32.

## Trusting measurements

On Linux, the live worker reads kernel sensor and utilization data from sysfs and procfs and sets affinity on its own thread.

On Windows, the scheduler trusts the Core Temp publisher in the current Windows session. It checks the socket and core counts, temperature range, and load percentages before using a sample. These checks can reject malformed readings. A process able to supply plausible values through that mapping could still influence placement decisions and benchmark results. Use a trusted Core Temp installation and keep the machine's firmware thermal protections enabled.

## Automated checks

GitHub Actions runs Bandit on the Python source and pip-audit against the package versions installed for each CI test and portable-build environment. Medium- and high-severity Bandit findings, known dependency vulnerabilities, and dependency audit failures fail the corresponding job. The test workflow uses a read-only repository token and pins its actions to specific upstream release commits. Dependabot checks those action pins weekly.
