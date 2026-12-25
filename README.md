# Dyson sphere, 20-second film (Blender 5.3.1, Cycles)

10 shots x 2 s, 24 fps, 480 frames, 1920x1080 by default. All geometry, materials and sky are procedural, so there are no texture files.

| Shot | Frames | Camera |
|---|---|---|
| 1 Establish | 1-48 | slow push-in with orbit, fade in |
| 2 North hub | 49-96 | crane down around the hub |
| 3 Equator ring | 97-144 | lateral dolly |
| 4 Gear | 145-192 | zoom in |
| 5 Hero wide | 193-240 | orbit |
| 6 Truss tower | 241-288 | dolly toward the star |
| 7 Array and crane | 289-336 | pan revealing the star |
| 8 Lattice | 337-384 | arc through the rings |
| 9 Great gear | 385-432 | slow zoom |
| 10 Fleet | 433-480 | pull back, fade out |

## Kaggle
1. Create a dataset and upload `dyson_sphere_project.zip` (your Blender tarball is optional).
2. Create a notebook with **File > Import Notebook** and choose `kaggle_render.ipynb`.
3. Add the dataset as input. Set **Accelerator: GPU T4 x2** and **Internet: On** (needed for system libraries).
4. Run down to the benchmark cell and check the time estimate.
5. For the full render use **Save Version > Save & Run All**.

If it doesn't finish, attach that run's output as an input and run again. Finished frames are skipped.

## GitHub Actions
1. Unzip into the root of a repository, including the hidden `.github` folder. If your upload skips it, use **Add file > Create new file**, name it `.github/workflows/render.yml` and paste the contents.
2. **Actions > Render Dyson sphere > Run workflow**. Defaults: 1280 wide, 32 samples, 20 parallel jobs.
3. Download the `dyson_sphere_video` artifact when it finishes.

GitHub's standard runners have no GPU. A public repository is free to run; a private one uses your Actions minutes.
If some jobs hit the time limit, run again with the old run's ID in `resume_run_id`.

## Your own computer
    blender -b --factory-startup dyson_sphere.blend -P render.py -- --out frames
    python encode.py --frames frames

Options for `render.py`: `--width 1280`, `--samples 32`, `--start 193 --end 240` (one shot), `--frames 216` (one still), `--no-motion-blur`.
`encode.py --letterbox` adds 2.39:1 cinema bars.

## Look (version 2)
- Star: swirl vortices, granulation, sunspots, hot spots, looping prominences and a camera-facing flame corona.
- God rays: a thin volumetric haze with its own light, plus compositor sun beams taken from the visible star only.
- Ambient occlusion in the metal shaders; colour grade and vignette in the compositor; Standard view transform.

To change strength in `build_scene.py`: haze is `vol.inputs['Density']`, sun beams is the `0.75` next to `beams.outputs['Glare']`, then rebuild.
Don't resume from frames rendered with version 1, or the two looks will be mixed.

## Editing
Open `dyson_sphere.blend` in Blender 5.3. Each shot has its own camera, bound by a timeline marker.
To rebuild from code (camera moves are in the `SHOTS` table in `build_scene.py`):

    blender -b --factory-startup -P build_scene.py -- --out dyson_sphere.blend

## Tested and not tested
Tested: building, CPU rendering, resuming (all with Blender 5.3.1 on Linux).
Not tested: GPU rendering, the Kaggle notebook on Kaggle, the workflow on GitHub.
One 1280x720 frame at 16 samples took 196 s on a single CPU core.
