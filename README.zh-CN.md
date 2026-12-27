# PyrrhaPhysics

[English](README.md) | [日本語](README.ja.md) | 简体中文

PyrrhaPhysics 是开源的 GPU 加速物理解算框架，用于高精度布料动画和离线制作。

Maya 2022 模块采集动画，交给独立的 Worker 处理，校验结果后从工程相对路径回放缓存。诊断模式用已知位移验证整个流程。默认的两项构建均无需 CUDA 或物理库。

## 在 Windows x64 上构建

准备 CMake 3.21 或更高版本以及 Visual Studio 的 C++ 桌面开发工具。在仓库根目录打开 PowerShell。

### 1. 独立 Worker（Visual Studio 2022）

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya 模块（Visual Studio 2019，v142）

安装 Maya 2022，准备 SDK 头文件和导入库。如果安装在其他位置，请先在当前终端设置 `MAYA_LOCATION`。

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

冒烟测试用 `mayapy` 加载、卸载并重新加载插件，核对插件与已安装 Worker 的版本。要使用已有工程，配置 `maya2022` 时传入 `-DPYRRHA_TEST_PROJECT="<project root>"`。工程根目录必须包含 `workspace.mel`。

交互使用时，在启动 Maya 前将 `build/stage` 加入本次会话的 `MAYA_MODULE_PATH`，然后在 Maya 脚本编辑器的 Python 页执行以下代码。

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

加载 `PyrrhaMaya` 后，其他工具可通过 Python 的 `maya.cmds.pyrrha_physics_tools()` 或 MEL 的 `pyrrha_physics_tools;` 打开或聚焦面板，两条命令都不接收参数。

也可执行 `./Tools/Open-Maya2022.ps1 -Project "<project root>"`，在隔离会话中打开模块和面板。添加 `-Scene "scenes/example.mb"` 可打开工程中的可信场景，`-Check` 可在独立进程中验证加载并退出。
场景中有对应的相机变换节点时，可加 `-Textured -Camera PortraitCam` 直接查看带贴图的指定机位。通过 `-Language zh`、`ja` 或 `en` 选择本次会话的面板语言。
加 `-Frame 60` 可直接查看第 60 帧，帧号须为场景播放区间内的整数。
场景内有灯光时，添加 `-SceneLights` 可让视口使用场景灯光。
使用 Maya 2022 默认色彩配置时，深色面料可加 `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35`，仅调整当前视口。

插件会在 **Custom** 工具架上添加红色 **Pyrrha** 图标，保留当前工具架选择。点击图标与使用 **Pyrrha > Physics Manager** 效果相同。如果删除了 Custom 工具架，请从菜单进入。

#### 面板语言

打开 **Pyrrha > Physics Manager**，在右上角选择 **English**、**日本語** 或 **简体中文**。首次打开跟随 Maya 界面语言，其他语言环境使用英文。Maya 会记住选择。面板变窄时会缩短标签或显示页面选择框。将鼠标悬停在短标签上可查看全名。

此设置用于管理器的八个页面。Maya 菜单、属性编辑器、独立工具和 Worker 原始消息可能使用其他语言。场景名称、命令和缓存路径不变。

### 3. 可选的原生 Worker

独立 C++20 解算器、CUDA 测试和开发用安装步骤见 [CUDA 开发构建](Docs/CudaDevelopment.md)。仅使用 CPU 的[运动检查工具](Docs/Motion.md)可测量已发布缓存的停稳情况和后段运动，支持指定输出顶点。

### 4. 姿势贴图

挂载物理解算结果后，选择 **Pyrrha > Bake Pose Maps…**。独立构建会安装 [PyrrhaBakeWorker](Docs/PoseBaking.md)，可针对匹配的低模检查选定姿势，烘焙切线空间法线、风险遮罩并测量表面偏差。

检查后点 **单帧拟合…** 调整独立低模。[静态拟合](Docs/PoseFit.md)会检查采集目标、自接触间距和拟合误差。复核最大误差后确认安装，可在 Maya 中撤销生成的混合变形。[连续拟合](Docs/FitClip.md)逐帧独立拟合，可发布和回放。可选的运动检查保留整帧拟合，并检查采样姿势之间与目标及非相邻布面的间距。使用 **连续拟合与预览…** [拟合帧段、重开片段或预览](Docs/FitClip.md#motion-preview-in-the-manager)，不覆盖低模动画。使用 **连续贴图…** [烘焙并预览序列](Docs/ClipMaps.md#maya-window)。材质连接到独立预览，可一步撤销。

准备两张以上 RGB16 贴图后，打开 **Pyrrha > Normal Atlas…**，[选择中立姿势](Docs/NormalAtlas.md#maya-window)，检查图层并输出核验过的混合法线和风险贴图序列。在原工程的空场景中也可操作。导出纹理从 0001 编号，清单记录场景帧与文件编号的对应关系。参见[文件节点的时间设置](Docs/NormalAtlas.md#timing-a-maya-file-node)。

## 运行数据诊断

加载模块，在 Y 轴向上的工程中选择一个可编辑、非实例化的三角网格，使用 **Pyrrha > Create Cloth**。原动画保留在中间输入形状上，结果形状共用同一变换节点。**Pyrrha > Physics Manager** 显示场景关系、帧段和缓存列表。属性编辑器和面板修改同一个解算器节点。

1. 打开**运行**，设置包含首尾的整数帧段，点击**检查**。
2. 点击**运行诊断**。Maya 分批采样，结束时恢复时间和选择。Worker 从起始帧算起，每过一帧沿世界 Y 轴增加 1 cm，不修改源网格。
3. 在**缓存**中挂载所选版本。可切换输入与缓存，也可撤销挂载。拖动时间滑块不会启动 Worker。**核对输入**会重新采样并比较哈希值，不创建任务。

同一个解算器上的两件衣服可在**运行**的 CUDA 模式下[检查起始间距并联合解算](Docs/Layers.md#maya-2022)。在**缓存**中成对挂载，查看最近接触的双方。

场景记录工程相对路径 `cache/pyrrha/<jobId>/`。迁移时保留整个目录。单件任务以 `result.json` 发布结果。[联合 CUDA 结果](Docs/Layers.md)需保留组目录和两个衣件目录，由共享的 `complete.json` 同时发布。中断的任务单独保留。`pyrCache.outStatus` 返回 `cache`、`input` 或回退原因。身份或三角形顺序改变会阻止挂载。版本参数和回放检查见[物理任务与兼容性](Docs/PhysicalJobs.md)。缺失文件或无效帧会回退到输入动画。

**开发版限制**　节点类型 ID 为临时值。请仅使用可丢弃的场景，分发插件或长期保存资产前须取得正式 Maya ID。使用 Maya 能打开的工程路径，部分 Windows 环境下 Maya 2022 与系统代码页不同。

## 解算布料

安装[可选 CUDA Worker](Docs/CudaDevelopment.md)。创建布料后，确认面板检测到 CUDA 设备。八个页面分别是配置、材质、约束、运行、缓存、回绑、输出和调试。

1. 设置帧段，回到起始帧，切换到输入动画。此时的形状定义初始表面，初速度为零。网格应由绕序一致、无退化的三角形组成。
2. 在**配置**中点击**绑定静止帧**。此操作忽略选区，拓扑不变时保留固定顶点。在**约束**中选择部分顶点，点击**固定所选顶点**，使它们保持静止帧的世界位置。如果已有动画目标或其他约束支撑衣服，可跳过固定。
3. 每件新布料都有独立的物理材质。**材质**页可分配场景中已有的节点，在属性编辑器修改前查看受影响的衣件。**仅此件独立**复制数值并只重新连接当前衣件，可一步撤销。**另存为…** 保留未分配的副本。预设仅提供未经实测标定的起始值。完整厚度在布料节点上以 mm 设置，接触半径为厚度的一半。面密度（g/m²）、拉伸（Pa）、剪切和弯曲（N·m）属于材质。
4. 可选择独立的动画三角网格，点击**创建碰撞体**。给双方半径之和留出间距。每个子步通过软约束使碰撞表面跟随目标，检查跟随误差和可见网格间距。离散采样无法保证采样点之间的间距。在**配置**中调整接触半径（mm）和摩擦系数（默认 0.35，0 表示无摩擦）。取消**启用**会跳过采集并保留模型，**选择模型**可定位输入。**自身碰撞**默认开启。若动画手模的网格很密，且已确认手指在整个动作中没有互穿，可以只关闭这个碰撞体的自身碰撞。布料自碰撞、布料和手的接触、手和其他碰撞体的接触仍由各自的设置控制。解算后还应检查实际碰撞表面与手指的偏差。
5. 在**运行**中选择**布料解算 · CUDA**，检查并解算，再到**缓存**挂载结果。修改弯曲、厚度或共享参数后，需要重新解算才能更新运动。旧版仍可回放，切帧不会重算。

**重力 Y** 以 m/s² 设置共用竖直加速度，默认 -9.81，设为 0 可关闭。允许布料自穿插时才关闭**本件自碰撞**。外部碰撞仍有效。这些设置与碰撞体参数在一次解算中保持不变。**预条件器**默认为对角。MAS 在较大网格上可能加速求解，但准备成本较高，褶皱也可能变化。缓存列表记录各版本的方法，视口显示解算时的半径和摩擦。旧版可回放，新采集采用更严格的线性求解容差，因此核对时旧设置可能被标为已过期。详见[物理任务](Docs/PhysicalJobs.md)。

同一解算器共享帧段、子步数和碰撞体。选中衣件或用面板下拉框指定当前布料。默认单独解算，需要相互碰撞时使用**联合解算两件…**。物理材质不影响渲染着色器。

## 在重力下保持穿衣造型

**绑定静止帧**后，在当前衣件的**运行 → 起步方式**中选择。**常规**沿用无应力起步，需要固定顶点或软目标。靠身体承托的衣服可以保持初始造型、材质、动画和重力相同，分别做两次 CUDA 解算。

1. 启用碰撞体，清除固定顶点和所有软目标，选择**仅接触**，取得无初始应力的对照版本。
2. 改为**无下坠**，打开**初始承托检查…**查看间隙、定位候选点。开启自碰撞时，可用**选择衣服自身最近面**检查相邻褶层。先分开余量小于或等于零的面，再解算。Worker 在推进前反求一次内部应力，保留初始位置和质量。自由点仍可滑动、被提起，失去承托后仍会下落。
3. 到**缓存**分别挂载，打开**查看解算指标**，选中峰值行可**定位网格元素**。改动输入后用**核对输入**检查，重新解算才会更新应力。

每块分离的布都需要承托。靠身体支撑时，在能托住衣服的部位，让起始距离大于双方半径之和，净余量小于 0.5 mm。反求只计单向法向支撑，不预支摩擦力。无下坠也允许显式固定点。两件联合解算仍用常规起步。详见[设置、诊断与限制](Docs/SagFree.md)。

新解算在运动中对初始应力里系数为正的边长平方项做隐式积分。标有**无下坠 v1** 的旧缓存仍可回放。重新解算后才会使用新的积分方法。

## 管理固定顶点

**约束**页顶部的**固定顶点**显示数量。点击**选中固定顶点**检查集合，调整选区后点**用所选顶点替换**，或用**清除固定**全部释放。两种编辑都可撤销，保留静止帧、跟随权重和约束节点。拓扑改变后先清除旧集合，重新绑定静止帧，再选择顶点。重新解算后缓存才反映变化。

Maya Python 中，`cmds.pyrBindRest(cloth=cloth, restOnly=True)` 仅绑定静止帧，`cmds.pyrSetFixedVertices(cloth=cloth)` 用选区替换集合，`cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` 清除集合。兼容旧脚本的 `pyrBindRest` 默认同时绑定和固定选区，`noFixed=True` 在绑定时清除固定。

## 给约束添加动画

选择布料顶点，从**约束**页或 **Pyrrha > Create Constraint** 选择类型。

- **Pin** 初始强度为 1，将点柔性保持在创建时的世界位置附近。固定顶点优先。
- **Attach** 初始强度为 1，**Grab** 为 0。选择非实例化的定位器、变换节点或关节，点击**使用当前选择**。无论何时拾取，都使用创建帧的目标变换，逐点保留偏移。显示有效旧缓存时使用当前可见姿势绑定。
- **跟随输入**使用输入网格动画驱动选定区域。对选区或整件填充权重，再设置强度。

选中 Pin、Attach 或 Grab 后，勾选**暂停施力**，该约束在整段采集时按零强度处理。灰色强度框仍显示原曲线值，权重、目标运动和碰撞保持原样。取消勾选即可恢复。开关保存在 `pyrConstraint.muteStrength`，支持撤销。对照时重新核对输入并解算。只想在某一帧松手时，给强度曲线打键。

按 **K** 给强度打键。已有动画时，在面板修改强度会在当前帧设置关键帧，可在 Maya 曲线编辑器调整。强度为 0 时释放目标并保留模拟速度。静态权重和采样强度的范围均为 [0, 1]，两者乘积缩放软位置约束能量。作用于同一点的多个目标会叠加，可在 `drives.csv` 中检查各目标的跟随误差。解算器按子步采样。三角形顺序变化后需要重绑并重新设置权重。绘制或编辑曲线不会自动启动解算。

### 在回放时显示约束

在**调试**中启用**在视口显示约束**。使用标准 Viewport 2.0 视口。无需进入绘制工具即可切换页面、改变选择和播放时间线。

- 红色标记固定顶点，优先于软约束。
- 黄色标记 Pin 当前顶点。顶点偏离绑定位置时，橙色十字标出固定点，黄色虚线连接二者。
- 绿色表示 Grab 和 Attach。实线连到包含绑定偏移的目标位置，虚线从这些目标的加权中心连至控制器原点。端点重合时不画线。
- 正权重产生标记，亮度由权重和当前强度的乘积决定。暗色空心标记表示强度为零。密集区域使用小点和空心菱形。**绘制权重**可单独检查通道或跟随图。

叠加显示读取当前解算网格的实时设置。编辑后重新解算并挂载新缓存以更新运动。启用了其他渲染覆盖的视口会被跳过。关闭面板时叠加显示随之关闭，新建或打开场景时重置。

### 检查或更新绑定

在**约束**中选择 Pin、Attach 或 Grab，点击**到绑定帧**。切换至输入或挂载合适的缓存，点击**检查绑定**，核对来源、采样帧和子步数。非整数时刻显示前一整帧。若所需姿势来自旧缓存，也可使用该版本。

表格以 mm 列出保存的世界位置与当前布面的距离及最大偏差顶点。除整件等权外，RMS 使用绘制权重。最后两行在应用强度前比较当前和拟更新的目标与布面。绑定时刻的控制器动画改变后，更新布点仍可能存在偏移。仅在需要替换逆矩阵时重新拾取目标。

**确认更新布点**会替换全部位置，包括将来可能绘制的零权重点。原绑定时间、目标、权重、强度关键帧和已挂载缓存保留。Maya 撤销和重做可恢复两组位置。褶皱和接触可能改变，请另算一版比较。

脚本可读取 `cmds.pyrRebindConstraint(constraint=node)` 返回的 JSON，复核后在同一帧将 `token` 传给同一命令的 `confirm` 参数。命令会再次检查，过期的预览须重新检查。

## 检查结果或失败原因

质量预设只改变每帧子步数，保留自定义值，也可在属性编辑器修改。解算失败时，面板识别已知原因。若场景对象身份仍有效，可跳到问题时刻并定位对象。原缓存继续挂载。

在**缓存**中选择物理版本，点击**查看解算指标**，读取可选的接触和驱动表。指标包括最大跟随误差、扣除接触半径后的最小间距、覆盖率和释放时刻。子帧测量来自离散求解样本，跳转不会生成缓存帧。CSV 是独立的诊断记录。带碰撞体的新物理任务还包含记录整帧目标和实际位置的[接触记录](Docs/ContactRecording.md)。

**查看碰撞体**在 Viewport 2.0 显示已挂载版本，按钮上标明版本。选择碰撞体和整数帧，粉色为录制的动画目标，青色为求解代理，黄色线段表示可放大的偏差。两个表面及以 mm 报告的最大值保持真实尺度。双显时每条边分成两段。**仅最大值**只显示最大向量。按 **Q** 退出。接触记录缺失或损坏不影响布料结果。

## 绘制权重图

从 **Pyrrha > Paint Weights** 选择当前衣件的跟随输入或指定约束。条目列出节点名及已连接的目标。也可用**约束**页的**绘制权重**。工具在 Viewport 2.0 上临时叠加灰度权重，保留网格颜色集、材质和构建历史。

- 外圈表示半径（cm），内圈为完全不透明区域。衰减从命中三角形沿网格边传播。**仅选中顶点**将操作限制在进入工具前选中的顶点。
- 可选替换、带正负值的加减或平滑。每笔取各顶点最大的覆盖率，慢速拖动不会反复叠加。
- 拖动预览，松开提交一次可撤销的笔划。**Esc** 取消当前笔，**Q** 退出并恢复选择。面板中可切换通道。修改后重新核对缓存。开始采集也会退出工具。
- 仅在解算输出上拾取。可隔离对象以避免其他几何体遮挡。

## 回绑显示网格

选择独立多边形网格，执行 `cmds.pyrBindWrap(cloth="Jersey_Cloth")` 绑定到布料。结果保持目标的点序、UV、着色组和动画。逐点对应关系在解算起始帧固定。务必检查最终网格的间距。命令、限制和验证见[回绑独立显示网格](Docs/MayaWrap.md)。

## 输出变形序列

使用 **Pyrrha > Export Deformation…** 或面板的**输出**页。导出已挂载布料或显示形状，保持多边形和 UV 索引稳定，包含采样三角化、变换及可选的绑定输入。[序列指南](Docs/Sequence.md)说明 Maya 命令、检查规则、二进制格式和独立 Python 读取器。[Alembic 指南](Docs/Alembic.md)介绍使用 Maya 2022 自带的 Python 转换并独立回读。可用 `Tools/Preview-Alembic.ps1` 并排检查一到两个验证过的交付结果，无需加载 Pyrrha 模块。

## 掀衣摆验收镜头

安装原生 Worker，将 `MAYA_MODULE_PATH` 指向安装目录，`PYRRHA_TEST_PROJECT` 指向可丢弃的工程。用 Maya 2022 的 mayapy 执行 `Tests/Maya/hem_demo.py`。脚本生成蒙皮上衣、躯干和动画手掌代理，默认在 `scenes/HemLift_<id>` 写入四个二进制场景，在 `data` 的同名目录保存任务列表与测量结果。该场景默认使用 30 fps、每帧 6 个子步和 4000 的身体驱动强度比。

在第 87 帧比较提起和延迟释放场景。第三个变体仅改变笔刷覆盖范围。脚本检查各子步的共同目标、释放后的运动、接触跟随、帧校验和以及重开场景后的回放。运行 `Tests/Maya/run_gui.ps1 -Project "<project root>" -Suite Hem -Demo HemLift_<id>` 获取视口图像。四场景示例可将套件改为 `-Suite ContactView`，检查显示、故障隔离和清理。

增加 `--segments 4 --pair` 将静止形状的每条边分成四段，默认得到 12,462 个顶点，运行自由和提起两个变体。加 `--method mas` 可让新示例的所有变体使用 MAS。原顶点保留 ID，通过三角形来源、插值蒙皮和领口权重及独立 UV 索引保持输入可比。笔刷在每个新表面停稳后计算，比较运动前先检查覆盖范围。若有 nvidia-smi，计时报告会采样整块设备的显存用量。

在另装了 [NumPy](https://numpy.org/) 的 Python 中运行 `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>`，比较独立解算，并仅用加密结果测量粗三角形内部运动。本项目不分发 NumPy，也不在 Maya 中加载它。

## 其他验证

- Worker 契约测试使用独立的 Python 3.7+ 标准库。`-DBUILD_TESTING=OFF` 时无需该解释器。
- 可选的 `ClearanceProbe <job directory> <new.csv> [stride]` 在两种表面数据流都存在时测量整帧接触距离，逐对检查返回的三角形 ID。
- Maya 测试建立临时子工程。CTest 覆盖场景图、采样、失败处理、异步执行和随机访问。
- 在新 PowerShell 中执行 `./Tests/Maya/run_gui.ps1 -Project "<test project>" -Scale 1`，脚本自行启动和关闭独立 Maya。使用 `-Scale 1.5` 检查缩放，`-Suite Languages` 检查三语、窄布局和偏好保留。`-Physics -Suite Environment` 测试重力、接触与记录设置比较。完整套件加 `-Physics` 可覆盖 CUDA 和接触回放。`-Suite Paint` 测试真实视口输入、叠加显示和大型网格。日志和截图留在测试工程。
- 使用 Maya 2022 mayapy 运行 `Tests/Maya/benchmark.py`，将安装目录加入 `MAYA_MODULE_PATH`，可传入新 JSON 报告路径。测试包含宿主 I/O 的 100,000 点诊断流程。

## 源码布局

- `Source/CPP/PyrrhaCore` 提供两种构建共用的宿主无关 C++ 代码。
- `Source/CPP/PyrrhaWorker` 是无需 Maya 的独立程序。
- `Source/CPP/PyrrhaBake` 负责 CPU 检查、线性 PNG 输出和批量验证。
- `Source/CPP/PyrrhaUipc` 是可选的 CUDA 求解 C++20 适配层。
- `Source/CPP/PyrrhaMaya` 是不链接解算库的 Maya SDK 适配层。
- `Source/Python/pyrrha_physics` 和 `Source/MEL` 存放 Maya 脚本与模板。
- `Packaging`、`cmake` 和 `Tests` 分别包含模块打包、构建规则和测试。

## 第三方源码

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) 以单头文件形式引入，其 [MIT 许可证](Source/CPP/ThirdParty/nlohmann/LICENSE.MIT)安装在模块的 licenses 目录中。

可选 CUDA Worker 通过 Git 子模块固定 [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1)。执行以下命令获取固定版本。

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

安装的模块不捆绑 libuipc。源码仍适用上游 [Apache-2.0 许可证](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE)、[NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) 和各文件的具体条款，包括源自 Eigen 的特征值求解器适用的 MPL-2.0。Maya SDK 为外部依赖。
