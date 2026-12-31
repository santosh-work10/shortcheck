#!/usr/bin/env python3
"""Offline vertical-video quality control. No upload, no dependencies beyond FFmpeg."""
from __future__ import annotations
import argparse
import json
import math
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

__version__ = "0.1.0"
SCHEMA_VERSION = 1

class MediaError(RuntimeError):
    """The input could not be inspected completely."""

def fraction(value, default=None):
    try:
        n = Fraction(str(value).replace(":", "/"))
        return float(n) if n > 0 else default
    except (ValueError, ZeroDivisionError, TypeError):
        return default

def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None

def execute(command, timeout):
    try:
        p = subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           check=False, timeout=timeout)
    except FileNotFoundError as e:
        raise MediaError(f"Required executable not found: {command[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise MediaError(f"{command[0]} timed out after {timeout:g} seconds") from e
    if p.returncode:
        raise MediaError(f"{command[0]} failed: {p.stderr.strip()[-500:]}")
    return p

def metadata(path, timeout):
    p = execute(["ffprobe","-v","error","-show_format","-show_streams","-of","json",str(path)], timeout)
    try:
        doc = json.loads(p.stdout)
    except json.JSONDecodeError as e:
        raise MediaError("ffprobe returned invalid metadata") from e
    streams = doc.get("streams", [])
    videos = [s for s in streams if s.get("codec_type")=="video"
              and not s.get("disposition",{}).get("attached_pic")]
    audios = [s for s in streams if s.get("codec_type")=="audio"]
    v = videos[0] if videos else {}
    duration = number(v.get("duration")) or number(doc.get("format",{}).get("duration"))
    w,h = v.get("width"),v.get("height")
    sar = fraction(v.get("sample_aspect_ratio"),1.0)
    rot=number(v.get("tags",{}).get("rotate")) or 0.0
    for side in v.get("side_data_list",[]):
        if "rotation" in side:
            rot=number(side["rotation"]) or 0.0
    display_w,display_h=(w*sar,h) if w and h else (None,None)
    if display_w and abs(abs(rot)%180-90)<1.0:
        display_w,display_h=display_h,display_w
    return {
        "duration_seconds":duration, "width":w,"height":h,
        "display_width":display_w,"display_height":display_h,
        "display_aspect_ratio": display_w/display_h if display_w and display_h else None,
        "sample_aspect_ratio":sar,"rotation_degrees":rot,
        "average_fps":fraction(v.get("avg_frame_rate")),
        "nominal_fps":fraction(v.get("r_frame_rate")),
        "video_codec":v.get("codec_name"),"video_stream_index":v.get("index"),
        "audio_stream_count":len(audios),
        "audio_codec":audios[0].get("codec_name") if audios else None,
        "audio_stream_index":audios[0].get("index") if audios else None,
    }

def find_events(log, label_start, label_end, duration):
    """Pair FFmpeg filter events, closing trailing intervals at video duration when known."""
    events=[]; start=None
    pattern = re.compile(r"(?P<kind>"+re.escape(label_start)+"|"+re.escape(label_end)+r"):\s*(?P<value>-?\d+(?:\.\d+)?)")
    for m in pattern.finditer(log):
        t=float(m.group("value"))
        if m.group("kind")==label_start:
            start=max(0,t)
        elif start is not None and t>=start:
            events.append({"start":round(start,3),"end":round(t,3),"duration":round(t-start,3)})
            start=None
    if start is not None and duration is not None and duration>=start:
        events.append({"start":round(start,3),"end":round(duration,3),"duration":round(duration-start,3)})
    return events

def measure(path, m, cfg):
    cmd=["ffmpeg","-hide_banner","-nostdin","-xerror","-v","info","-threads","1",
         "-i",str(path)]
    if m["video_stream_index"] is not None and cfg.scan:
        cmd += ["-map",f"0:{m['video_stream_index']}","-vf",
                f"blackdetect=d={cfg.black_seconds}:pix_th=0.10,freezedetect=n=-60dB:d={cfg.freeze_seconds}"]
    else:
        cmd += ["-vn"]
    if m["audio_stream_index"] is not None:
        cmd += ["-map",f"0:{m['audio_stream_index']}","-af",
                f"silencedetect=noise={cfg.silence_db}dB:d={cfg.silence_seconds},volumedetect"]
    else:
        cmd += ["-an"]
    if "-vn" in cmd and "-an" in cmd:
        return {"scanned":False,"audio_measured":False}
    cmd += ["-f","null","-"]
    log=execute(cmd,cfg.timeout).stderr
    output={"scanned": bool(cfg.scan and m["video_stream_index"] is not None),
            "audio_measured":m["audio_stream_index"] is not None}
    if output["audio_measured"]:
        for tag in ("mean_volume","max_volume"):
            matches=re.findall(tag+r":\s*(-?(?:\d+(?:\.\d+)?|inf))\s*dB",log)
            output[tag+"_dbfs"]=number(matches[-1]) if matches else None
        output["silence"]=find_events(log,"silence_start","silence_end",m["duration_seconds"])
    if output["scanned"]:
        output["black"]=find_events(log,"black_start","black_end",m["duration_seconds"])
        output["freeze"]=find_events(log,"freeze_start","freeze_end",m["duration_seconds"])
    return output

def check(m, scan, cfg):
    issues=[]
    def add(code,severity,message): issues.append({"code":code,"severity":severity,"message":message})
    if m["video_stream_index"] is None:
        add("NO_VIDEO","fail","No moving video stream"); return issues
    ratio=m["display_aspect_ratio"]
    if ratio is None or abs(ratio-cfg.aspect)/cfg.aspect>cfg.aspect_tolerance:
        add("ASPECT","fail",f"Display aspect {ratio!s}; expected {cfg.aspect:g} (relative tolerance {cfg.aspect_tolerance:.1%})")
    if not m["display_width"] or m["display_width"]<cfg.min_width or m["display_height"]<cfg.min_height:
        add("RESOLUTION","fail",f"Display dimensions {m['display_width']}×{m['display_height']}; minimum {cfg.min_width}×{cfg.min_height}")
    d=m["duration_seconds"]
    if d is None or not cfg.min_duration<=d<=cfg.max_duration:
        add("DURATION","fail",f"Duration {d!s}s; expected {cfg.min_duration:g}–{cfg.max_duration:g}s")
    if m["average_fps"] is None or m["average_fps"]<cfg.min_fps:
        add("FPS","fail",f"Average metadata frame rate {m['average_fps']!s}; minimum {cfg.min_fps:g}fps")
    if not m["audio_stream_count"]:
        if not cfg.allow_no_audio: add("NO_AUDIO","fail","No audio stream found")
        else: add("NO_AUDIO","warn","No audio stream found (allowed)")
    if scan.get("audio_measured"):
        peak=scan.get("max_volume_dbfs")
        if peak is None: add("AUDIO_PEAK_UNKNOWN","warn","Audio peak unavailable or digital silence")
        elif peak>=cfg.peak_limit: add("AUDIO_PEAK","warn",f"Sample peak {peak:g}dBFS reaches threshold {cfg.peak_limit:g}dBFS")
        for event in scan.get("silence",[]):
            add("SILENCE","warn",f"Silence {event['start']:g}–{event['end']:g}s ({event['duration']:g}s)")
    for label,code in (("black","BLACK"),("freeze","FREEZE")):
        for event in scan.get(label,[]):
            add(code,"warn",f"{label.title()} interval {event['start']:g}–{event['end']:g}s ({event['duration']:g}s)")
    return issues

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("video",type=Path)
    p.add_argument("--version",action="version",version=__version__)
    p.add_argument("--json",action="store_true",help="write versioned JSON rather than human output")
    p.add_argument("--scan",action="store_true",help="also decode video for likely black/frozen intervals")
    p.add_argument("--strict",action="store_true",help="return exit 1 for warnings too")
    p.add_argument("--allow-no-audio",action="store_true")
    for name,kind,default,helptext in [
        ("aspect",float,9/16,"target display width/height (default 0.5625)"),
        ("aspect-tolerance",float,.02,"relative tolerance around target"),
        ("min-width",int,720,"minimum display width"),
        ("min-height",int,1280,"minimum display height"),
        ("min-duration",float,1,"minimum duration, seconds"),
        ("max-duration",float,60,"maximum duration, seconds"),
        ("min-fps",float,24,"minimum metadata average fps"),
        ("silence-db",float,-45,"silence noise threshold in dB"),
        ("silence-seconds",float,1.5,"minimum silence interval"),
        ("peak-limit",float,-.1,"warn at or above sample peak dBFS"),
        ("black-seconds",float,.6,"minimum black interval"),
        ("freeze-seconds",float,1.5,"minimum freeze interval"),
        ("timeout",float,180,"timeout per FFmpeg/FFprobe process")]:
        p.add_argument("--"+name,type=kind,default=default,help=helptext)
    return p

def main(argv=None):
    p=parser(); cfg=p.parse_args(argv)
    values=(cfg.aspect,cfg.aspect_tolerance,cfg.min_width,cfg.min_height,cfg.min_duration,
            cfg.max_duration,cfg.min_fps,cfg.silence_seconds,cfg.black_seconds,cfg.freeze_seconds,cfg.timeout)
    if any(not math.isfinite(x) or x<=0 for x in values) or cfg.min_duration>cfg.max_duration:
        p.error("thresholds must be positive finite values and min duration <= max duration")
    if not all(math.isfinite(x) and x<=0 for x in (cfg.silence_db,cfg.peak_limit)):
        p.error("dB thresholds must be finite and <= 0")
    try:
        if not cfg.video.is_file(): raise MediaError("Input is not a readable regular file")
        path=cfg.video.resolve()
        m=metadata(path,cfg.timeout); scan=measure(path,m,cfg)
        issues=check(m,scan,cfg)
        status="fail" if any(x["severity"]=="fail" for x in issues) else "warn" if issues else "pass"
        result={"schema_version":SCHEMA_VERSION,"tool_version":__version__,
                "file":cfg.video.name,"status":status,"metadata":m,"analysis":scan,"issues":issues}
        exit_code=int(status=="fail" or (cfg.strict and status=="warn"))
    except (MediaError,OSError) as e:
        result={"schema_version":SCHEMA_VERSION,"tool_version":__version__,"file":cfg.video.name,
                "status":"error","error":str(e)}
        exit_code=2
    if cfg.json: print(json.dumps(result,indent=2,ensure_ascii=True,allow_nan=False))
    elif result["status"]=="error": print(f"ERROR: {result['error']}",file=sys.stderr)
    else:
        m=result["metadata"]
        print(f"ShortCheck {__version__} | {result['file']} | {result['status'].upper()}")
        print(f"{m['width']}×{m['height']} encoded · {m['display_width']}×{m['display_height']} display · {m['average_fps']} fps · {m['duration_seconds']}s")
        print(f"Video: {m['video_codec']} | Audio: {m['audio_codec'] or 'none'} | Decode scan: {'yes' if cfg.scan else 'no'}")
        for issue in result["issues"]:
            print(f"[{issue['severity'].upper()}] {issue['code']}: {issue['message']}")
    return exit_code

if __name__=="__main__":
    raise SystemExit(main())
