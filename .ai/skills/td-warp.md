---
name: td-warp
description: Running NVIDIA Warp GPU simulations inside TouchDesigner — where kernels must live, driving instancing from a Script CHOP, timing, and the PythonPhysics3d ball-pit example. Use when writing Warp kernels, GPU particle/physics sims, or feeding per-frame numpy data to instancing.
---

# NVIDIA Warp in TouchDesigner

Warp 1.18 is installed in the project `.venv` and initializes fine inside TD (CUDA on the RTX 4090; `wp.is_cuda_available()` is `True`).

## Rules

- **Kernels go in a real `.py` file, never in a DAT.** Warp generates CUDA from each kernel's Python source via `inspect`, which can't read DAT-backed modules. Put kernels in `python/scripts/` (on TD's `sys.path`) and import by bare name from the extension.
- **Kernels are module-level functions**, not methods. `@wp.kernel` on a method (`self`) doesn't work.
- **Reload the kernel module explicitly, with a pulse, not on every extension init.** The PythonPhysics3d **Reload Sim Module** pulse calls `ReloadSim()`: `sim.release()` → `importlib.reload(warp_ball_sim)` → new `WarpBallSim` → `ApplyPhysicsPars()` → `Restart()`. Freeing GPU state *before* the reload keeps old device objects out of the garbage-collection pass the import triggers. A failed reload (e.g. a syntax error) prints and rebuilds from what loaded, and `Cook()` returns early while `self.sim is None`. Verified live 2026-10-09: loaded the obstacle kernels into a running TD without a restart. History: reload was briefly removed after crash `_6` (GC crash mid-reload), but crash `_7` hit the same `-1` corruption with no reload involved, so the reload was where existing corruption surfaced, not the cause (see [docs/learnings/td-crash-dumps.md](docs/learnings/td-crash-dumps.md)). Warp caches compiled kernels by source hash in `%LOCALAPPDATA%/NVIDIA/warp/Cache/<version>`: the first compile takes ~1.3 s (TD stalls for that frame), later loads ~1 ms.
- **Free GPU state in `onDestroyTD`**, which TD calls on the old extension when extensions re-initialize. Call `sim.release()` (synchronizes, then drops every `wp.array`/`HashGrid`) and set `self.sim = None`, so device memory is freed at a known point rather than during a garbage-collection pass.
- **Test kernels outside TD first:** `.venv/Scripts/python.exe` with `sys.path.insert(0, 'D:/workspace/haxlib/python/scripts')`. It shares the kernel cache with TD and turns compile errors into fast iterations instead of TD restarts.
- **`array.numpy()` synchronizes** (waits for the GPU). Do all per-frame GPU work first, then copy back once.

## Output: Script CHOP, not a Table DAT

Per-frame instance data goes through a Script CHOP. **Don't** `clear()` + `appendRows()` an instancing Table DAT every frame: it's slow (every value turned into text and parsed back) and it reproducibly crashed TD in `libTD` — see [docs/learnings/td-crash-dumps.md](docs/learnings/td-crash-dumps.md).

```python
# warp_out_callbacks (Script CHOP callbacks DAT)
def onCook(scriptOp):
	parent().Cook(scriptOp)
	return

def onGetCookLevel(scriptOp):
	return CookLevel.ALWAYS  # cook every frame: the sim steps inside onCook
```

```python
# extension
def Cook(self, scriptOp):
	self.sim.step(...)
	data = self.sim.output(...)  # float32 (numChannels, numBalls), one row per channel
	scriptOp.clear()
	scriptOp.numSamples = max(self.sim.count, 1)
	for name, row in zip(('x', 'y', 'z', 'scale', 'r', 'g', 'b'), data):
		scriptOp.appendChan(name).copyNumpyArray(row)  # row must be float32, length numSamples
```

**Guard the callbacks.** A Script CHOP cooks every frame, including while its extension is still (re)initializing (project load, extension DAT edit, Reload Sim). Calling `parent().Cook()` then raises ("Cannot use an extension during its initialization"), and the CHOP flashes a red error that clears on the next cook. PythonPhysics3d's `warp_out_callbacks`, `obstacles_out_callbacks` and `parexec_physics` all: return early unless `parent().extensionsReady`, wrap the call in `try/except`, and report each **distinct** error once (full traceback to the Textport and `logs/physics3d_errors.log`). Transient errors leave a trace without turning nodes red.

Point the Geometry COMP's `instanceop` at the Script CHOP; `instancetx`/`instancesx`/`instancer`... take the channel names. `Channel.name` is read-only, so name the channels with `appendChan(name)`; `copyNumpyArray(arr2d, baseName=...)` only gives `base1, base2...`.

## Variant: instancing through POPs (`/project1/PythonPhysics3d1`)

`warp_out` (CHOP) → **`sim_to_pop`** (CHOP to POP) → *your POP processing* → **`sim_pop`** (Null POP) → `geo1` with `instanceop = sim_pop`. Verified live in TD 2025.33230: point values match the CHOP exactly, and the Geometry COMP accepts a POP as Default Instance OP (the Geometry COMP doc page doesn't mention POPs yet).

- CHOP to POP: `chanssel = 'spec'`, `surftype = 'points'`, three attribute blocks via `par.attr.sequence`: `x y z` → `name='p'`, `r g b` → `name='color'` (+ `defaultval3 = 1` for alpha; the "more attribute values than channels" warning is expected), `scale` → `name='custom'`, `customname='pscale'`. **Built-in names in the block menu are lowercase** (`p`, `color`, `pointscale`, `n`, `tex`); `'Color'` is silently rejected.
- Geometry instance menus then list `P(0) P(1) P(2) Color(0..3) pscale`; set `instancetx/ty/tz = 'P(0..2)'`, `instancesx/sy/sz = 'pscale'`, `instancer/g/b = 'Color(0..2)'`.
- **Palette colours (random, persistent per ball):** the sim outputs an 8th channel `hue` (each ball's random 0–1 value, preserved through resizes/spawns); `sim_to_pop` block 4 maps it to a custom `hue` attribute; **`palette_lookup`** (Lookup Texture POP) sits between `sim_to_pop` and `sim_pop` with `top = palette_ramp`, `lookupindexattr0` (U) and `lookupindexattr1` (V) = `hue`, `outputattrscope = 'Color'`. `palette_ramp` is a Ramp TOP, horizontal, **256 × 1** (it's a lookup table), keys in its auto-created `palette_ramp_keys` table (`pos r g b a`). Verified: looked-up `Color` matches the ramp pixel at each ball's `hue` (±0.002). Bypass `palette_lookup` to fall back to the sim's own Color Mode. Use **Lookup Texture POP** for TOPs; **Lookup Attribute POP** looks up into a second *POP* (e.g. a Curve POP), not a TOP. Lookup Texture's U/V/W parameters are `lookupindexattr0/1/2` and default to `P(0)`/`P(1)`. A new Ramp TOP auto-creates `<name>_keys`; destroying the ramp leaves that DAT behind.
- Wiring gotchas: on a freshly created POP, `inputConnectors` can be empty, so connect from the source (`src.outputConnectors[0].connect(dst)`); **POP to CHOP takes its POP as a parameter** (`par.pop`), not a wire. Read POP values back via POP to CHOP (channels `P_0`, `Color_1`, …); `pop.point(i)` needs an attribute name plus element index.

## Example: `/project1/TESTING/PythonPhysics3d`

- `python/scripts/warp_ball_sim.py` — `WarpBallSim`: sphere-sphere contacts via `wp.HashGrid` (rebuilt each substep, cell = 2 × max radius), spring-dashpot contacts with damping derived from the coefficient of restitution, Coulomb-capped friction, floor + 4 walls (open top), semi-implicit Euler over N substeps. HSV instance colors are computed in a kernel so the frame needs one host copy.
- Extension DAT `PythonPhysics3d` (class name kept for `ext0object`): caches the Physics page in `ApplyPhysicsPars()`, steps in `Cook()`. `execute1` is deactivated; `PythonPhysics3d_pymunk` holds the previous pymunk version.
- **Every Physics-page par the extension caches must be listed in `parexec_physics`'s `pars`**, or changes are silently ignored. That's how Color Mode and Radius first appeared broken. `Ballcount` and `Boxsize` also `Restart()`, because shrinking walls through existing balls would launch them.
- **Spawn Shape** (`Spawnshape` menu → `SPAWN_SHAPES` → one `spawn<Name>(count, spacing, half)` method each): `grid` (box-filling layers from y=400), `sphere` (solid lattice ball with its lowest ball just above y=0; stretched into an ellipsoid when a sphere wouldn't fit inside the box), `planes` (box-filling sheets 4 × spacing apart), `tower` (an n × n column standing on the floor, about 12 layers tall; at high counts it widens to the full box). To add a shape: write one method returning `(count, 3)` positions inside `±half` on lattice spacing `2 × r_max + 5`, then add it to `SPAWN_SHAPES` and the menu. Every shape was checked for zero overlap and wall/floor clearance from 50 to 15,000 balls.
- **Rotating obstacles** (`Obstacles` toggle, `Obstaclespeed` deg/s): kinematic oriented boxes in the force kernel (`obstacle_force`: sphere vs. OBB in box-local space, contact relative velocity uses the box surface velocity `ω × r`, so balls get swept, not just pushed). Angles come from `phase + speed × sim.time`, computed in the kernel, so nothing is uploaded per substep. `set_obstacles()` keeps angles continuous when speeds change. `updateObstacles()` lays out two counter-rotating z-axis paddles with every gap (tip to wall, floor or other tip) at 2.5 × max radius: smaller gaps pinch balls and force them through the floor (measured 7.8 px). Rendered by `obstacles_out` (Script CHOP: `tx ty tz rz sx sy sz`) → `geo_obstacles` instancing the unit `obstacle_box` with `phong_obstacles`. A fast ball (~1,250 px/s) hitting the floor transiently sinks ~5 px with `CONTACT_STIFFNESS = 5e4`; that's inherent to soft contacts, not a leak.
- **Obstacle layout (current)**: two counter-rotating z-axis paddles, one in the **front half and one in the back half** of the box, both centred in x. Faces moving parallel to each other can't pinch, so arms reach to 2.1 × max radius from the side walls: `arm = Obstaclelength × (half − 2.1 r_max)`, ~4× the old side-by-side layout, which capped arms at a quarter of the box to keep tips apart. Center y = floor + arm + `TIP_FLOOR_MIN` (10 px) + `Obstacleheight`, so at Height 0 the tips skim the floor. Balls squeezed under a tip are handled by `MAX_SPEED` (4000 px/s) clamping in `integrate`. Stress-tested (2,000 balls, 10 s, full-length arms 10 px off the floor at 90–360°/s): 0 tunneled, 0 escaped, transient floor overlap 11–20 px, speed cap engaged only at 360°/s.
- **Waves, turbulence, splash**:
  - *Wave maker*: **removed 2026-10-09** (user didn't like a moving wall). It was a sine-driven left-wall piston with its velocity in the wall contact. If waves come back, consider driving them by sloshing gravity instead, which keeps the walls still.
  - *Turbulence*: `mi * strength * wp.curlnoise(wp.rand_init(seed), vec4(x * freq, t * speed))`. Curl noise is divergence-free, so it stirs without clumping; the 4th dimension animates it (`wp.curlnoise` accepts `vec4`). Strength 1500 lifts a settled pile ~500 px; start around 300–800.
  - *Splash*: `splash` kernel adds a radial velocity kick with quadratic falloff. `Splash(x, z)` centers it 0.25 × radius under the local pile surface. 1500 px/s barely registers in a dense pile (contacts absorb it); 3000 px/s / 250 px gives a clear crown (+~320 px).
  - Bigger kernel: first compile ~4.3 s (TD stalls once on Reload Sim Module).
- **Drawn room**: `CookObstacles` also emits the floor and back, left and right walls (front open) as extra `geo_obstacles` instances with per-instance `r g b` (walls light, paddles grey). Physics walls are planes in the kernel; these boxes are only visuals sized to match.
- **Shadows** (`light1`, a soft2d cone light): (1) `shadowcasters` must list the geometry COMPs. `par.shadowcasters.eval()` returns `None` for a multi-OP list even when `.val` is set correctly, so check `.val`. (2) Aim with `lookat` → `light_target` (null COMP at the pile), not hand-computed rx/ry: a mis-aimed cone contributed exactly 0 pixels. (3) Shadows only remove the key light's share, so with `environment1` supplying ~90% they changed 485 pixels; light dimmer 1.6 + environment 0.45 → 76k pixels. Verify render changes by diffing forced `/snapshot` PNGs across separate frames (sim frozen with Time Scale 0); `TOP.numpyArray()` inside one `/run` doesn't re-render after a par change.
- **Radius changes resize live** (`resizeBalls`): each ball keeps its relative position in the Min/Max range and is re-uploaded via `sim.reset(...)` with velocities and hues preserved.
- Sim units are pixels (square box `Boxsize` wide, default 700, floor at −500), scaled by `WORLD_SCALE = 1/320` on output, so the Physics page values mean the same thing as in the 2D pymunk comp. **Substeps** (the old `Iterations` par) default to 20. `CONTACT_STIFFNESS = 5e4` keeps overlap under ~0.5 px. Raising stiffness or Time Scale needs more substeps, or contacts explode.
- Measured: 300 balls × 20 substeps ≈ 2.7 ms in a direct timing (≈1.2–1.6 ms of kernel launches + ≈1–1.5 ms of GPU work), and `warp_out` cooks in a steady 3.2–4.4 ms. At this size it's dominated by Python launch overhead (2 launches + 1 grid build per substep). Capturing the substep loop in a CUDA graph (`wp.ScopedCapture`) is the next optimization if it matters.
