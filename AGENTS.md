# Repository instructions

This repository owns reproducible diagnostic media sources and their generated
outputs. Every implementation change starts from a GitHub issue and is made on
an issue branch, never directly on `main`.

- Keep generated outputs alongside their sources and update both in one change.
- Run `make ci` before pushing; do not weaken a failing validation.
- Reference the issue in commits and pull requests and require green CI and review.
- Keep the consumer bundle self-contained: generated media and `manifest.json`
  must not require Python, FFmpeg, containers, fonts, or network access.
- Pin generation tools by immutable digest and record source provenance and
  licensing.
- Never add recordings, credentials, fleet configuration, or private event media.
- Avoid full-field rapid flashing. Keep deliberate cadence alternation confined
  to the labelled diagnostic patch and document the photosensitivity caution.

