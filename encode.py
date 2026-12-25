"""Join frames/frame_####.png into an H.264 MP4 (24 fps).

    python encode.py --frames frames --out dyson_sphere.mp4 [--letterbox]
"""
import argparse, os, shutil, subprocess, sys

ap = argparse.ArgumentParser()
ap.add_argument("--frames", default="frames")
ap.add_argument("--out", default="dyson_sphere.mp4")
ap.add_argument("--total", type=int, default=480)
ap.add_argument("--letterbox", action="store_true", help="2.39:1 cinema bars")
args = ap.parse_args()

missing = [f for f in range(1, args.total + 1)
           if not os.path.exists(os.path.join(args.frames, f"frame_{f:04d}.png"))]
if missing:
    sys.exit(f"{len(missing)} frames missing (first: {missing[:10]}). Render them, then encode.")

ffmpeg = shutil.which("ffmpeg")
if not ffmpeg:
    try:
        import imageio_ffmpeg
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "imageio-ffmpeg"])
        import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

cmd = [ffmpeg, "-y", "-framerate", "24", "-start_number", "1", "-i", os.path.join(args.frames, "frame_%04d.png")]
if args.letterbox:
    bar = "(ih-iw/2.39)/2"
    cmd += ["-vf", f"drawbox=x=0:y=0:w=iw:h={bar}:c=black:t=fill,drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:c=black:t=fill"]
cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out]
subprocess.check_call(cmd)
print("Wrote", args.out)
