# Colony runtime scene inspection

This colony-only tool boots a **trusted isolated project**, instantiates one saved scene, waits a bounded number of process frames, and emits structured runtime evidence. It complements `colony_scene_inspect.gd`: saved-scene inspection reports what a `.tscn` declares, while runtime inspection reports the live tree and engine counters after project code has executed.

Run:

`godot --headless --fixed-fps 60 --path PROJECT --script ABSOLUTE_RUNTIME_INSPECTOR -- res://main.tscn ABSOLUTE_NEW_REPORT.json 3`

For meaningful draw-call, primitive, and video-memory metrics, run with a real display/render loop instead of a headless platform. The report explicitly sets `performance.render_metrics_meaningful=false` when `Engine.get_frames_drawn()==0`; zero headless draw calls are not treated as proof of a cheap scene.

The report includes exact engine identity, display server, rendering method/driver, scene SHA-256 before/after, bounded live node/type/script census, sample paths, MultiMesh capacities, lights/cameras/particles, body/collision/animation/navigation categories, 3D audio, NavigationLink3D, OccluderInstance3D, Decal, ReflectionProbe, FogVolume, LightmapGI and VoxelGI counts, plus bounded WorldEnvironment/Camera3D feature snapshots (SSAO/SSIL/SSR/SDFGI/volumetric fog/glow), visibility-range profiles with unset-state cold activation thresholds, Performance monitors, warmup/frame counts, limits, and explicit truncation.

Security: scene instantiation, autoloads, `_ready()`, timers, resource loading, and other project code can execute. This is **not a sandbox**. Use only colony-controlled trusted projects in isolated workers.

Exit codes: 0 for nonempty untruncated evidence with unchanged scene source; 1 for missing/incomplete/truncated runtime evidence; 2 for CLI/output contract errors.


## HLOD / visibility evidence
The live report also counts GeometryInstance3D nodes with visibility ranges, classifies begin-only/end-only/bounded ranges, reports MultiMesh population and custom AABB usage, and includes up to 64 bounded visibility-profile samples with begin/end distances, margins, fade mode and shadow policy. This proves instantiated HLOD infrastructure exists. It does **not** claim a headless renderer actually drew or culled those instances; headed camera/GPU evidence remains a separate acceptance surface.


## Capability-gap diagnostics
The report derives bounded advisory diagnostics from live evidence instead of treating project settings as proof. Current checks identify occlusion enabled with zero live occluders, live occluders while project occlusion is disabled, invalid bounded visibility ranges, multi-object HLOD ranges with no hysteresis margins, MultiMesh populations without explicit custom AABBs, and truncated visibility-profile samples. Diagnostics are evidence for review, not automatic promotion or rejection: a project may intentionally rely on server-created geometry, conservative default bounds, or scene-specific policies outside the inspected root.


## Capability diagnostics

The runtime report includes bounded, non-promotional diagnostics for configuration/scene mismatches such as enabled occlusion without live occluders, physics bodies without collision shapes, invalid HLOD visibility ranges, dense unbatched geometry, high live light counts, missing camera/environment context, and Forward+-class Environment features observed while a fallback renderer is active.

`capability_summary` counts warning/info rows and exposes `attention_required`, but always emits `promotion_authority=false`. These are structural and engine-capability signals for agents and reviewers, not aesthetic scores, gameplay acceptance, or permission to merge.


Visibility-range diagnostics include alpha/self/dependency fade usage. This is advisory evidence only: alpha-faded HLOD is not universally invalid, but dense foliage, volumetrics and particle-heavy scenes should review overdraw/depth behavior before increasing density.
