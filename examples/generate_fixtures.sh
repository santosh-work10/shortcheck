#!/bin/sh
set -eu
cd "$(dirname "$0")"
ffmpeg -y -v error -f lavfi -i testsrc2=size=720x1280:rate=30 -f lavfi -i sine=frequency=300:sample_rate=48000 -t 3 -c:v libx264 -threads 1 -pix_fmt yuv420p -c:a aac synthetic-pass.mp4
ffmpeg -y -v error -f lavfi -i color=black:size=320x180:rate=12 -t 3 -c:v libx264 -threads 1 -pix_fmt yuv420p synthetic-fail.mp4
