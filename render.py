"""Render frames headlessly, on GPU if there is one, skipping finished frames.

    blender -b --factory-startup dyson_sphere.blend -P render.py -- [options]
"""
import argparse, os, sys, time
import bpy

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="frames")
ap.add_argument("--width", type=int, default=1920, help="height is 16:9")
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--start", type=int, default=1)
ap.add_argument("--end", type=int, default=480)
ap.add_argument("--part", type=int, default=0, help="render every Nth frame, starting at this offset")
ap.add_argument("--parts", type=int, default=1)
ap.add_argument("--frames", default="", help="explicit list, e.g. 24,216,312")
ap.add_argument("--max-hours", type=float, default=0, help="stop cleanly before this limit (0 = none)")
ap.add_argument("--require-gpu", action="store_true")
ap.add_argument("--no-motion-blur", action="store_true")
ap.add_argument("--overwrite", action="store_true")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

scene = bpy.context.scene


def use_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.refresh_devices()
        found = [d for d in prefs.devices if d.type == backend]
        if found:
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            print("GPU:", backend, [d.name for d in found], flush=True)
            return True
    return False


if not use_gpu():
    if args.require_gpu:
        print("ERROR: no usable GPU. On Kaggle set Accelerator to 'GPU T4 x2' (needs driver 580+).")
        sys.exit(2)
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    print("Rendering on CPU", flush=True)

r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = args.width, args.width * 9 // 16, 100
r.compositor_device = "CPU"
r.use_persistent_data = True
if args.no_motion_blur:
    r.use_motion_blur = False
scene.cycles.samples = args.samples

out = os.path.abspath(args.out)
os.makedirs(out, exist_ok=True)

if args.frames:
    todo = [int(f) for f in args.frames.split(",")]
else:
    todo = [f for f in range(args.start, args.end + 1) if (f - args.start) % args.parts == args.part]
path = lambda f: os.path.join(out, f"frame_{f:04d}.png")
if not args.overwrite:
    todo = [f for f in todo if not os.path.exists(path(f))]
print(f"{len(todo)} frames to render", flush=True)

markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
began, longest, done = time.time(), 0.0, 0
for f in todo:
    if args.max_hours and time.time() - began + longest * 1.3 > args.max_hours * 3600:
        print(f"Stopping at the time limit; {len(todo) - done} frames left. Run again to resume.")
        break
    scene.frame_set(f)
    scene.camera = [m for m in markers if m.frame <= f][-1].camera
    tmp = os.path.join(out, f"_part{args.part}_{f:04d}.png")
    r.filepath = tmp
    t = time.time()
    bpy.ops.render.render(write_still=True)
    os.replace(tmp, path(f))  # never leaves a half-written frame behind
    took = time.time() - t
    done += 1
    if done > 1:
        longest = max(longest, took)
    eta = (len(todo) - done) * took / 3600
    print(f"FRAME {f} done in {took:.1f}s ({done}/{len(todo)}, about {eta:.2f} h left)", flush=True)
