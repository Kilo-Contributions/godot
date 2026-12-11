# Colony Godot Architecture Lab
Pinned source baseline: a13da4feb8d8aefc283c3763d33a2f170a18d541 (4.7.1).
This is a small runnable integration curriculum, not a production game, engine rewrite, or fleet dependency. Run the project normally and hold W to collect a beacon then reach extraction. To exercise the exact same input-to-gameplay path: `godot --headless --audio-driver Dummy --path ABSOLUTE_PROJECT --fixed-fps 60 --quit-after 900 -- --self-test`. Expect eight named checks, JSON receipt, exit zero. Any early exit without that receipt is not proof. Use a trusted isolated worker; never run unknown project scripts.

## Source-first mental model
- [main/main.cpp:4917–5115](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/main/main.cpp#L4917-L5115): frame advance calculates fixed physics steps and interpolation fraction; input flush, physics-server sync/query flush, scene physics callbacks, navigation physics update, solver step, deferred flush, idle processing, navigation process, render sync/draw, script/extension/audio updates. A frame may contain multiple physics steps; a rendered frame is not a simulation tick.
- [scene/main/scene_tree.cpp:639–755](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/scene/main/scene_tree.cpp#L639-L755): tree processing, interpolation, multiplayer polling, group calls, timers, tweens, message queue, scene-change flush and deletion. Physics query callbacks are not a safe time to perform arbitrary tree restructuring. Use deferred transitions, preserve the shell, await the correct lifecycle events.
- [scene/main/scene_tree.cpp:1713–1744](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/scene/main/scene_tree.cpp#L1713-L1744): scene replacement instantiates the next scene, detaches current scene and defers insertion. Never assume a newly changed scene is available in the same call.
- [core/object/object.cpp:1179](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/core/object/object.cpp#L1179): signal dispatch copies callable slots; distinguish immediate callbacks and deferred signals. Signals notify, not authorize. Keep one owner of each mutable domain.
- [core/io/resource_loader.cpp:700–750](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/core/io/resource_loader.cpp#L700-L750): threaded request uses load tokens; poll status before retrieving; synchronous load waits on completion. Resource sharing/caching is intentional; duplicate instance-local mutable data. Treat immutable authored resources as configuration, not session state.
- [servers/rendering/rendering_server_default.cpp:435–455](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/servers/rendering/rendering_server_default.cpp#L435-L455): rendering queue sync and main-thread draw submission. Nodes are high-level server clients. Move to MultiMesh, RenderingServer or specialized native code only after profiling and proving an actual bottleneck.
- [modules/multiplayer/scene_multiplayer.cpp:58–95](https://github.com/Kilo-Contributions/godot/blob/a13da4feb8d8aefc283c3763d33a2f170a18d541/modules/multiplayer/scene_multiplayer.cpp#L58-L95): peer polling and connection state; a network connection is not game-state authority. Server owns validated gameplay decisions; clients present and reconcile. Test host and separate process clients, packet delay, late join and disconnect.
- NavigationAgent3D (scene/3d/navigation/navigation_agent_3d.cpp), AnimationTree (scene/animation/animation_tree.cpp), Resource (core/io/resource.cpp) are additional pinned source entry points, not fully audited subsystems.

## Architecture that scales
| Boundary | Owner | Engine tools | Evidence |
| --- | --- | --- | --- |
| Bootstrap/front door | Persistent shell | project.godot, autoload, SceneTree, Control, CanvasLayer | startup, menu, transition, pause |
| Domain rules | Session/game systems | Resource definitions, typed data, signals | unit tests, state invariants, save migration |
| World lifetime | Level/chunk manager | PackedScene, ResourceLoader threaded, world slot | load/unload, memory and seam stress |
| Actors | Scene composition | CharacterBody3D, RigidBody3D, Area3D, state machines | actual collision, contact, input replay |
| Combat | One damage authority | shape queries, AnimationTree, AnimationPlayer, signals | startup/active/recovery, duplicate hit prevention |
| AI | Per-actor controller + strategic director | NavigationServer, agent, steering, perception | reachable paths, recovery, density, scheduling |
| Animation | Presentation with explicit gameplay synchronization | Skeleton3D, AnimationLibrary, AnimationTree, IK, root motion | loop, transitions, hit windows, foot contact |
| World/art | Spatial and render pipeline | Blender/glTF, PBR, WorldEnvironment, LOD, HLOD, occlusion, MultiMesh, terrain | native camera captures, art review, frame/memory budgets |
| Sound | Audio director and emitters | Audio buses, AudioStreamPlayer3D, attenuation | cues, mix, spatial tests |
| UI | Projection of domain state | Control containers/themes, InputMap, localization | keyboard/controller, focus, scaling, accessibility |
| Multiplayer | Host/server game authority | MultiplayerAPI, MultiplayerSpawner, MultiplayerSynchronizer, RPC, channels | two-process and adverse network tests |
| Persistence | Versioned domain snapshot | FileAccess, ConfigFile, ResourceSaver if appropriate | roundtrip, invalid/migration/atomic writes |
| Delivery | Build and release pipeline | export presets, import cache, platform templates, GDExtension | native launch, exact build and artifact digest |

## How subsystems meet
Player input -> physics controller -> collision/Area signal -> domain authority -> HUD/animation/audio event -> world-transition coordinator -> threaded resource -> detach old world -> attach new world -> versioned persistence. Never put all of those responsibilities in the player script. This lab proves the boldest cross-boundary claims through native code, not screenshots. It uses only one persistent autoload, one shell, and independently authored scene resources. The headless test deliberately presses the real action, uses actual collision queries/Area signals and waits for engine frames. It does not bypass the domain to fake the victory.

## Genre-specific production exercises (next, not implemented here)
- Submarine: six-DoF force/drag/buoyancy + sonar, volumetric water and streamed depth cells; authoritative contact and torpedo state, underwater acoustic mix; benchmark visual density separately.
- Off-road convoy: RigidBody or custom vehicle forces with tire/contact samples, terrain surface tags, suspension and weight transfer; per-region weather, convoy route/repair, camera lag; deterministic input logs are not cross-platform physics determinism.
- Soulslike: animation state graph with explicit combat authority, hurtboxes, cancel windows and AI navigation/steering; test attacks against physical targets and measure reaction/feedback.
- Mech shooter: hardpoint inventory/rigs, target acquisition, aim/pitch limits, heat and weapon lifecycle; budget particle/lighting/shader costs.
- All: pin engine + plugin versions, test exact resource and runtime paths, separate headless logic, GPU capture, profiling, usability and independent merge proof.

## Known boundaries
No real network, animation, audio or GPU proof here. The companion `world_handoff.gd` **does** provide native collision + NavigationRegion3D bake + NavigationServer path + NavigationAgent/CharacterBody traversal proof for one small static imported tile; it is not evidence for streamed-world seams, avoidance, dynamic nav, crowds, multiplayer, or large-world performance. No save crash atomicity (test-only checkpoint); production save needs temp+replace, backups, migrations and corrupt-data UX. No art acceptance. Compatibility renderer is deliberately chosen for this portable integration lab, not a prescription for colony Forward+ production games. Use input replay with tolerances and fixed timestep, not a claim of universal physics determinism. Keep runtime code trusted, no remote arbitrary shell. Official supplementary docs: https://docs.godotengine.org/en/stable/tutorials/best_practices/ ; https://docs.godotengine.org/en/stable/tutorials/io/background_loading.html ; https://docs.godotengine.org/en/stable/tutorials/performance/using_servers.html .
