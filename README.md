# ShortCheck

**Offline quality checks for vertical short videos.** ShortCheck is an original Python CLI that catches common delivery mistakes before uploading a Short, Reel, or similar vertical video. It does not upload, edit, or collect analytics. The default checks are a practical delivery preset, not official platform policies.

## Quick start

Requires Python 3.9+ and FFmpeg/FFprobe on PATH. No Python runtime dependencies.

```sh
python shortcheck.py my-reel.mp4 --scan
python shortcheck.py my-reel.mp4 --scan --json
python shortcheck.py my-reel.mp4 --scan --strict --max-duration 35 --min-fps 30
```

The project can also be installed locally using `python -m pip install .` (setuptools must be available). Then use `shortcheck ...`. Run `python shortcheck.py --help` for all thresholds. On Windows, use `py shortcheck.py ...` if Python's command is `py`. Install FFmpeg using its official installation instructions: https://ffmpeg.org/download.html.

## Checks and defaults

| Check | Default | Severity |
|---|---|---|
| Display aspect (rotation and sample aspect considered) | 9:16 ±2% relative | Fail |
| Display resolution | ≥720×1280 | Fail |
| Duration | 1–60 seconds inclusive | Fail |
| Metadata average frame rate | ≥24fps | Fail |
| Video and audio tracks | Required; `--allow-no-audio` permits silent video with warning | Fail |
| Sample peak | ≥−0.1 dBFS | Warn |
| Silence | ≥1.5s below −45dB | Warn |
| Black intervals (`--scan`) | ≥0.6s | Warn |
| Freeze intervals (`--scan`) | ≥1.5s at −60dB difference threshold | Warn |

Audio is measured when present, including without `--scan`. With `--scan`, the selected video is decoded in the same run. Analysis is restricted to the first non-attached-picture video and first audio stream. No output media is written. Input file and all analysis stay local.

**Exit codes:** 0 pass or warnings; 1 failed delivery check (warnings also fail under `--strict`); 2 unreadable media, missing dependency, timeout, decoder error, or invalid CLI arguments. Use `--json` for automation; valid inspection results always carry a schema version and issue codes.

## Examples

```sh
# Landscape custom preset (1920×1080):
python shortcheck.py wide.mp4 --aspect 1.7777778 --min-width 1920 --min-height 1080
# 35s English/Hindi Shorts with stricter motion warning:
python shortcheck.py short.mp4 --max-duration 35 --min-fps 30 --freeze-seconds 0.8 --scan --strict
# JSON report to disk:
python shortcheck.py clip.mp4 --scan --json > qc.json
```

The `examples/` folder includes synthetic reproducible QC result samples. Exit status 1 is expected for the intentionally bad example; this is not a test failure.

## Interpretation and limitations

- Frame rate comes from container metadata, **not actual unique frames per second**. A 30fps export containing repeated source frames may still pass FPS; freeze detection catches long stationary periods but not all duplicated frames or stutter.
- Black/freeze/silence detection is heuristic. Intentional fades, still graphics, dramatic pauses and quiet audio can legitimately warn. Always review the intervals visually and by listening.
- Audio sample peak is not true peak or integrated LUFS. There is no speech recognition, caption, copyright, factual accuracy, visual aesthetic, or platform eligibility certification.
- Orthogonal rotation metadata is recognized; non-right-angle transforms, variable frame cadence, HDR presentation, and unusual aspect metadata require manual inspection.
- Duration is taken from the selected video stream where available, otherwise the container. Intervals are filter timestamp estimates; trailing events close at known duration when needed.
- This version scans one video file per invocation. Use a shell loop for batches. The default subprocess timeout is 180s, adjustable with `--timeout`.
- Tested locally on Python 3.12 and FFmpeg 7.1.6; CI is configured for Python 3.9 and 3.12 Ubuntu; see the repository Actions tab for actual run results. Windows/macOS execution is intended but not locally verified.

## Development

```sh
python -m unittest discover -s tests -v
```

Tests generate short original synthetic color/motion/tone inputs using FFmpeg. There are no embedded user media, tokens, external services, or downloaded recordings. The CI workflow runs the same command. Add regression tests when changing a threshold or issue code; retain the JSON schema version until a breaking change.

### Project status and license

Version 0.1.0 is the initial version of this independent project, created with AI-assisted development and tested locally. It is new and does not claim established adoption or an external contributor community. Bug reports and constructive feedback are welcome. Licensed under the MIT License; see [LICENSE](LICENSE).
