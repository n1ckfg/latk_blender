# Architecture

This document describes the architecture of **latk_blender**, the Lightning Artist Toolkit add-on for Blender. It reflects the `master` branch targeting Blender 5.0+ (tested on Blender LTS 5.2; older branches support 4.2 and 3.6).

## 1. Overview

**latk_blender** (`bl_info`: version `(0, 0, 5)`, `blender`: `(5, 0, 0)`, GPL-3.0, authored by Nick Fox-Gieg) extends Blender Grease Pencil (GPv3) with three primary capabilities:

1. **Interchange I/O**: Reads and writes Latk animation files (`.latk` and `.json`), reads Google Tilt Brush files (`.tilt`), reads/writes ASC point clouds (`.asc`/`.xyz`), and includes preference-gated importers and exporters for additional 2D, 3D, VR, and compositing formats.
2. **Meshing, Materials & Animation Utilities**: Converts Grease Pencil strokes into 3D curves or baked/remeshed meshes with consolidated materials and vertex colors, alongside timeline, layer, pressure, and modifier helpers.
3. **ML-Assisted Stroke Generation**: Generates 3D Grease Pencil strokes from either 2D rendered frames (via Informative Drawings or Pix2Pix on PyTorch/ONNX Runtime, skeleton tracing, and camera raycasting) or 3D mesh/voxel data (via Vox2Vox 3D U-Net on PyTorch, optional eigenvalue edge extraction, and point-chaining or Growing Neural Gas).

## 2. High-Level Architecture & Module Dependencies

The add-on follows a flat package layout where Blender UI/operators in `__init__.py` orchestrate domain modules (`latk_*.py`), a pure-Python core data package (`latk/`), and an optional ML subsystem (`latk_ml.py` and vendored third-party libraries).

```mermaid
flowchart TD
    subgraph Entry["Add-on Entry & UI (__init__.py)"]
        Prefs["LightningArtistToolkitPreferences"]
        Props["LatkProperties (Scene.latk_settings)"]
        Panel["LatkProperties_Panel (3D View > Latk)"]
        IOOps["Import / Export Operators"]
        ToolOps["Meshing, Shortcut & ML Operators"]
    end

    subgraph Core["Pure-Python Data Layer (latk/)"]
        LatkMain["latk_main.py (Latk, Layer, Frame, Stroke, Point)"]
        LatkTilt["latk_tilt.py (Tilt Brush .tilt / JSON)"]
        LatkRdp["latk_rdp.py (RDP simplification)"]
        LatkKm["latk_kmeans.py (KMeans clustering)"]
        LatkZip["latk_zip.py (InMemoryZip)"]
    end

    subgraph Blender["Blender GPv3 & Geometry Layer"]
        Tools["latk_tools.py (GPv3, timeline, palette helpers)"]
        Draw["latk_draw.py (stroke primitives, write-on)"]
        Mtl["latk_mtl.py (shaders, UVs, color helpers)"]
        Mesh["latk_mesh.py (gpMesh, color_attributes, render)"]
        RW["latk_rw.py (fromGpToLatk, fromLatkToGp, formats)"]
        Svg["latk_svg.py (SVG-to-curve-to-GP importer)"]
        Binvox["latk_binvox.py (binvox_rw copy)"]
    end

    subgraph ML["Optional ML Layer (try/except guarded)"]
        LatkML["latk_ml.py (003 & 004 pipelines)"]
        PT["latk_pytorch.py (PyTorch wrappers)"]
        ONNX["latk_onnx.py (ONNX Runtime wrappers)"]
        Vendor["Vendored libs: informative_drawings/, pix2pix/, vox2vox/, growing_neural_gas/, skeleton_tracing/"]
    end

    Prefs --> Panel
    Props --> Panel
    IOOps --> RW
    IOOps --> Svg
    ToolOps --> Mesh
    ToolOps --> Tools
    ToolOps --> Mtl
    ToolOps --> LatkML

    LatkMain --> LatkTilt
    LatkMain --> LatkRdp
    LatkMain --> LatkKm
    LatkMain --> LatkZip

    Tools --> Core
    Draw --> Tools
    Mtl --> Tools
    Mesh --> Tools
    Mesh --> Draw
    Mesh --> Mtl
    Mesh --> RW
    Mesh --> Binvox
    RW --> Core
    RW --> Mesh
    RW --> Mtl
    RW --> Tools
    RW --> Draw
    RW --> Svg
    Svg --> Core
    Svg --> Tools
    Svg --> RW

    LatkML --> Blender
    LatkML --> PT
    LatkML --> ONNX
    LatkML --> Vendor
    PT --> Vendor
```

### Import Conventions

- **Flat star imports**: Most root modules import sibling modules via `from . latk_* import *`, so `__init__.py` re-exports their functions into the `latk_blender` package namespace.
- **Package-name imports in operators**: File import/export operator `execute()` methods call `import latk_blender as la` and invoke functions directly on `la` (for example, `la.readBrushStrokes(**keywords)`).
- **Optional ML isolation**: `__init__.py` wraps `from . import latk_ml` in a `try/except` block (printing a traceback on failure) so core I/O and meshing remain usable when ML dependencies such as `torch`, `onnxruntime`, `cv2`, `skeletor`, `trimesh`, or `pyntcloud` are not installed.
- **Binvox split**: `__init__.py` comments out `latk_binvox.py`, while `latk_mesh.py` imports `from . latk_binvox import *` and `latk_ml.py` uses `from . vox2vox import binvox_rw`.

## 3. Repository Layout

| Path | Category | Responsibility |
| --- | --- | --- |
| `__init__.py` | Add-on entry | `bl_info`, preferences, `LatkProperties`, sidebar panel, import/export & action operators, `register()`/`unregister()`. |
| `latk_tools.py` | GPv3 / scene utilities | Grease Pencil v3 object/layer/frame/stroke accessors, palette & color matching, layer splitting, timeline scoping, visibility keyframing, thickness baking, coordinate/distance helpers. |
| `latk_draw.py` | Drawing | `drawCoords`, `createPoint`, stroke construction/deletion, `writeOnStrokes`/`distributeStrokes`, geometric stroke primitives (`makeLine`, `makeGrid`, `makeCube`, `makeSquare`, `makeCircle`, `makeSphere`, `makeStarBurst`, `makeTriangle`, `makePyramid`), `smoothStroke`/`splitStroke`/`refine`. |
| `latk_mtl.py` | Materials & UVs | Material creation/cleanup/consolidation, `setMtlBaseColor()` (syncs `diffuse_color` and Principled BSDF), shader switching, legacy `vertex_colors` helpers, `linearrgb_to_srgb()`, UV image pixel caching/sampling. |
| `latk_mesh.py` | Geometry & render | `gpMesh()` and `assembleMesh()`, `makeCurve()`, remesh/modifier wrappers, `getVertices()`/`getVertexColors()` (`mesh.color_attributes`), binvox/H5 temp I/O, `renderFrame()`, Blender 5.0+ `setupDepthPass()`/`restoreDepthPass()`, model selectors (`loadModel003`, `loadModel004`, `modelSelector003`, `modelSelector004`), and `doInference003()`/`doInference004()` (located in `latk_mesh.py`). |
| `latk_rw.py` | Format I/O | `fromGpToLatk()`/`fromLatkToGp()` bridges, `readBrushStrokes()`/`writeBrushStrokes()`, Tilt Brush, ASC/XYZ, GML, Corel Painter, SculptrVR, NormanVR, VRDoodler, After Effects JSX, Sketchfab FBX sequence, SVG SMIL export, and Alembic export. |
| `latk_svg.py` | SVG import | Adapted from Blender's legacy `paths_svg2obj.py`; parses SVG XML into Blender curves, bakes to meshes, converts vertices into `Latk` strokes, and imports to GPv3 via `load_svg()`. |
| `latk_binvox.py` | Voxel I/O | Copy of `binvox_rw` (Daniel Maturana); imported by `latk_mesh.py`, commented out in `__init__.py`. |
| `latk_ml.py` | ML orchestration | Platform/Python-version dispatch for SWIG vs pure-Python `skeleton_tracing`, `doVoxelOpCore()`, `strokeGen()`, `neuralGasGen()`/`2`/`3`, `contourGen()`, `skelGen()`, `differenceEigenvalues()`, `getBinvoxTransform()`, `vertsToBinvox()`, and `transferVertexColors()`. |
| `latk_pytorch.py` | PyTorch backend | `getPyTorchDevice()`, `createPyTorchNetwork()` (with CUDA fp16 half-casting), `Informative_Drawings_PyTorch`, `Pix2Pix_PyTorch`, and `Vox2Vox_PyTorch`. |
| `latk_onnx.py` | ONNX backend | `createOnnxNetwork()` (`CUDAExecutionProvider`, `CoreMLExecutionProvider`, `CPUExecutionProvider`), `Informative_Drawings_Onnx`, and `Pix2Pix_Onnx`. |
| `latk/` | Core data package | `latk_main.py`, `latk_tilt.py`, `latk_rdp.py`, `latk_kmeans.py`, `latk_zip.py`, re-exported via `latk/__init__.py`. |
| `informative_drawings/` | Vendored ML lib | PyTorch implementation of Informative Drawings (`Generator` used by `latk_pytorch.py`). |
| `pix2pix/` | Vendored ML lib | PyTorch CycleGAN/pix2pix (`pix2pix_model.Pix2PixModel` used by `latk_pytorch.py`). |
| `vox2vox/` | Vendored ML lib | PyTorch 3D volume-to-volume GAN (`GeneratorUNet`, `CTDataset`, and `binvox_rw.py` used by `latk_pytorch.py` and `latk_ml.py`). |
| `growing_neural_gas/` | Vendored ML lib | `GrowingNeuralGas` (`neuralgas.py`, backed by `igraph` and `numpy`) used by `neuralGasGen*()`. |
| `skeleton_tracing/` | Vendored geometry lib | Divide-and-conquer binary skeleton-to-polyline tracer. Precompiled SWIG C extensions live under `skeleton_tracing/swig/bin/python310/` and `python311/` (`linux/arm`, `linux/x64`, `mac/arm`, `mac/x64`, `win/x64`) and `python313/mac/arm/`; pure-Python fallback is `skeleton_tracing/py/trace_skeleton.py`. |
| `checkpoints/` | 2D PyTorch weights | Gitignored `.pth` checkpoints for Informative Drawings and Pix2Pix, plus tracked `get_models.sh`/`.bat` download scripts. |
| `model/` | 3D PyTorch weights | Gitignored `.pth` checkpoints (`64_voxel.pth`, `128_voxel.pth`, `256_voxel.pth`), plus tracked `get_model.sh`/`.bat` download scripts. |
| `onnx/` | 2D ONNX weights | Gitignored `.onnx` models, plus tracked `get_models.sh`/`.bat`, `README.md`, and `LICENSE.txt`. |
| `example/` | Sample assets | `latk_logo.blend`, `latk_logo.json`, `latk_logo.latk`, `logo.png`, `sketch.tilt`. |
| `util/` | Batch utilities | Headless Blender scripts (`alembic_from_scratch/`, `assembly/`, `mesh_settings/`), historical flat-file build scripts (`build/`), reference code (`reference/`), and archived scripts (`_older/`). |
| `requirements.txt` | Dependencies | Base Python packages installed by `Latk_Button_InstallRequirements`. |

## 4. Core Data Model (`latk/`)

The `latk` package has no `bpy` dependency and defines an engine-agnostic stroke hierarchy:

- `Latk` (`layers`, `frame_rate=12`, `version=2.9`)
  - `LatkLayer` (`name`, `frames`, `parent`)
    - `LatkFrame` (`frame_number`, `strokes`, `parent_location`)
      - `LatkStroke` (`points`, `color` RGBA, `fill_color` RGBA)
        - `LatkPoint` (`co`, `pressure`, `strength`, `vertex_color`, `distance`, `index`)

### Serialization & Format Compatibility

- **`.latk` / `.zip` and `.json`**: `Latk.write()` emits JSON formatted with configurable numeric precision (`16`, `32`, or `64`-bit NumPy float stringification; default `32`). When `zipped=True` or the extension is `.latk`/`.zip`, it stores the JSON inside a DEFLATE-compressed archive using `InMemoryZip` (`latk/latk_zip.py`).
- **Backward-compatible `Latk.read()`**:
  - **v1.0**: No `version` or `grease_pencil` key; `brushstrokes[0][0]` contains `"x"` (single-frame stroke list).
  - **v2.0**: No `version` or `grease_pencil` key; `brushstrokes` is a list of frames of strokes.
  - **v2.7**: Contains `grease_pencil` without `version` (Blender 2.7-style RGB strokes, `co`, `pressure`, `strength`).
  - **v2.8 / v2.9**: Contains `version >= 2.8` (RGBA `color` and `fill_color`, plus per-point `vertex_color`).

### Coordinate & Scaling Conventions

- External Latk files default to **Y-up** (`yUp=True` in `Latk.write()`); Blender uses **Z-up** (`yUp=False` in `Latk.read()`). Both methods swap the `y` and `z` axes during conversion.
- `readBrushStrokes()` applies `globalScale=Vector((10.0, 10.0, 10.0))` and `radiusScale=0.1` by default for Blender viewport proportions.
- `writeBrushStrokes()` applies the inverse defaults: `globalScale=Vector((0.1, 0.1, 0.1))` and `radiusScale=10.0`.

### Pure-Python Algorithms in `latk/`

- **`Latk.clean(epsilon=0.01)`**: Simplifies each stroke with Ramer-Douglas-Peucker (`latk_rdp.py`), then remaps `pressure` and `strength` arrays onto the reduced point count.
- **`Latk.refine(splitReps=2, smoothReps=10, reduceReps=0, doClean=True)`**: Optionally cleans, then runs weighted midpoint insertion (`splitStroke`) and neighbor averaging (`smoothStroke`), with optional `reduceStroke`.
- **`Latk.filter()`**: Removes short/duplicate strokes and points.
- **`Latk.normalize(minVal=0.0, maxVal=1.0)`**: Aspect-preserving bounding-box normalization.
- **`latk_kmeans.py`**: Pure-Python 3D K-means clustering (`KMeans`, `KCentroid`, `KParticle`, `KCluster`).
- **`latk_tilt.py`**: Google Tilt Brush binary `.tilt` parser (`Tilt`, `Sketch`, `Stroke`, `ControlPoint`, extension bit readers), brush GUID-to-name lookup (`TILT_BRUSH_NAMES`, `get_tilt_brush_name`, `Tilt.get_brush_name`), and base64 JSON export decoders (`tiltBrushJson_Grouper`, `tiltBrushJson_DecodeData`).

## 5. Blender Integration, Preferences & UI (`__init__.py`)

### Registration Lifecycle

`register()` registers every class in the `classes` tuple, binds `LatkProperties` to `bpy.types.Scene.latk_settings`, and appends `menu_func_import` / `menu_func_export` to `TOPBAR_MT_file_import` / `TOPBAR_MT_file_export`. `unregister()` reverses those steps.

### Preferences (`LightningArtistToolkitPreferences`)

- **Feature flags**: `feature_Meshing` (default `True`), `feature_ShortcutButtons` (default `False`), `Backend` enum (`NONE`, `PYTORCH`, `ONNX`; default `PYTORCH`), and macOS-only `enableFullMps` (default `True`).
- **Extra format flags**: `extraFormats_TiltBrush` (default `True`), `extraFormats_ASC` (default `False`), `extraFormats_Painter`, `extraFormats_GML`, `extraFormats_SculptrVR`, `extraFormats_SVG`, `extraFormats_Norman`, `extraFormats_VRDoodler`, `extraFormats_AfterEffects`, `extraFormats_FBXSequence`, and `extraFormats_UnrealXYZ` dynamically gate entries in the File > Import and File > Export menus.
- **Built-in installers** (using `getPythonExe()` and `runCmd()`):
  - `latk_button.install_requirements` (`pip install -r requirements.txt`)
  - `latk_button.install_pytorch` (CUDA `cu126` index on Windows; default index on macOS/Linux)
  - `latk_button.install_onnx_gpu` (`onnxruntime` on macOS, `onnxruntime-gpu` on Windows/Linux) and registered `latk_button.install_onnx_cpu` (button commented out in UI)
  - `latk_button.download_pytorch_models` (runs scripts in `checkpoints/` and `model/`)
  - `latk_button.download_onnx_models` (runs script in `onnx/`)

### 3D View Sidebar (`LatkProperties_Panel`)

Located under **View3D > Sidebar > Latk** (`GREASE_PENCIL_PT_LatkPropertiesPanel`), conditionally drawing up to three sections:

1. **Meshing** (when `feature_Meshing`): Single-frame (`latk_button.gpmesh_singleframe`) and full-animation (`latk_button.gpmesh`) conversion, delete (`latk_button.dn`), thickness/resolution/bevel/decimate, palette limit, vertex color attribute name, bake/join/save-layers/UV flags, remesh mode, fill mode, and main mesh mode (`EXTRUDE`, `SOLIDIFY`, `BEVEL`).
2. **Shortcuts** (when `feature_ShortcutButtons`): Boolean union/diff, subsurf, smooth, clean mesh, decimate, curve/anim baking, timeline scope, hide/hide-scale/loop, dots mode toggle, fill color matching, layer root empty parenting, material shader conversion, GP clean (`bigclean`), layer splitting (`splf`), and pressure/strength remapping.
3. **ML Inference** (when `Backend` is `PYTORCH` or `ONNX`):
   - **004 controls**: `singleframe004`, `allframes004`, `ModelStyle1`, `ModelStyle2`, `lineThreshold`, `distThreshold`, `csize`, `maxIter`, `SourceImage` (`RGB` or `Depth`).
   - **003 controls**: `singleframe003`, `allframes003`, `Operation1` (PyTorch only: `NONE`, `64_VOXEL`, `128_VOXEL`, `256_VOXEL`), `do_recenter`, `do_modifiers`, `do_filter`, `do_write_input`, `Operation2` (`NONE`, `GET_EDGES` with `edges_k_n`/`edges_thresh`), `Operation3` (`STROKE_GEN`, `NEURAL_GAS`, `NEURAL_GAS2` with StrokeGen/GNG hyperparameters).
   - Shared output `thickness2`.

## 6. Subsystems

### 6.1 Grease Pencil Utilities & Drawing (`latk_tools.py`, `latk_draw.py`)

Targets the Blender 5.0 **Grease Pencil v3** API:
- Objects are identified by `obj.type == "GREASEPENCIL"` and created via `bpy.ops.object.grease_pencil_add()`.
- Strokes live on `frame.drawing.strokes` and are added via `frame.drawing.add_strokes(sizes=[...])`.
- Point properties use `point.position`, `point.radius`, `point.opacity`, and `point.vertex_color`.
- Modifiers use `GREASE_PENCIL_THICKNESS`, `GREASE_PENCIL_SIMPLIFY`, `GREASE_PENCIL_SUBDIV`, and `GREASE_PENCIL_SMOOTH`.
- Material/palette helpers store colors on `mat.grease_pencil.color` and `mat.grease_pencil.fill_color` via `bpy.data.materials.create_gpencil_data(mat)`, with deduplication (`createColor`) and nearest-color quantization (`createAndMatchColorPalette`).
- Key helpers include `splitLayersAboveFrameLimit()`, `bakeFrames()`, `resizeToFitGp()`, `hideFrame()`, `hideFramesByScale()`, `setThickness()`, and `separatePointsByDistance()`.
- `latk_draw.py` builds on these helpers for raw coordinate drawing (`drawCoords`), procedural geometry strokes (`makeGrid`, `makeCube`, `makeSquare`, `makeCircle`, `makeSphere`, `makeStarBurst`, `makeTriangle`, `makePyramid`), and frame-by-frame `writeOnStrokes()` / `distributeStrokes()`.

### 6.2 Format I/O (`latk_rw.py`, `latk_svg.py`)

`fromGpToLatk()` and `fromLatkToGp()` bridge Blender GPv3 data and the `Latk` model. When `fromLatkToGp()` receives a non-empty `Latk`, it removes the blank default `"Layer"` created by `grease_pencil_add()`; callers like `doVoxelOpCore()` pass an empty `Latk(init=False)` and draw into that default layer.

| Format | Operator `bl_idname` | Direction | Menu Gating | Implementation |
| --- | --- | --- | --- | --- |
| Latk (`.latk`, `.json`) | `import_scene.latk`, `export_scene.latk`, `export_scene.latkjson` | Import / Export | Always | `readBrushStrokes`, `writeBrushStrokes` |
| Tilt Brush (`.tilt`) | `import_scene.tbjson` | Import | `extraFormats_TiltBrush` (default on) | `importTiltBrush` (binary `.tilt` via `latk.Tilt`, JSON branch also exists; assigns each stroke's points to a vertex group named for its resolved brush via `_assignTiltBrushVertexGroups` / `_getTiltJsonBrushName`) |
| ASC / XYZ Point Cloud (`.asc`, `.xyz`) | `import_scene.asc`, `export_scene.asc` | Import / Export | `extraFormats_ASC` | `importAsc` (mesh verts or GP `DOTS`), `exportAsc` |
| Corel Painter (`.txt`) | `import_scene.painter`, `export_scene.painter` | Import / Export | `extraFormats_Painter` | `importPainter`, `writePainter` |
| GML (`.gml`) | `import_scene.gml`, `export_scene.gml` | Import / Export | `extraFormats_GML` | `gmlParser`, `writeGml` |
| SculptrVR CSV (`.csv`) | `import_scene.sculptrvr`, `export_scene.sculptrvr` | Import / Export | `extraFormats_SculptrVR` | `importSculptrVr`, `exportSculptrVrCsv` (`SPHERE`/`SINGLE`/`LEGACY`) |
| SVG / SVG SMIL (`.svg`) | `import_scene.svg`, `export_scene.svg` | Import / Export | `extraFormats_SVG` | `latk_svg.load_svg` (curves → bake → `Latk` → GP), `writeSvg` (SMIL `<animate>`) |
| NormanVR (`.json`) | `import_scene.norman` | Import | `extraFormats_Norman` | `importNorman` |
| VRDoodler (`.obj`) | `import_scene.vrdoodler` | Import | `extraFormats_VRDoodler` | `importVRDoodler` |
| After Effects JSX (`.jsx`) | `export_scene.aejsx` | Export | `extraFormats_AfterEffects` | `writeAeJsx` (shape layers, optional 3D Null rig expressions) |
| Sketchfab FBX Sequence (`.fbx`) | `export_scene.fbx_sequence` | Export | `extraFormats_FBXSequence` | `exportForUnity` (per-frame FBX + `sketchfab.timeframe`) |
| Unreal Point Cloud (`.xyz`) | `export_scene.xyz` | Export | `extraFormats_UnrealXYZ` | `exportXyz` |
| Alembic (`.abc`) | *(script utility)* | Export | Headless/util | `exportAlembic` (`bpy.ops.wm.alembic_export`) |

### 6.3 Meshing & Material Pipeline (`latk_mesh.py`, `latk_mtl.py`)

`gpMesh()` converts Grease Pencil animation into 3D geometry:

1. **Iterate unlocked layers and frames** (either all frames or only the active frame when `_singleFrame=True`).
2. **Build curves (`makeCurve()`)**: Creates a 3D `NURBS` (default) or `BEZIER` curve per stroke using point positions and optional pressure radii. Supports `EXTRUDE` (extrude, no caps), `SOLIDIFY` (extrude, no caps + `SOLIDIFY` modifier when baked), and `BEVEL` (bevel depth with `use_fill_caps = True`). When `_bakeMesh=True`, narrows selection to just the newly created curve before calling `bpy.ops.object.convert(target="MESH")`.
3. **Materials (`setMtlBaseColor()`)**: Reuses existing materials matching `strokeColor` when `_consolidateMtl=True`. Sets both `mtl.diffuse_color` (solid viewport) and the Principled BSDF `Base Color` input (EEVEE/Cycles).
4. **Optional mesh processing**: Applies `DECIMATE` (when `_decimate < 0.999`), `REMESH` (`SHARP`, `SMOOTH`, `BLOCKS`, `VOXEL`), and `colorVertices()` (converting linear GP colors to sRGB via `linearrgb_to_srgb()`).
5. **Parenting & frame animation**: Parents generated objects to `layer.parent` (or the GP object) and keyframes `hide_viewport`/`hide_render` across the timeline so each frame's geometry appears only while active.
6. **Join & optional layer assembly**: Joins same-frame meshes with `joinObjects()`. With `_saveLayers=True`, saves each layer to its own `.blend` file and reloads them into an `_ASSEMBLY.blend` (also exposed standalone via `assembleMesh()`).

**Vertex & color extraction (`getVertices(getColors=True)`)** reads modern Blender color attributes via `mesh.color_attributes` (preferring names `Col`, `Cd`, `rgba`, `Attribute`, then `active_color`, then slot `0`). Corner-domain layers are averaged across loops per vertex using `np.bincount`, returning linear RGBA. If no color attribute exists, it falls back to `getUvColors()` (texture image sampling) and then `getMaterialColors()`.

### 6.4 Machine Learning Pipelines (`latk_ml.py`, `latk_mesh.py`, `latk_pytorch.py`, `latk_onnx.py`)

Both pipelines are dispatched from `Latk_Button_*_004` / `Latk_Button_*_003` in `__init__.py`. Model selection and inference functions (`loadModel003/004`, `modelSelector003/004`, `doInference003/004`) live in `latk_mesh.py`, while 3D orchestration, voxel preprocessing, edge extraction, and stroke generation live in `latk_ml.py`.

#### Pipeline 004 — 2D Render to 3D Grease Pencil

```mermaid
flowchart LR
    Render["renderFrame() (BLENDER_EEVEE, optional 5.0+ depth compositor)"]
    Net1["net1.detect() (Informative Drawings or Pix2Pix)"]
    Net2["Optional net2.detect() (ANIME / CONTOUR / OPENSKETCH)"]
    Thresh["Invert & threshold (lineThreshold)"]
    Skel["skimage.morphology.skeletonize()"]
    Trace["skeleton_tracing.from_numpy() (SWIG C or Python fallback)"]
    Ray["Camera frustum target.ray_cast() against all MESH objects"]
    Color["Sample RGB from rendered image + separatePointsByDistance()"]
    GP["LatkFrame -> fromLatkToGp() -> setThickness()"]

    Render --> Net1 --> Net2 --> Thresh --> Skel --> Trace --> Ray --> Color --> GP
```

- **`renderFrame()`** temporarily switches `scene.render.engine` to `"BLENDER_EEVEE"` (restoring it in `finally`) and writes to `bpy.app.tempdir/render.png` via `createTempOutputSettings()`/`restoreOldOutputSettings()`, handling Blender 5.0+'s `image_settings.media_type` / `file_format` split.
- **Depth pass (`setupDepthPass()`/`restoreDepthPass()`)** creates a temporary Blender 5.0+ `CompositorNodeTree` (`CompositorNodeRLayers` `Depth` → clamped `ShaderNodeMapRange` from `0..12.5m` to `1..0` → `NodeGroupOutput`) and swaps `scene.compositing_node_group` while overriding `image_settings.color_management` to `Standard` so scene view transforms (AgX/Filmic) do not distort depth. Color sampling still reads an RGB render.
- **Line tracing** writes intermediate outputs (`intermediate.png`, `output.png`) to `bpy.app.tempdir`, inverts and thresholds on channel 0 (`lineThreshold`), skeletonizes, and extracts polylines using `skeleton_tracing` (`from_numpy(im, csize, maxIter)`).
- **3D projection** temporarily moves the 3D cursor to `(0, 0, 0)`, casts rays from `scene.camera` through each polyline pixel against every `MESH` object in `bpy.data.objects`, splits jumps exceeding `distThreshold`, and converts the resulting `LatkFrame` values to GPv3.

#### Pipeline 003 — 3D Mesh / Voxel GAN to Grease Pencil

```mermaid
flowchart LR
    Src["Active MESH: getVertices(getColors=True, worldSpace=False)"]
    Edges["Optional GET_EDGES: PyntCloud KD-tree eigenvalues (edges & full layers)"]
    Vox["Optional Op 1 (doInference003): getBinvoxTransform() + vertsToBinvox() + prefilter"]
    GAN["Vox2Vox_PyTorch (64/128/256^3, prefers *_fp16.pth)"]
    Back["Transpose [1,2,0] -> source space, optional recenter, cKDTree color transfer"]
    Gen["Op 3: strokeGen / neuralGasGen / neuralGasGen2"]
    Mods["Optional GP modifiers: Simplify, Subdivide, Smooth"]

    Src --> Edges
    Src --> Vox
    Edges -->|"edges pass (skips Op 1)"| Gen
    Edges -->|"full pass"| Vox
    Vox --> GAN --> Back --> Gen --> Mods
```

- **`doVoxelOpCore()`** requires the selected active object to be a `MESH`.
- **`GET_EDGES`** creates `"full"` and `"edges"` layers in the target GP object. It runs `differenceEigenvalues()` (`PyntCloud` KD-tree eigenvalues with `edges_k_n` and `edges_thresh`) and draws the edge pass directly (skipping Operation 1), then runs the full point cloud through Operation 1 and Operation 3.
- **Voxelization & Vox2Vox (`doInference003()`)**: `getBinvoxTransform()` maps the mesh bounding-box corner to voxel origin and the longest axis to `dims - 1` so aspect ratio is preserved. `vertsToBinvox()` optionally applies dilation, Sobel, median, and Laplace filters (`scipy.ndimage`). `modelSelector003()` automatically picks `*_fp16.pth` when present next to `*.pth`. After inference, output coordinates are reordered (`[:, [1, 2, 0]]`) back into source space, optionally recentered (`do_recenter`), and recolored via `cKDTree` nearest-neighbor lookup (`transferVertexColors()`). Setting `do_write_input=True` dumps `input.binvox` and `output.binvox` to `bpy.app.tempdir`.
- **Stroke generation (`Operation3`)**:
  - `stroke_gen`: Greedy distance-chained strokes (`group_points_into_strokes` using `scipy.spatial.distance.cdist`).
  - `neural_gas`: `GrowingNeuralGas` (`igraph`) followed by iterative edge-index merging and `cKDTree` color transfer.
  - `neural_gas2`: `GrowingNeuralGas` vertices chained via `group_points_into_strokes`.
  - *(Note: `neuralGasGen3` using NetworkX shortest paths + Jaro similarity, `contourGen` using `trimesh` Z-slices, and `skelGen` using `skeletor` wavefront skeletonization exist in `latk_ml.py` and `doVoxelOpCore()` but are commented out in `LatkProperties.Operation3`.)*
- **Post-modifiers**: When `do_modifiers=True`, attaches `GREASE_PENCIL_SIMPLIFY` (`MERGE`), `GREASE_PENCIL_SUBDIV`, and `GREASE_PENCIL_SMOOTH` (`use_keep_shape=True`).

#### Backend Abstraction & Runtime Details

- **PyTorch (`latk_pytorch.py`)**: `getPyTorchDevice(mps=True)` prioritizes `cuda`, then `mps` (when enabled), then `cpu`. `createPyTorchNetwork()` casts the generator to `.half()` when running on CUDA with a float16 state dict. `Vox2Vox_PyTorch` reads `preferences.enableFullMps` because 3D convolution ops on Apple MPS may require fallback.
- **ONNX Runtime (`latk_onnx.py`)**: `createOnnxNetwork()` enables `ORT_ENABLE_ALL`, memory patterns, and CPU mem arena, registering providers `["CUDAExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"]`. Only 2D **004** models (`Informative_Drawings_Onnx`, `Pix2Pix_Onnx`) have ONNX implementations; **003** Vox2Vox is PyTorch-only.
- **Temporary files**: Both pipelines write scratch files under `bpy.app.tempdir` (`render.png`, `intermediate.png`, `output.png`, and optional `input.binvox`/`output.binvox`).

## 7. Design Notes, Conventions & Known Technical Debt

- **Add-on directory name coupling**: Import/export operators in `__init__.py` execute `import latk_blender as la`, so the repository/package directory must be installed under the name `latk_blender`.
- **Optional dependency & native binary fallbacks**: `latk_ml` is guarded by `try/except` in `__init__.py`. `latk_ml.py` attempts to load precompiled SWIG `trace_skeleton` binaries matching Python 3.10/3.11/3.13 and OS/CPU architecture (only `mac/arm` is bundled for Python 3.13), falling back silently to pure-Python `skeleton_tracing/py/trace_skeleton.py`.
- **MPS fallback call at import time**: `__init__.py` runs `runCmd(["export", "PYTORCH_ENABLE_MPS_FALLBACK", "=", "1"], True)` in a child shell, which does not propagate into Blender's own process environment (the commented-out `os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"` above it is the in-process form).
- **Incomplete Blender 5.0 migration in secondary paths**:
  - Group/assembly helpers (`latk_tools.py`, `latk_mesh.py` `assembleMesh()` / `gpMesh(_saveLayers=True)`) still reference removed `bpy.data.groups` / `bpy.ops.group.*` APIs rather than Collections.
  - `colorVertices()` and several helpers in `latk_mtl.py` still access legacy `mesh.vertex_colors` instead of `mesh.color_attributes` (unlike `getVertexColors()` in `latk_mesh.py`, which was updated).
  - `writePainter()` and `exportSculptrVrCsv()` in `latk_rw.py` still reference older stroke color attributes (`palette.colors[stroke.color.name]`, `stroke.color.color`) instead of `palette[stroke.material_index].grease_pencil.color`.
  - `latk_binvox.py` duplicates `vox2vox/binvox_rw.py`.
  - `util/build/build.sh` reflects an older concatenation build layout (`latk_ui.py`, `latk_shortcuts.py`, etc.) that predates the current multi-module package structure.
