# Reading TouchDesigner Crash Dumps

TD hard crashes (as opposed to the silent freezes in [TD_FREEZE_INVESTIGATION.md](../../TD_FREEZE_INVESTIGATION.md)) write `TouchDesignerCrash.<build>_<n>.dmp` plus `CrashAutoSave.<project>.<n>.toe` next to the `.toe`. TD's own crash handler catches the exception, so **Windows Event Viewer has no Application Error 1000 entry** — the `.dmp` is the only record.

## Analyzing a dump without opening WinDbg

The Microsoft Store WinDbg ships a console debugger, `cdb.exe`, inside its package folder:

```powershell
$cdb = (Get-ChildItem (Get-AppxPackage *WinDbg*).InstallLocation -Recurse -Filter cdb.exe | Where-Object FullName -like '*amd64*').FullName
$sym = "srv*$env:TEMP\symcache*https://msdl.microsoft.com/download/symbols"
& $cdb -z TouchDesignerCrash.2025.33230_3.dmp -y $sym -c '.ecxr; kn 40; !analyze -v; q' > dump.txt   # fault + stack
& $cdb -z TouchDesignerCrash.2025.33230_3.dmp -c 'lmf; q' > mods.txt                                  # loaded modules
```

Useful fields in `dump.txt`: `ExceptionAddress`, `READ_ADDRESS`, `FAILURE_BUCKET_ID`, `Process Uptime`, `STACK_TEXT`.

**libTD symbol names are meaningless.** Derivative ships no public PDBs, so frames resolve to the nearest *export* (`libTD!TiXmlNode::FirstChild+0x407de5`, `NcDataStreamClient::operator=`, `NvCV_GetErrorStringFromCode`). Compare raw offsets (`SYMBOL_NAME: libTD+1252195`) across dumps of the **same build** instead, and send the `.dmp` to Derivative for a real symbolized stack.

**Diffing `lmf` across several dumps** is the fastest way to find injected third-party code: anything present in every crash but not part of Windows or `Derivative\TouchDesigner\bin` is a suspect.

## Findings on this machine (ASUS Zephyrus M16, build 2025.33230) — 2026-10-09

| Dump | Time | Process uptime | Fault | Python in stack |
|---|---|---|---|---|
| `_1` | 2026-09-24 10:55 | 33 s | read `0xFFFFFFFFFFFFFFFF` @ `libTD+1252195`, main thread | no |
| `_2` | 2026-10-09 14:29 | 1 h 12 m | read `0xFFFFFFFFFFFFFFFF` @ `libTD+1252207`, main thread (deep recursive cook chain) | no |
| `_3` | 2026-10-09 19:42 | 5 h 05 m | read `0xFFFFFFFFFFFFFFFF` @ `libTD+124c439`, main thread | yes — a Python call into a `td` object (`PyObject_MakeTpCall` → libTD) |
| `_4` | 2026-10-09 20:25 | 21 m | read `0xFFFFFFFFFFFFFFFF` @ `libTD+124c439` — **stack identical to `_3`, frame for frame** | yes — same path |

A further crash at ~19:48 left a 0-byte `CrashAutoSave.haxlib.2348.toe` and no dump (TD restarted 19:49:10).

- **Two distinct signatures, not one.** Both are access violations reading `-1` on the main thread inside libTD (suggesting a stale/sentinel pointer, not a third-party module faulting directly), but:
  - **A** (`_1`, `_2`): `libTD+125219x`, no Python on the stack; `_2` is deep inside a recursive cook chain. Predates pymunk.
  - **B** (`_3`, `_4`): `libTD+124c439`, TD invokes a Python callback (`PyInit_td_module+0x50d7c` → `PyObject_Call`), which calls a `td` method (`PyObject_MakeTpCall` → libTD) that faults. Deterministic call path; `pymunk\_chipmunk.pyd` loaded both times and the `PythonPhysics2d` comp (per-frame `onFrameEnd` → `table1.clear()`/`appendRows()` + par reads) was running. pymunk's own DLL is never the faulting module — the suspect is which TD API call the physics callback makes. Pin it down with `faulthandler` (below).
- **`_4` was launched via `scripts/td-start-clean-vulkan.cmd`** and its module list confirms OBS hook, Steam/EOS layers, Dozen and the Intel Vulkan ICD were all absent — so they are **ruled out for signature B**. Still untested for signature A.
- **Machine-specific code injected into the first three crashes** (none of it ships with TD):
  - `C:\ProgramData\obs-studio-hook\graphics-hook64.dll` — loaded via OBS's implicit Vulkan layer `VK_LAYER_OBS_HOOK`
  - Steam overlay + Steam Fossilize + Epic EOS overlay — also implicit Vulkan layers (`HKLM\SOFTWARE\Khronos\Vulkan\ImplicitLayers`)
  - `vulkan_dzn.dll` — Microsoft "D3D Mapping Layers" Vulkan-on-D3D12 driver (Store package), enumerated alongside the real GPUs
  - Intel Iris Xe Vulkan driver `igvk64.dll`, driver **31.0.101.4502 (2023)** — much older than the NVIDIA driver (32.0.15.8157)
  - `Documents\Derivative\Plugins\DDPOutputCHOP.dll` — custom C++ CHOP loaded into every TD session

### Signature B pinned down by faulthandler (2026-10-09 21:27)

TD quit with no `.dmp` (0-byte `CrashAutoSave.haxlib.2362.toe`, idle in the background), but `logs/faulthandler.log` caught it:

```
Windows fatal exception: access violation
Current thread (most recent call first):
  File "/project1/TESTING/PythonPhysics2d/PythonPhysics2d", line 124 in writeBodies   <- self.bodyDAT.appendRows(rows)
  File "/project1/TESTING/PythonPhysics2d/PythonPhysics2d", line 130 in OnFrameEnd
  File "/project1/TESTING/PythonPhysics2d/execute1", line 3 in onFrameEnd
```

**Symptom:** random hard crash, minutes to hours in, even with TD idle. **Root cause:** a native crash inside `tableDAT.appendRows()` called every frame right after `tableDAT.clear()`, on a Table DAT that a Geometry COMP is instancing from (~300 rows x 8 cols). The bug is in libTD, not in pymunk. **Fix direction:** don't rebuild an instancing table every frame. Feed per-frame instance data through a Script CHOP (numpy → channels) instead of a DAT. Report the repro to Derivative with dumps `_3`/`_4`.

### Same fault reached without Python — via `geo1` cooking (dump `_5`, 2026-10-09 21:37)

`_5` faulted at the **same address** `libTD+124c439` with the same two innermost frames as `_3`/`_4`, but reached from TD's own cook chain with **no Python frame** (`faulthandler.log`: `<no Python frame>`); the user saw TD report `geo1`. So the faulting function is reached both by the DAT writer (`appendRows`) and by the Geometry COMP reading the Table DAT for instancing. Conclusion: an instancing Table DAT rebuilt every frame is the trigger, from either side. The Warp 3D comp moved its instancing to a Script CHOP (see [.ai/skills/td-warp.md](.ai/skills/td-warp.md)); the 2D pymunk comp still uses `table1`.

### The `-1` shows up in Python's heap too (dumps `_6`, `_7`, 2026-10-09)

- `_6` (21:52): `python311` wrote `0x9` during a garbage-collection pass while an extension re-init re-imported the Warp kernel module.
- `_7` (22:19, 25 min uptime): `python311!PyObject_GetAttr` read `0xFFFFFFFFFFFFFFFF` on an object pointer. `faulthandler` showed it inside `warp.launch` → `pack_args` (from the 3D comp's `Cook`). The 2D table comp had its cooking off and was confirmed idle.

Python never stores `-1` as an object pointer, so this is **memory corruption: something overwrites memory with `0xFFFFFFFFFFFFFFFF`**, and the crash lands wherever that memory is used next (libTD's table/cook code, the GC, a Warp launch). Every dump since Sep 24 has the same `-1` read. Warp and pymunk can't be the source, since the earliest dumps predate both. The remaining third-party native code present in every crash is `DDPOutputCHOP.dll`; the next A/B is a session with it moved out of `Documents/Derivative/Plugins`. If crashes persist without it, report to Derivative with the dumps (build 2025.33230).

### Dump `_8` (2026-10-10 10:33, 5 m 45 s uptime): a third fault site, same `-1`

`libTD+e79653` read `0xFFFFFFFFFFFFFFFF` deep in a recursive libTD traversal, with no Python frame (`faulthandler`: `<no Python frame>`). pymunk was **not loaded** this session, and Warp was loaded but not on the crashing thread. There are now three distinct libTD fault addresses (`125219x`, `124c439`, `e79653`) plus two Python-heap crashes, all with the same `-1`, which fits memory corruption landing wherever it's next used rather than one buggy code path. A Warp-launch crash with no dump also happened between 22:35 and 23:05 on 10-09 (`faulthandler`: `pack_arg` ← `warp_ball_sim.step`).

`DDPOutputCHOP.dll` (third-party, Glen Wilde) is loaded in **every** dump, but **no DDP op exists in haxlib.toe**. TD loads every allowed plugin in `Documents/Derivative/Plugins` at startup, used or not, so removing it is a free A/B test.

### Dumps `_9` / `_10` (2026-10-10): identical crashes inside NVIDIA's Vulkan driver

TD reported these as "NVIDIA driver crashes". Both read `0xFFFFFFFFFFFFFFFF` at **exactly** `nvoglv64+eaf608` (NVIDIA Vulkan user-mode driver, 32.0.15.8157), called from the **same** libTD frames (`FirstChild+0x520a74` …), with no Python frame. Windows logged no TDR, nvlddmkm or LiveKernelEvent, so the GPU didn't hang: TD passed an invalid (`-1`) Vulkan object into a driver call. Same call path twice = one specific render-side Vulkan call, deterministic, not random heap damage. `DDPOutputCHOP.dll` was **absent** from both (plugin moved out), so it's ruled out.

Uptime clue: `_8`/`_9` crashed at 5 m 45 s / 5 m 23 s with the Warp 3D comp's restart-every-500-frames on (≈40 full GPU-array reallocations per 5 min); `_10` crashed after **1 h 46 m** with that restart commented out. Working theory: GPU allocation churn, or exhaustion, makes a Vulkan allocation fail and TD uses the failed handle. GPU memory was flat at ~4.9/16 GB early in a fresh session; `scripts/td-flight-recorder.ps1` now logs `gpu_mem_mb` (last CSV column) to confirm or kill this over a long run.

### Dump `_12` (2026-10-10 13:21): crashed **after** the Autosave v1.2.0 fix, so the hypothesis below is NOT the (sole) cause

26 min uptime, no save in progress, no Python frame. Fault at `libTD+124c439` again (same function as `_3`/`_4` table writes and `_5` geo1 instancing), reached from the recursive cook chain. The read address was `0x7FF8656C694E` (inside DLL address space) rather than `-1`. The deepcopy theory was never proven: unpickling a `.toe` rebuilds `tdu.Matrix` through the same `__newobj__` path and works. The `copyreg` reducers are harmless and stay, but treat everything in the next section as an unconfirmed hypothesis. Next step: bisect. Run an empty `.toe` idle for 1–2 h as a baseline. If it crashes, it's TD build/driver/machine; if not, halve haxlib-stripped until it stops.

### `MIMALLOC_DISABLE_REDIRECT=1` test: no change, and why crashes cluster in Warp (2026-10-10 15:25)

Launched via `td-start-clean-vulkan.cmd haxlib-stripped.toe` with `mi_is_redirected()` verified `False`, clean Vulkan, Warp comp cooking. TD **died silently after ~10.5 min** (flight recorder: last alive 15:25:02, gone 15:25:19; GPU 73 °C, 50 %, 4.7 GB, nothing unusual). No dump and no Application/WER event. `faulthandler`: **`code 0x80000003`** at `warp/_src/context.py:10747` in `pack_arg`, the **same line** as the 13:22 session. That line is `isinstance(arg_type, warp._src.codegen.Struct)`, pure Python. A breakpoint there means execution followed a corrupted pointer into `0xCC` inter-function padding (same family as `_13` calling `0x1`). Conclusion: the allocator swap isn't the factor, and Warp's `pack_arg` is simply the **hottest Python path in the process** (~40 launches × ~20 args × 60 fps ≈ 50k type checks/s), so it's statistically where corrupted memory gets touched first. Before Warp, crashes landed in the then-hottest paths (per-frame `appendRows`, pymunk). The crash site isn't the cause.

### Strongest lead: hardware instability, RAM or CPU (2026-10-10)

The OS crashes too, not just TD: **8 BSODs in 90 days** (`0x133` ×5 on 07-16/08-07/08-26/09-01/09-07, `0x50` PAGE_FAULT_IN_NONPAGED_AREA on 08-10, `0xEF` on 08-21, `0x3B` on 09-30) plus 19 Kernel-Power 41 unexpected shutdowns. **WHEA-Logger id=3 hardware events coincide to the minute with three BSODs** (08-26 04:23, 09-01 19:23, 09-07 05:04); `_assets/TD_CRASHES.md` records them as "Processor Generic Error Section". RAM: 2 × 48 GB Crucial DDR5 SO-DIMM `CT48G56C46S5.M16B1` (rated 5600, configured 5200), **not on ASUS's QVL** for the GU604VY, never memory-tested. CPU: i9-13900H with a documented thermal-throttling history. Marginal RAM/CPU explains every software symptom here: random fault addresses (`-1`, `0x1`, DLL addresses), crashes in whatever code is running (libTD, python311, nvoglv64, warp), worse under heavy native/GPU load, machine-specific, and not fixed by any software change. It also explains Windows' own BSODs, which no TD-side cause can. **Tests:** MemTest86 from USB (4+ passes, overnight), run on one 48 GB stick at a time, lower memory speed (JEDEC 4800), keep thermals in check (`_assets/TD_CRASHES.md` §1).

### Dumps `_13`/`_14` and a Warp-only stress test (2026-10-10)

- Today, with the project stripped down to little more than `PythonPhysics3d` (Warp), crashes kept coming: the 13:22 session died with **`0x80000003`** (the heap manager *detecting* corruption) inside `warp.launch` → `pack_arg`; `_13` (2 min uptime) was an NX fault: libTD called a function pointer at **`0x1`**; `_14` (21 min) was `PyObject_GetAttr` reading `-1` inside `warp.launch` → `pack_arg`, identical to `_7`.
- **Warp sim alone, outside TD, is clean:** `tmp/stress_warp_sim.py` ran 30 min (292,898 frames: 3,019 live resizes, 585 random-count restarts, 1,865 spawns, 1,388 splashes, 195 full teardown/rebuilds, turbulence + obstacles) under `PYTHONMALLOC=debug -X dev` with `wp.config.verify_cuda = True`, with no crash, no NaN and no allocator complaints. So the sim and Warp don't corrupt memory on their own; the crashes need TD's process environment. Caveat: the debug allocator guards Python allocations, not native heaps inside `warp.dll`.
- TD-process factors that differ from the standalone run: TD's global allocator swap (`mimalloc-redirect.dll`), **duplicate CUDA runtimes** (`cudart64_12.dll`/`cublas64_12.dll` in both TD `bin` and `.venv/.../nvidia/*`, both loaded in `_3`), CUDA (Warp/ONNX) alongside TD's Vulkan on one Optimus GPU, and TD's own numpy bridges (`copyNumpyArray` every frame). numpy matches (2.1.2 in both TD and `.venv`), so that's not an ABI mismatch.
- **Practical fix direction:** run heavy native work (Warp, ONNX/TensorRT) in a separate Python process and stream results to TD (Shared Mem In CHOP/TOP, Spout, sockets), so those DLLs never load into TD. Debug options: `MIMALLOC_DISABLE_REDIRECT=1` (A/B, and needed for PageHeap), `gflags /p /enable TouchDesigner.exe /full` to crash at the corrupting write.

### Hypothesis (unconfirmed, see `_12`): `project.save()` deep-copying C++-backed `tdu` types (Autosave v1.2.0, 2026-10-10)

- **Symptom:** random hard crashes (libTD, `python311` GC, `nvoglv64` reading `0xFFFFFFFFFFFFFFFF`), often ~5 min after launch, while idle, and in projects without Warp/pymunk.
- **Suspected cause:** `project.save()` (manual Ctrl+S or the Autosave component's 5-min timer) runs `/sys/pickleUtils.prePickle`, which `copy.deepcopy`s **every op's storage dict**. The palette `cameraViewport` (`/sys/TDTox/cameraViewport`, `CameraExt`) stores a `tdu.Matrix` (`CameraTransform`) and `tdu.Vector`s (inside `CameraExtStored`). `tdu` math types define no `__deepcopy__`/`__reduce__`, so deepcopy used the generic `copyreg.__newobj__` fallback: `__new__` with **no initializer**, then a state-dict update, producing half-built C++ objects. A storage scan of all 206 ops found these as the *only* non-plain values. A 5-min autosave interval matches the 5 m 23 s / 5 m 45 s crashes.
- **Fix (in `tox/haxlib/app/Autosave.tox`, module level):** `copyreg.pickle(tdu.<Type>, reducer)` for `Matrix`/`Vector`/`Position`/`Quaternion`/`Color`, rebuilding through the real constructors (`tdu.Matrix(list(m.vals))`, `tdu.Vector(x, y, z)`, `tdu.Quaternion([x, y, z, w])`, `tdu.Color(r, g, b, a)`). This is process-wide, so it covers manual saves too. In TD 2025.33230 the `tdu.X` names are the classes themselves, so these reductions pickle by reference (verified: deepcopy and pickle round-trips are value-equal for all five; 100 storage deepcopies + `gc.collect()` clean).
- **Also added:** `AuditStorage()` runs on `onProjectPreSave` and warns in the Textport, naming op/key, about any storage value deepcopy can't copy safely. It looks inside TDStoreTools wrappers, whose module name in TD is a path (`/sys/local/modules/TDStoreTools`), and caught a deliberate `object()` probe. Plus a save-pending guard, `try/except/finally` around `project.save()`, honest logging, a named startup guard and a bounded `AutosavedFiles`.
- **Confirmation still pending:** long sessions with no crash. If one happens, check `logs/faulthandler.log` for whether a save was in progress.

### Prime suspect: the project's Autosave component deep-copying live objects (dump `_11`, 2026-10-10 12:39)

`faulthandler` caught the crash **inside `/project1/Autosave/autosave` → `SaveDelayed` (line 33, scheduled via a `run()` lambda on line 30) → `/sys/pickleUtils.prePickle` (line 7) → 21 nested `copy.deepcopy` / `_deepcopy_dict` / `_reconstruct` frames → "Garbage-collecting" → access violation.** Not a driver crash this time.

Why it fits everything: `copy.deepcopy` falls back to `__reduce_ex__` + `_reconstruct` for objects it doesn't know, which, for C-extension / native-handle wrappers (Warp arrays and HashGrid, pymunk/cffi objects, ONNX sessions, ctypes structs), builds new Python objects around C state that was never properly initialized or that shares the original's raw pointers. A garbage-collection pass that walks such an object crashes (this dump, and `_6`), and double-freed native pointers corrupt memory that later crashes elsewhere (the `0xFFFFFFFFFFFFFFFF` reads in libTD and `nvoglv64`). A periodic autosave explains the regular ~5 min crashes (`_8`, `_9`), crashing while idle (`_10`, `_4`, 21:27), and crashes before Warp/pymunk existed (`_1`, `_2`: whatever else was in the copied data then). Component: `tox/haxlib/app/Autosave.tox` (code embedded in the .tox). **Test:** disable/remove the Autosave component and run idle well past its interval. **Fix:** never deep-copy live objects. Save only plain data (filter storage to JSON-safe types) or call `project.save()` without `prePickle` on arbitrary storage.

The screensaver lead below was ruled out: the user has no screensaver enabled. The registry still shows `ScreenSaveActive=1` / `1800 s`, but that didn't match the crash.

### Lead: the screensaver (2026-10-10)

The `_10` session crashed after ~30 min with **no input at all**, the Warp restart disabled and no slider changes, so no GPU reallocation was happening. That weakens the allocation-churn theory for this crash. This machine has the **screensaver on with `ScreenSaveTimeOut = 1800` (30 min)**, the blank `scrnsave.scr` (`HKCU\Control Panel\Desktop`). Display-off is 60 min on AC (Turbo plan), sleep 2 h. A fullscreen screensaver covering TD's window changes its Vulkan presentation surface; a mishandled swapchain rebuild would pass an invalid handle into the driver, which fits `_9`/`_10` (TD → `nvoglv64` reading `-1`, no TDR logged). The earlier "idle in the background, just died" crashes (`_4` at 20:25, the no-dump 21:27) fit the same idle pattern. **Repro test:** set the screensaver timeout to 60 s and leave TD running; a crash when it starts confirms it. **Fix:** disable the screensaver (and consider display-off "Never" on AC) on show/dev machines.

## A/B test

[scripts/td-start-clean-vulkan.cmd](../../scripts/td-start-clean-vulkan.cmd) `[project.toe]` (default `haxlib.toe`) launches TD with each implicit layer's own `disable_environment` var set, `VK_LOADER_DRIVERS_SELECT=*nv-vk64*` (NVIDIA ICD only), and, since 2026-10-10, `MIMALLOC_DISABLE_REDIRECT=1`, which stops TD's `mimalloc-redirect.dll` from swapping the process allocator. Verify inside TD with `ctypes.CDLL('mimalloc.dll').mi_is_redirected()` (expect 0). **Don't use `VK_LOADER_LAYERS_DISABLE=~implicit~`** — it also disables NVIDIA's implicit layers, which on an Optimus laptop can land TD on the iGPU.

Verify the launch actually dropped the hooks:

```powershell
(Get-Process TouchDesigner).Modules.ModuleName | Where-Object { $_ -match 'graphics-hook|igvk|dzn|Steam|EOS' }   # expect nothing
```

To test the DDP plugin, temporarily move `DDPOutputCHOP.dll` out of `Documents\Derivative\Plugins`.

## Getting the Python stack for Python-triggered crashes

Dumps show only that *some* Python call crashed libTD. `faulthandler` installs a vectored exception handler that runs before TD's crash handler and writes the Python traceback of every thread:

```python
import faulthandler
faulthandler.enable(file=open(project.folder + '/logs/faulthandler.log', 'a'), all_threads=True)
```

Keep the file object referenced (e.g. on an extension or in `op.App` storage) so it isn't garbage-collected.
