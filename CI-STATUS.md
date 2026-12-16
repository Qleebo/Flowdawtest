# CI status

Windows CI workflow (`.github/workflows/windows-build.yml`) is prepared locally
(MSVC Release build, `--verify`, `--render` smoke, Python contract/hostile/AES17
tests, `FlowDAW-windows-x64` artifact) but cannot be pushed by the Muse GitHub
App: GitHub returns `403 Resource not accessible by integration` on workflow
files specifically, while normal file pushes to this repository succeed.

To enable CI, either grant the Muse GitHub App **Workflows: Read and write**
for the Qleebo organisation / this repository and accept the updated
permissions, or paste the workflow file in the GitHub web UI at
`.github/workflows/windows-build.yml`. The first push then triggers the
Windows run automatically.
