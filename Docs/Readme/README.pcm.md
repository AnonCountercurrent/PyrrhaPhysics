# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Naijá | [All di languages](README.md)

Na open-source system for physics simulation wey dey use GPU make work fast, so cloth fit move like real cloth for animation and offline production.

Di test for Maya 2022 and 2025 dey sample di animation, run separate worker, check di result and play back di cache from paths wey start for di project folder. E dey shift di points by fixed amount wey we sabi so we fit check whether everything correct. Di two default builds fit work without CUDA or any physics library.

## How to install from ZIP for Windows

Na only once you need to install di joint ZIP for Maya 2022 and 2025. Close Maya, den move any old PyrrhaPhysics comot from di folders wey Maya dey check for modules. From one ZIP, put `PyrrhaPhysics.mod` and di `PyrrhaPhysics` folder straight inside `Documents\maya\modules`. Open Maya and load `PyrrhaMaya` for Plug-in Manager. Use Python 3 for Maya 2022.

## Check one shot and make am better

- For **Simulation**, check whether any part of each collider touch another part of di same collider. Check di gaps for di start too. [Simulate two cloth together](../../Docs/Layers.md) with separate materials and separate friction between each cloth and di collider. Use **Entry section and Goal check…** check as di tip enter, as e comot and how much space remain on each side. Even if friction na zero, di contact force wey dey push straight out from di surface go still work.
- For **Wetin hold am**, use **Pull am, release am…** check how far di grip fit reach, di weights, di rest area wey take weight into account and di strength keys. Use **Free di strip bit by bit…** for sections wey follow di length of di strip before e stretch. Under **Pull am, release am…**, [Gap for di grip…](../../Docs/ShotReview.md#grip-clearance) dey compare di vertices wey you paint with di collider wey di job record. Before you change di weights, check how di grip go be if you reduce di area by distance and by which side of di surface di points dey. For new Goal, **Get pose from simulation…** dey copy di pose from di physics result wey you mount. You fit edit di copy and use am as target for another simulation. **Preset for ribbon** under **Simulation** dey make di whole solver use tighter convergence, MAS and velocity prediction. Keep di old version and compare di shape of di free end after you release am.
- For **Wrap**, [check di final mesh](../../Docs/ShotReview.md) or check only di vertices or faces wey you select. **Dots for viewport…** dey show di near and far clipping distances for di camera wey you dey use. Create separate pose preview or compare UVs, materials and di points wey you lock. Before you export di pose wey you shape, check di whole mesh for all di frames wey di change affect. For **Output**, use **Check last sequence…** read di samples back.
- For **Cache**, [find di first input wey change and see how long each part of di job take](../../Docs/Timing.md). **Go where iterations high pass** go carry you go di substep wey get di most Newton iterations. For standard simulation wey start from rest, di limit na 100 iterations per substep. For **Simulation**, select **Up to 320 iterations** to raise di limit without changing di tolerance. **Tighter convergence** already allow 320. If you change anything for di simulation, run di whole simulation again. If na only di display you change, check di display again and update any output wey depend on am.
- Use [di tools to check](../../Docs/Inspections.md) before you edit. **Check how e hold…** show how far each point miss target for di version wey you mount. **See how to add points for one area…** compare where new points dey. Use **Preview pair…** before you sew and **Check pair…** for seam wey you save. **Local layer order…** check one area for di outside direction wey you choose. Preview leave mesh and seams as dem be. Na di first check still decide if you fit send di work.

## How to build for Windows x64

Use CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) or any newer version plus di Visual Studio desktop tools for C++. Open PowerShell for di root of di repository and run these commands.

### 1. Worker wey fit run on im own (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya module

Use Maya 2022 or 2025 with di SDK headers and import libraries wey follow am. If Maya no dey di normal installation folder, set `MAYA_LOCATION_2022` or `MAYA_LOCATION_2025` for di shell wey you dey use.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Build di worker only once. Run di block of commands wey match each Maya version wey you dey use. Install each `.mll` for im own module folder.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

After you edit di Python scripts, run `./Tools/Install-MayaScripts.ps1` to update both modules. Add `-MayaVersion 2025` if na only Maya 2025 you wan update.

Di first test for Maya dey use `mayapy` load di plug-in wey you prepare, unload am and load am again. E dey compare di version with di worker wey you install. To test with Maya project wey you get already, pass `-DPYRRHA_TEST_PROJECT="<project root>"` when you dey configure `maya2022` or `maya2025`. Make sure say `workspace.mel` dey di folder.

To try di module for dis session, add `build/stage/2022` or `build/stage/2025` to `MAYA_MODULE_PATH` before you start Maya. Run di commands below for Python Script Editor inside Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Once you load `PyrrhaMaya` for interactive Maya, oda tools fit use `maya.cmds.pyrrha_physics_tools()` for Python or `pyrrha_physics_tools;` for MEL to open Physics Manager or bring am come front. Di command no need any argument.

You fit also use `./Tools/Open-Maya2022.ps1 -Project "<project root>"` or `./Tools/Open-Maya2025.ps1 -Project "<project root>"`. E go open separate Maya session with di module wey you prepare and di Manager. For scene wey you trust inside dat project, add `-Scene "scenes/example.mb"`. If di camera transform dey di scene, use `-Textured -Camera PortraitCam` open di view wey you save. Use [language code for di panel](../../Docs/Localization.md) like `-Language zh-TW` to choose language for dis session. Use `-Frame 60` check one whole frame for di playback range. If di scene get lights, add `-SceneLights` to use dem for viewport. For dark cloth, try `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` with di standard colour settings for Maya 2022. Na only viewport these options dey affect. Use `-Check` to test whether everything load for separate process, then exit.

When you load di plug-in, e go add **Pyrrha** button to di **Custom** shelf for Maya. Click di red logo to open di same panel wey **Pyrrha > Physics Manager** dey open, or bring am come front. Di shelf wey you select go still dey selected. If you don remove di Custom shelf, use di menu.

#### Language for di panel

Open **Pyrrha > Physics Manager**. Di language list for top get [24 options](../../Docs/Localization.md), including Simplified Chinese and Traditional Chinese. Di first time wey you open di panel, e go use di language wey Maya dey use. If dat language no dey di list, e go use English. Maya go remember wetin you choose. If di dock narrow, you go see short tab names or list wey you fit use pick page. Put your mouse pointer on top di tab to see di full name.

Dis setting dey work for all di eight Manager pages. Di windows wey you dey use fit one frame, preview clip, make clip maps and arrange wrinkle layers go change language at once. Wetin you select and di results wey dey wait for you to confirm go still dey. Maya menu, Attribute Editor, separate tools and di original messages from di worker fit use anoda language. Scene names, commands, cache paths and unit symbols no go change.

### 3. Native worker wey you fit add

See [CUDA build for developers](../../Docs/CudaDevelopment.md) for di separate C++20 solver, CUDA tests and how developers fit prepare di module for their own tests.

Di [tool to check motion](../../Docs/Motion.md) dey use only CPU to measure how cloth settle and how e still dey move near di end of any cache wey you publish. E fit check only di output vertices wey you select too.

### 4. Texture map for each pose

After you mount di physics result, choose **Pyrrha > Bake Pose Maps…**. Di standalone worker build dey install [PyrrhaBakeWorker](../../Docs/PoseBaking.md). E dey inspect di poses wey you pick from di simulation and bake tangent-space normal maps and risk masks. E dey also measure how far di surface differ from di matching mesh wey get fewer polygons.

To adjust di mesh wey dey receive di pose directly for one frame, use **Fit di pose…** after inspection. See [how to fit one fixed pose](../../Docs/PoseFit.md) to check di targets wey you record, di space between parts of di mesh and di fit error. Review di biggest errors before you confirm say make Maya install di blend shape. You fit undo am. Di [worker wey dey fit poses one after another](../../Docs/FitClip.md) fit also publish and play back different frames wey e fit one by one. If you turn on motion check, di fit for each whole frame go stay as e be. Between di poses, e go check di gaps against di targets wey you capture and cloth faces wey no dey next to each other. Use **Fit clip come preview am…** to [fit poses for one range of frames, open di clip again and check am for Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) without replacing di animation for di mesh wey dey receive am. Choose **Maps for clip…** to [bake di fitted sequence and preview am](../../Docs/ClipMaps.md#maya-window). Di material dey connect to di separate preview. One undo go remove di change.

For two or more RGB16 maps wey you don finish, use **Pyrrha > Normal Atlas…**. [Choose di neutral pose](../../Docs/NormalAtlas.md#maya-window), check di layers and export di sequence of mixed normal maps and risk maps after verification. You fit work on di atlas with empty scene inside di original project. Maya dey number di textures wey e export from 0001. Di manifest dey match each frame for di scene to di file number. See [how to set time for file node](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Run di test to check how everything dey work

Load di local module as we show above. For project wey Y dey point up, select only one triangle mesh wey you fit edit and wey no get other instances. Use **Pyrrha > Create Cloth**. Di original animation go remain on di intermediate input shape. Di result shape dey use di same transform. **Pyrrha > Physics Manager** dey show how things connect for di scene, di solver range and di list of caches. Attribute Editor and Manager dey edit di same solver node.

1. Open **Simulation**, set di range with whole frame numbers and check di scene. Di range include di first and last frames.
2. Run di diagnostic. Maya dey sample di frames small small, then restore di original time and selection. Di standalone worker dey add 1 cm along world Y for every frame wey pass since di start. E no dey change di original mesh.
3. For **Cache**, mount di cache version wey you want. Switch between input and cache, or undo di mount. To move di time slider no dey start di worker. Compare inputs to take fresh samples for di hash without creating new job.

If two cloth dey one solver, [check di starting gap between dem and run di simulation for both together](../../Docs/Layers.md#maya) for di CUDA mode of **Simulation**. Mount di pair for **Cache** to check both sides of di closest contact.

To see di cloth between frames, turn on **Save substeps** before you run CUDA simulation with at least two substeps per frame. Check how much space e fit use, then mount di new **Play substeps ×N** result. [Playback and storage](../../Docs/SubstepPlayback.md) cover single jobs and joint jobs. Di option dey off at first.

For [di scan for di display mesh](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), click **Match cache rates**. Leave **Interval offset** for 0% to check di exact times wey di cache record. Scan again for 50% and 99% to see di middle and just before di next recording. Normally di cloth go keep di last pose while other animated objects fit still move.

If you dey compare several meshes, pick one for **Gap for**, choose **Smallest gap** or **Di oda face** and click **Find worst one**. Use **Go sample and pick am** find di face wey match. You fit switch mesh without running di scan again.

For **Cache**, try **Linear substep interpolation** after you mount version wey get substeps. E go use straight line between di positions wey di solver record to get di ones in between. No need run another simulation. For joint version, di setting dey switch both cloth together. Check contact again. Straight path fit pass through obstacle. Any time you mount version, di option go switch off. [how playback dey work](../../Docs/SubstepPlayback.md#between-recorded-poses)

Use **Cache → Compare di cache dem…** compare two results for di same cloth. E dey read whole frames normally. Turn on [Compare substeps wey both get](../../Docs/SubstepPlayback.md#compare-shared-substeps) to use di actual samples wey both versions store for di same times. For example, recordings with 6 and 8 substeps both get whole frames and half frames. Di graph fit show you di first time di difference cross di limit and di vertex wey get di biggest difference. E no go change di cache wey you mount.

Compare di whole cloth first. For di simulation output wey you mount, select di vertices wey di grip or support dey use. Click **Use points wey you pick** and compare again to see [local peaks and when values cross di limit](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Di group go still dey when you jump to one peak. Click **Use points wey you pick** again to replace am or **Use whole mesh** to clear am.

Di scene dey store di path under `cache/pyrrha/<jobId>/` from di root of di project. When you move project, carry di whole folder. Each separate job dey publish final `result.json`. For [results for di cloth wey CUDA solve together](../../Docs/Layers.md), keep di group folder and di two cloth folders together. Na di shared `complete.json` dey publish both results. Di attempts wey stop before dem finish dey separate. `pyrCache.outStatus` dey tell you `cache`, `input` or why e fall back to input. If identity or triangle order change, you no go fit mount di cache. See [settings and compatibility for physics jobs](../../Docs/PhysicalJobs.md) for simulation parameters for each version and playback checks. If any file miss or frame no valid, di animated input go show instead.

**Na build for development.** Di ID for each node type na temporary ID. Use only test scenes wey you fit delete later. Before you share di plug-in or assets wey people go keep, get di IDs wey dem assign to you for Maya. Choose project path wey Maya fit open by imself. For some Windows settings, Maya 2022 and di OS dey use different code pages.

## Simulate one cloth

Prepare di [CUDA worker wey you fit choose](../../Docs/CudaDevelopment.md). After **Make cloth**, open Manager and make sure say di CUDA check show one device. Di eight pages na **Set am**, **Materials**, **Wetin hold am**, **Simulation**, **Cache**, **Wrap**, **Output** and **Find error**.

1. Set di range and go to di start frame. Switch playback to input. Na di shape for dat frame go be di first surface. Di starting velocity na zero. Use clean triangles wey get area above zero and wey their vertices follow di same direction round each face.
2. Click **Bind rest frame** for **Set am**. E go ignore wetin you select and keep di vertices wey don fix if di topology no change. For **Wetin hold am**, select some vertices on di cloth and click **Pin di points wey you pick** to hold dem for their world positions from di rest frame. If animated targets or other constraints already dey support di cloth, you fit skip fixing vertices.
3. Each cloth dey start with new physics material. For **Materials**, you fit assign node wey already dey di scene and check which cloth e go affect before you edit am for Attribute Editor. **Make im own copy** dey copy di values and reconnect only dis cloth. Na one operation wey you fit undo. **Save am as…** dey keep copy wey no connect to any cloth. Di presets na values to start with. Dem never calibrate dem with actual measurements. Set di full thickness for di cloth in mm. Di material get mass per area for g/m², stretch parameter for Pa, shear parameter and bending stiffness for N·m. Di solver dey use half di full thickness as di contact radius.

   If you want make di fold stay, pick di material for di list. Try 6/s for **How fast e dey flow**, 30/m for **Yield curvature** and 85° for **Max angle change**. Use Goal fold di cloth, come set keyframes make im strength go down reach zero. If di rate na 0, di cloth go still dey elastic. If you put 0 for **How long flow last**, di natural angles fit change throughout di shot. Enter how long in s di first shaping go last, so di angles go stay after dat. [Bend wey fit stay after you release cloth](../../Docs/PhysicalJobs.md#bending-plasticity) need di patched CUDA build.
4. If you want, pick another animated triangle mesh and use **Make collider**. Di gap for start must pass wetin you get if you add di two contact radii together. For every substep, di worker dey move di contact surface wey fit yield towards di target. E dey check how well di surface follow and how far e dey from di visible mesh for each sample. To check separate samples no fit guarantee say enough space dey between dem. For **Set am**, choose one collider and edit di radius in mm or di friction coefficient. Di normal value na 0.35. Use zero if you no want friction. Untick **E dey on** to leave di model out of di recording without deleting am. **Pick mesh** dey select di input. Normally make **Self-contact** stay on. If di animated hand mesh get plenty small triangles, check di gap between di fingers from start reach end of di shot. If space dey enough, you fit turn am off for only dat hand collider. Cloth contact, cloth self-contact and contact with other colliders still dey work separately. Check how di fingers move through di whole shot before and after simulation.
5. Choose **Simulate cloth · CUDA** for **Simulation**, check am, run am and mount di result wey you want for **Cache**. If you change bending, thickness or any shared parameter, run new simulation to see di new motion. You fit still play di old versions without running dem again. To change frame no go update di version wey you save.

For **Simulation**, **Gravity Y** dey set di up-and-down acceleration for all di cloth for m/s². Di default na -9.81. Put zero if you no want gravity. Turn **Cloth self-contact** off only if e dey OK make cloth pass through imself. Contact with oda objects go still dey on. These settings and di ones for collider no dey change while simulation dey run. Di normal choice for **Preconditioner** na diagonal. For bigger meshes, MAS fit cut down di time wey di solver need, but setup go take more work and some folds fit change. Di list for **Cache** dey show di method wey each result use. Di overlay for **Cache** dey show di radius and friction wey di job record even if di current settings don change. Old versions still dey play. When you check inputs, di old solver settings go show say dem don expire because new recordings also use smaller tolerance for di linear solve. See [physics jobs](../../Docs/PhysicalJobs.md).

Di normal setting for **Simulation → Predict velocity** na **Auto · Big mesh**. Prediction dey run if di simulation get at least 32768 cloth vertices. For two cloth, e dey count di vertices of both together. E no dey count colliders. Use **Make e always dey on** or **Make e always dey off** change di setting for di whole solver group. **Make e always dey off** dey bring back di original way di solver dey work. Prediction need di [patched CUDA build](../../Docs/CudaDevelopment.md#velocity-prediction) and fit reduce how many times di solver repeat di calculation for di same substeps and tolerances. Some folds fit shift. Compare versions for **Cache** before you choose di take wey you want.

One solver dey control di shared range, number of substeps and colliders. Pick di cloth or use di selector for Manager to submit and inspect di one wey you want. Normally each cloth dey run on im own. Use **Run di two together…** for two cloth. Di physics materials no dey affect di shaders wey you use render.

## Start with gravity

After **Bind rest frame**, choose **Simulation → How e start** for di active cloth. **Normal** dey keep di usual start wey no get internal stress, even with fixed vertices, soft targets or stitches. For cloth wey rest on body, try two separate CUDA simulations with di same starting shape, material, motion and gravity.

1. Turn on di collider. For **Contact only**, free di fixed vertices and clear all di soft targets, then turn off stitches. Use dis result wey get contact but no starting stress as reference.
2. Select **No sag**. Use **Check support for start…** check di gaps and select vertices wey fit get support. If self-contact dey on, use **Pick nearest cloth faces** check layers wey near each other. Separate any pair wey get zero or negative margin. Run am again. Di worker dey calculate internal stress once before motion start. E no dey change di starting positions or mass. Free vertices still fit slide, lift or fall when di support move comot.
3. Mount each version for **Cache**. Check **Solver readings** and use **Pick component** for di row wey show di peak. If you change inputs, run **Check di inputs** and simulate again to update di state of di material.

Each separate part need support. For di points where body dey support cloth, make di starting gap pass di two radii wey you add together. Di difference must dey below 0.5 mm. To fit di cloth, di calculation dey use only di force wey push straight out from di surface. E no depend on friction. You fit also choose which vertices you wan fix for **No sag**. For joint simulation, use **Normal**. See [how to set am up, check problems and know di limits](../../Docs/SagFree.md).

When di cloth dey move, new **No sag** simulations dey use implicit integration for di positive parts of di starting stress wey depend on edge length squared. Old **No sag v1** caches still dey play. Run di simulation again to use di new method.

## Manage di fixed vertices

Di **Fixed points** section for top of **Wetin hold am** dey show how many fixed vertices di current cloth get. Click **Pick fixed points** to see dem for Maya. Change di selection and click **Replace with wetin you pick** to replace di whole set. **Free di points** dey free all di fixed vertices. You fit undo both changes. Di rest frame, follow weights and constraint nodes go remain as dem be. If topology change, clear di old set, bind di new rest pose and select vertices again. Run new simulation to see di changes for cache.

For Maya Python, use `cmds.pyrBindRest(cloth=cloth, restOnly=True)` bind only di rest frame, `cmds.pyrSetFixedVertices(cloth=cloth)` replace di set with wetin you select and `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` clear am. So old scripts go still work, di original `pyrBindRest` command still dey bind di rest pose and fix di selected vertices together. Di `noFixed=True` option still dey free all di fixed vertices when e dey bind.

## Make di constraints change as time dey go

Use di **Wetin hold am** page or **Pyrrha > Create Constraint**. Select vertices on di cloth, then choose di type.

- **Pin · Pin wey stretch** dey start with strength 1 and keep di points near di world positions where dem dey when you create am. Fixed vertices for **Wetin hold am** get priority.
- **Attach · Join am** dey start for 1. **Grab · Hold am** dey start for 0. For either one, select locator, transform or joint wey no get other instances and click **Use wetin you pick**. Even if you pick di target for another time, di binding dey use di target transform for di frame when you create di constraint. Each vertex dey keep im own offset. If valid old cache dey show, na di pose wey you see go supply di bind positions. For Grab, **Grip stiffness multiplier** dey multiply di stiffness for only dis pull from 1 to 4. Higher value fit make di cloth stretch more and spring back harder. Choose [how to release di cloth](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) for **Pull am, release am…**. Quadratic and cubic fades dey reduce di pull earlier. **Symmetric fade (S-curve)** dey change strength slowly near di two ends and fastest for middle. Check how di cloth spring back after you release am. Normally keys wey come later fit pull again. If na final release, choose **Keep am for zero till F…**. Di change go reach di end of di simulation. Check di interval before you allow replacement again. Undo go bring di old keys back. Simulate again to see di new motion.
- **Goal** dey follow separate animated triangle mesh by matching vertex IDs. Select cloth vertices, create Goal, select di mesh and click **Use wetin you pick**. Make sure say di vertex IDs and di order of di triangles match exactly. For every substep, e dey use di target world positions directly without bind offset. Use one Goal per shape with im own painted weights and strength keys. Where soft targets overlap, their effects dey add together. Green lines point to di target vertices.
- **Surface · Join for surface** dey follow separate animated triangle mesh even if di topology different. Create am on selected cloth vertices, then use **Use wetin you pick** pick di mesh. Di first gap go stay. Adjust **Offset for normal** in mm if you need am. If **Radius wey e fit slide** na 0, di target na di bound point. If di value pass zero, na di radius in mm wey di point fit slide for di plane of di triangle wey you bind am to. Green rings dey show where di soft force go begin pull am back. Use small radii for curved surfaces and add separate collider for contact. [How cloth dey attach and slide on surface](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Support for one side** dey start for 0. Pick rigid control. Make sure say im local +Y axis point towards di free side. As di control move and turn, di height for each bound point dey follow am. Di cloth still fit move sideways or lift comot. Use **Pull am, release am…** increase di strength gradually as e enter di pose, then hold am till di last frame. Check di outline and use separate collision geometry for contact. [How to support hem wey dey move](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Follow di input** dey drive di area wey you select from di animated input mesh. Fill di selection or di whole cloth with weights and set di strength.

Use **Pause di force** for Pin, Attach, Grab, Goal, Surface or Hold to record every step with zero strength. Di animation curve, weights, target motion and contact go stay as dem be. Di field wey fade dey show di value wey you save. Untick di box to bring am back. Check input again and run new simulation for each comparison. Di switch dey save as `pyrConstraint.muteStrength` and you fit undo am. E dey affect di whole recording. To release when you reach one particular frame, use di curve.

Use **K** set strength key. If strength don get animation, to change di value for Manager go add key for di current frame. Use Maya Graph Editor to shape di curve. When strength reach zero, di target go release di cloth and di cloth go keep di velocity wey simulation give am. Static weights and strength for each sample dey inside [0, 1]. When you multiply dem, di answer dey scale di energy of di soft position constraint. If several targets dey affect one point, their effects dey add together. Check di tracking error for each one inside `drives.csv`. Di solver dey take sample for each substep. If triangle order change, bind again and set new weights. To paint with brush or edit curve no dey start simulation.

### Sew di cloth pieces and open di seam

Open **Wetin hold am → Stitch · Join cloth** or **Pyrrha > Create Constraint > Stitch…**. Select one open chain of edges and click **Save side A**. Select di second chain and click **Join am to B**. For one tack, use one vertex for each side. Normally di number of points for both sides must match. If e different, turn on **Match by arc length** before you create di seam. Make di two sides no share vertices. Check di blue lines for **Find error**. If dem cross, use **Turn side B around**.

Thread fit only pull. Di unit for **Slack length** na mm. If self-contact dey on, e go take di cloth thickness into account. **Delay** dey count from when di solver start. **Tighten** dey control how di stitches tighten and **Zip** dey spread am along di seam. If **Zip** dey below zero, di order go reverse. Set **Hold** above zero to open di seam dat number of frames after e close. Zero go keep di seam closed. Di mesh dey keep di original topology. Simulate again after you edit. For seam between two cloth, use **Run di two together…**. Make di bending plasticity match, turn on self-contact for both cloth and start with **Normal**. See [stitch settings and command](../../Docs/PhysicalJobs.md#stitching).

### Show di constraints as you dey play am back

For **Find error**, turn on **Show wetin hold am** for di active cloth. Use standard Viewport 2.0 panel. You fit change tabs, change selection or play di timeline without entering paint tool.

- Red dey mark fixed vertices. Dem get priority over soft constraints.
- Yellow dey mark where di Pin vertex dey now. When e move comot from di world position where you bind am, orange cross go mark dat old point. Broken yellow line go connect am to di vertex.
- For Hold, green lines dey show how far di point fall below di height wey you set along local +Y.
- Green dey mark Grab and Attach. Solid green lines join di vertices wey dey show to their current targets, including di bind offsets. Broken line run from di weighted centre of di targets to di controller origin. If both ends dey di same place, no line go show.
- If weight pass zero, marker go show. How bright e dey depend on weight times current strength. Dim marker wey empty for middle mean say strength na zero. Groups wey pack together dey use small dots and hollow diamonds. Use **Paint di weights** check one channel or di input follow map.

Di overlay dey read di live settings on di simulation mesh wey dey show. After you change constraints, simulate again and mount new cache to update di motion. Di overlay dey skip panels wey get another render override. E dey close with Manager and reset when you open or create scene.

### Check or update how dem bind am

Choose Pin, Attach, Grab or Hold for **Wetin hold am**. Use **Go bind frame** go back to di frame where you bind am. Select di input animation or mount cache wey fit di work, then click **Check di bind**. Check di source, sample frame and substeps. If di time match when dem record one sample, na di pose for dat sample you go see. Between two samples, di cloth normally dey keep di pose of di previous substep. For ordinary cache, na di last whole frame e dey keep. If blending dey on, check both source times and their mix before you use di pose wey dey show. Cache from earlier simulation fit still help if na dat particular pose you want.

Di table dey show di distances in mm from di world positions wey you save to di cloth wey dey show, including di vertex wey change pass. RMS dey use painted weights except for di row wey cover di whole cloth. Di last two rows dey compare di pose wey dey show with di current targets and di new ones wey you dey consider, before strength enter di calculation. If you change di controller for bind time, offset fit still remain after you update di points. Pick di target again only if you want replace di inverse matrix too.

**Update bind positions** dey replace all di positions for dis constraint, including points wey get zero weight now but wey you fit paint later. Di original bind time, target, weights, strength keys and mounted cache no change. For Maya, undo and redo go bring back di two sets of positions. Dis edit fit change folds and contact. Run separate version to compare di motion.

For script, read di JSON wey `cmds.pyrRebindConstraint(constraint=node)` return. Check di measurement, then pass di `token` as di `confirm` argument to di same command for di same frame. E go check di data again before e edit am. If di preview no match di current data again, inspect am again.

## Check di result or why e fail

Di quality selector dey change only how many substeps dey each frame. E dey keep di values wey you set by yourself. You fit edit di same attribute for Attribute Editor. If simulation fail, Manager dey identify di type of failure if e know am. If di original scene IDs still valid, you fit jump to di time and object wey di report mention. Di old cache go still dey mounted.

For **Cache**, select physics version and click **Solver readings** to read di contact and drive tables if dem dey. You go see di biggest tracking errors, smallest gaps after you subtract contact radii, how much area e cover and when e release. Compare weighted rest area and area-weighted RMS for meshes wey get different densities. Select di peak error or di weight wey you paint for am and use **Pick component** find di vertex. Old tables fit no get di [columns for area and weight](../../Docs/PhysicalJobs.md#drive-coverage). For Hold, di measurements show [how far di cloth slide along di surface and how far e lift comot](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) relative to di moving target. You fit find each positive peak separately. Old tables fit no get these measurements. Use **Range to measure** to check only di hold or release. If one channel get both partial and full strength, di table go show separate peak for di full-strength part. For joint version, open **Gap between di two… → Drives for each cloth…** to find di original vertex for either cloth. Na separate samples from di solver be these. To jump to subframe no dey create new frame for cache. Treat CSV files as diagnostic records wey dey separate from how you verify di position cache. New physics jobs wey get colliders include [contact recording](../../Docs/ContactRecording.md) with target positions and di ones wey di solver observe for whole frames.

For **Cache**, use **See colliders** to check di version **wey you don mount** for Viewport 2.0. Di version on di button go tell you which recording e be. Pick collider and whole frame. Magenta dey show di animation as di job sample am. Cyan dey show di surface wey di solver calculate. Yellow lines dey show di difference from target to di position wey di solver get. You fit make di lines longer. Both surfaces and di biggest value wey di report show in mm still get their real scale. For dual mode, each edge dey split between di two surfaces. Use **Only di peak** to see only di biggest vector. Press **Q** to leave. If contact data miss or spoil, di cloth result still valid.

## Paint weight map

Use **Pyrrha > Paint Weights** pick **Follow di input** or one constraint for di active cloth. Each entry get di node name and any target wey connect to am. You fit also use **Paint di weights** for di **Wetin hold am** page. Di tool dey show weights with shades of grey for di simulation output inside Viewport 2.0 while you dey work. E no dey change mesh colour set, material or construction history.

- Di outer ring dey show radius in cm. Inside di inner ring, di brush get full opacity. Di effect dey reduce along mesh edges from di triangle wey you touch. Use **Only points wey you pick** to edit only vertices wey you select on dis cloth before you enter di tool.
- Choose replace, add with positive or negative values, or smooth. For each vertex, one stroke dey use di biggest coverage. If you move slowly, di brush no go apply di same dab over and over.
- Drag to preview, then release to save one stroke wey you fit undo. **Esc** dey cancel di stroke wey you never finish. **Q** dey close di tool and restore di selection. Switch channels for Manager. After you change weights, check di old cache again. When you start capture, di tool go close too.
- Na only di simulation output you fit pick. Isolate di object so other geometry for di scene no go block am.

## Wrap di mesh wey you wan show

Select independent polygon mesh and bind am to cloth with `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Di result dey use di vertex order, UVs, shading groups and animation from di target. Di mapping for each vertex dey fixed from di start of di simulation. Always check di gap on di final mesh. See [How to wrap separate display mesh for Maya](../../Docs/MayaWrap.md) for commands, limits and validation.

## Export how di shape dey change frame by frame

Use **Pyrrha > Export Deformation…** or di **Output** page for Physics Manager. Export di cloth wey get mounted cache or di display shape with stable polygon and UV indexes, triangulation for each sample, transforms and optional bind input. See di [guide for di sequence](../../Docs/Sequence.md) for Maya commands, rules to check di result, binary layout and di standalone Python reader. Di [guide for Alembic](../../Docs/Alembic.md) explain how to convert and read di result back separately with di Python interpreter wey follow Maya 2022 or 2025. Use `Tools/Preview-Alembic.ps1 -MayaVersion 2022` or `Tools/Preview-Alembic.ps1 -MayaVersion 2025` check one verified delivery or put two side by side without loading di Pyrrha module for Maya.

## Test shot wey lift di edge of di cloth

Once you install di native worker, set `MAYA_MODULE_PATH` to di staging folder and `PYRRHA_TEST_PROJECT` to project wey you fit discard after di test. Run `Tests/Maya/hem_demo.py` with mayapy for Maya 2022 or 2025. Di script go build skinned jersey, torso and animated proxy for di palm. Normally each run dey create four binary scenes under `scenes/HemLift_<id>` and matching folder for `data` with di job list and measurements. Di standard test dey use 30 fps, six substeps per frame and body drive strength ratio of 4000. These settings na for dis scene.

For frame 87, compare di lift scene with di scene wey di release happen later. For di third version, na only di area wey brush cover change. Di script dey check shared targets for every substep, motion after release, contact tracking, frame checksums and playback after e open di scenes again. Run `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` or `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` to get di matching viewport images. Use di same command with `-Suite ContactView` for di four-scene demo to test display, how to isolate failure and cleanup.

To use denser mesh, add `--segments 4 --pair` when you call mayapy. E go divide each edge of di rest shape into four parts. Di normal profile get 12462 vertices. E go run di free version and di lift version. Use `--method mas` choose MAS for all di versions of one new demo. Di original cloth vertices dey keep their IDs. You fit compare di inputs because e dey track which triangle each new triangle come from, interpolate skin and collar weights and keep separate indexes for UVs. E dey check di brush on each new surface after di cloth settle. Check di coverage before you compare motion. If nvidia-smi dey available, di time report go show samples of memory use **for di whole device**.

Run `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` with separate Python installation wey get [NumPy](https://numpy.org/). Di optional analysis dey compare di independent simulations. E dey also use only di dense result measure how points inside one coarse triangle move. Dis project no dey distribute NumPy or load am for Maya.

## Other checks wey you fit run

- Worker contract tests dey use separate Python 3.7+ interpreter with di standard library. If you build with `-DBUILD_TESTING=OFF`, you no need am.
- Di optional program `ClearanceProbe <job directory> <new.csv> [stride]` dey measure contact distances for whole frames wey you save if both surface streams dey. E dey check each pair of triangle IDs wey e get back separately.
- Maya tests dey create temporary subprojects. CTest dey check scene graph, sampling, how to handle failure, how to run tasks without waiting and how to read any frame directly.
- For di optional GUI test, open fresh PowerShell process and run `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` or `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. E go start and close im own Maya session. Repeat with `-Scale 1.5` to check display wey you scale up. Use `-Suite Languages` check all panel languages, narrow layouts and preferences wey you save. Use `-Physics -Suite Environment` test gravity, contact controls and comparison with di recorded settings. Add `-Physics` to di full suite to include CUDA and contact playback. Add `-Suite Paint` to check actual Viewport 2.0 input, overlay and large meshes. Logs and screenshots dey stay inside di test project.
- Run `Tests/Maya/benchmark.py` with mayapy for Maya 2022 or 2025 and put di module wey you prepare on `MAYA_MODULE_PATH`. You fit pass di name of new JSON file for di report as extra argument. Di test dey time di diagnostic path for 100000 points including host I/O.

## How dem arrange di source code

- `Source/CPP/PyrrhaCore` get di C++ code wey both builds dey share. E no depend on di host.
- `Source/CPP/PyrrhaWorker` na standalone program wey dem build without Maya.
- `Source/CPP/PyrrhaBake` dey handle inspection with CPU, linear PNG output and batch verification.
- `Source/CPP/PyrrhaUipc` na optional C++20 adapter for native CUDA simulation.
- `Source/CPP/PyrrhaMaya` na Maya SDK adapter wey dem build without solver libraries.
- `Source/Python/pyrrha_physics` and `Source/MEL` get Maya scripts and templates.
- `Packaging`, `cmake` and `Tests` na for packaging di module, build rules and checks.

## Code wey come from other people

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) come as one header file. Di build dey install di [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) inside di licenses folder of di module.

For di optional CUDA worker, di project dey use one fixed version of [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) as Git submodule. Run dis command to get dat exact source.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Di module wey you prepare no include libuipc. Di [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) and terms for individual files from di original project still apply to dat source. Dis include MPL-2.0 for di eigensolver wey come from Eigen. Maya SDK na separate dependency.
