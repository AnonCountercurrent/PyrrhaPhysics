"""Manager messages keyed by the original Simplified Chinese UI strings."""

# Each entry contains English and Japanese, in that order.
MESSAGES = {
    "按弧长匹配 · 允许点数不同": (
        "Match by arc length",
        "弧長で対応 · 頂点数不問"),
    "按创建时的边长比例缝到对侧线段。两侧都需要至少两个点。": (
        "Match chains with different vertex counts by relative arc length at creation. Select at least two vertices on each side.",
        "作成時の長さの比率で相手側の辺に縫い付けます。両側とも 2 頂点以上が必要です。"),
    "弧长匹配需要两条边链。缝单点时请关闭此选项。": (
        "Length matching requires two edge chains. Turn it off for a single tack.",
        "弧長での対応には 2 本のエッジ列が必要です。1 点を仮止めする場合は無効にしてください。"),
    "按弧长 · {} 点 ↔ {} 点": (
        "By length · {} ↔ {} points",
        "弧長 · {} 頂点 ↔ {} 頂点"),
    "第 {} 帧起，收紧至第 {} 帧": (
        "Start at frame {} · Close by {}",
        "{} フレームから {} フレームまで締める"),
    "第 {} 帧后松开": (
        "Release after frame {}",
        "{} フレーム後に解放"),
    "持续保持": (
        "Hold indefinitely",
        "保持を継続"),
    "已停用缝线": (
        "Stitch disabled",
        "縫合は無効です"),
    "同一布料 · {} 对": (
        "Same garment · {} pairs",
        "同じ布 · {} 組"),
    "Stitch · 缝合": (
        "Stitch · Sewing",
        "Stitch · 縫合"),
    "顶点约束": (
        "Vertex Constraints",
        "頂点拘束"),
    "缝线 {}": (
        "Stitch {}",
        "縫合 {}"),
    "新建缝线": (
        "New Seam",
        "縫い目を作成"),
    "选一段边或一个点，记录 A 后再选 B。": (
        "Store an edge chain or point as A, then select B.",
        "エッジ列か 1 点を A に記録し、B を選びます。"),
    "记录 A 侧": (
        "Store Side A",
        "A 側を記録"),
    "缝到 B 侧": (
        "Stitch to B",
        "B 側と縫合"),
    "当前缝线": (
        "Current Seam",
        "現在の縫い目"),
    "选中 A 侧": (
        "Select Side A",
        "A 側を選択"),
    "选中 B 侧": (
        "Select Side B",
        "B 側を選択"),
    "启用缝线": (
        "Enable Stitch",
        "縫合を有効化"),
    "反转 B 侧": (
        "Reverse B",
        "B 側を反転"),
    "每对刚度 N/m": (
        "Stiffness per pair (N/m)",
        "1 組の剛性 (N/m)"),
    "拉力随超出松弛长度的距离增加。": (
        "Tension grows with extension beyond the slack length.",
        "たるみ長を超えて伸びるほど張力が増します。"),
    "松弛长度 mm": (
        "Slack length (mm)",
        "たるみ長 (mm)"),
    "只拉不推。开启自碰撞时，松弛长度至少为布料厚度。": (
        "Threads pull only. With self-contact, the minimum slack length is the cloth thickness.",
        "糸は引く力だけを加えます。自己接触が有効な場合、たるみ長の下限は布の厚さです。"),
    "延迟帧数": (
        "Delay (frames)",
        "開始までのフレーム数"),
    "从解算起始帧开始计时。": (
        "Count from the solver start frame.",
        "計算開始フレームを基準に数えます。"),
    "收紧帧数": (
        "Close (frames)",
        "締めるフレーム数"),
    "每对点从初始间距逐渐收紧，0 表示立即收紧。": (
        "Tighten each pair from its initial distance. Zero tightens immediately.",
        "各組の初期間隔から徐々に締めます。0 ですぐに締まります。"),
    "拉链帧数": (
        "Zip (frames)",
        "順に締める時間 (フレーム)"),
    "首尾开始收紧的时间差。0 同时收紧，负数反向。": (
        "Delay between the first and last pair. Zero starts all at once. Negative values reverse the order.",
        "最初と最後の組の開始時間の差。0 で同時に開始し、負の値で逆順になります。"),
    "保持帧数": (
        "Hold (frames)",
        "保持フレーム数"),
    "全部收紧后再保持这些帧，然后松开。0 表示一直保持。": (
        "Hold after the last pair closes, then release. Zero keeps the seam closed.",
        "すべて締まってから指定フレームの間保持し、その後解放します。0 で保持を続けます。"),
    "选中缝线": (
        "Select Stitch",
        "縫合を選択"),
    "删除缝线": (
        "Delete Stitch",
        "縫合を削除"),
    "在「调试」中显示约束，检查蓝色连线。两件布料请用「联合解算两件」。": (
        "Show constraints in Debug to check the blue links. For two garments, use the joint solve.",
        "デバッグで拘束を表示し、青い線を確認します。布が 2 着の場合は同時計算を使います。"),
    "A 侧 · {} · {} 点": (
        "Side A · {} · {} points",
        "A 側 · {} · {} 頂点"),
    "{} ↔ {} · {} 对": (
        "{} ↔ {} · {} pairs",
        "{} ↔ {} · {} 組"),
    "每侧只选一条连续的开放边链。请去掉分叉、闭环和孤立点。": (
        "Use one open chain per side. Remove branches, loops and isolated vertices.",
        "片側ずつ、枝分かれ、閉ループ、孤立点のない 1 本のエッジ列を選択してください。"),
    "在一件布料上选一段边、连续顶点或一个定位点。": (
        "Select a chain of edges or vertices, or a single tack point, on one garment.",
        "1 着の布で連続するエッジか頂点、または仮止め用の 1 点を選択してください。"),
    "A 侧或其拓扑已改变，请重新记录。": (
        "Side A or its topology changed. Store A again.",
        "A 側またはそのトポロジが変わりました。A を記録し直してください。"),
    "A 侧 {} 点，B 侧 {} 点。请选相同点数或勾选按弧长匹配。": (
        "A has {} points and B has {}. Match the counts or enable length matching.",
        "A 側は {} 点、B 側は {} 点です。頂点数を揃えるか、弧長での対応を有効にしてください。"),
    "两侧不能包含同一个顶点。": (
        "The same vertex cannot appear on both sides.",
        "同じ頂点を両側に含めることはできません。"),
    "请检查两侧布料和拓扑，必要时重建缝线。": (
        "Check both garments and their topology. Recreate the stitch if needed.",
        "両側の布とトポロジを確認し、必要に応じて縫合を作成し直してください。"),
    "跨布缝线需在运行页联合解算两件布料。": (
        "Use Solve Pair on the Simulation tab to stitch two garments.",
        "別の布と縫合するには「シミュレーション」で「2着を計算」を選んでください。"),
    "请更新 Pyrrha CUDA 后端，或停用缝线。": (
        "Update the Pyrrha CUDA backend or disable stitches.",
        "Pyrrha CUDA バックエンドを更新するか、縫合を無効にしてください。"),
    "蓝线连接配对点。空心表示等待收紧或已松开。": (
        "Blue lines link pairs. Hollow points are waiting to close or have been released.",
        "青線は頂点の組を結びます。白抜きは締める前または解放後の点です。"),
    "Surface · 表面附着": (
        "Surface · Attach",
        "Surface · 面に固定"),
    "表面附着": (
        "Surface attachment",
        "面への固定"),
    "限滑半径 · mm": (
        "Slide radius · mm",
        "滑り半径 · mm"),
    "法线偏移 · mm": (
        "Normal offset · mm",
        "法線オフセット · mm"),
    "0 固定到锚点。正值允许在绑定三角面的切平面内滑动，越界时柔性拉回。": (
        "0 targets the anchor. A positive radius allows motion in the bound triangle’s tangent plane, with a soft return outside the disk.",
        "0 はアンカーに固定。正の半径ではバインドした三角形の接平面内で滑り、範囲を超えると引き戻されます。"),
    "保留绑定间距，再沿目标面的法线增加偏移。负值沿反方向。": (
        "Preserve the bind gap and add this offset along the target normal. Negative values move the other way.",
        "バインド時の間隔に対象面の法線方向の距離を加えます。負の値は逆方向です。"),
    "请选择独立三角网格，允许不同拓扑。": (
        "Pick an independent triangle mesh. Its topology may differ.",
        "独立した三角形メッシュを選択してください。異なるトポロジでも使用できます。"),
    "表面已绑定。半径为 0 时保持原来的附着位置。": (
        "Surface bound. A zero radius keeps each point at its anchor.",
        "面をバインドしました。半径が 0 のとき各点をアンカーに固定します。"),
    "目标拓扑或绑定数据已变化，请重新拾取表面。": (
        "The topology or binding changed. Pick the surface again.",
        "トポロジまたはバインドデータが変わりました。対象面を再選択してください。"),
    "请检查目标面的三角形，避免在动画中压扁或折叠到零面积。": (
        "Check that target triangles keep nonzero area throughout the animation.",
        "アニメーション中に対象の三角形がつぶれて面積が 0 にならないか確認してください。"),
    "请检查限滑半径和法线偏移。": (
        "Check the slide radius and normal offset.",
        "滑り半径と法線オフセットを確認してください。"),
    "请更新 Pyrrha CUDA 后端，或将限滑半径设为 0。": (
        "Update the Pyrrha CUDA backend or set the slide radius to 0.",
        "Pyrrha CUDA バックエンドを更新するか、滑り半径を 0 にしてください。"),
    "请解锁表面绑定数据并重新拾取目标。": (
        "Unlock the surface records and pick the target again.",
        "面のバインドデータのロックを解除し、対象を再選択してください。"),
    "塑性时长 · s": (
        "Flow duration · s",
        "塑性時間 · s"),
    "从起始帧算起，超时后保留自然折角。0 表示全程。": (
        "Freeze natural angles after this many seconds from the start. 0 allows flow throughout.",
        "開始から指定秒数が経過すると自然角度を保持します。0 は全区間です。"),
    "弯曲塑性 · 当前列表材质": (
        "Bending plasticity · selected material",
        "曲げ塑性 · リストの選択材質"),
    "塑性速率 · 1/s": (
        "Flow rate · 1/s",
        "塑性速度 · 1/s"),
    "屈服曲率 · 1/m": (
        "Yield curvature · 1/m",
        "降伏曲率 · 1/m"),
    "折角变化上限 · °": (
        "Max angle change · °",
        "角度変化の上限 · °"),
    "0 关闭。速率越大，布料越快记住超过屈服曲率的弯折。": (
        "Set to 0 to disable. Higher rates retain bends above the yield curvature faster.",
        "0 でオフ。値が大きいほど、降伏曲率を超えた曲げが早く定着します。"),
    "越低越容易留下折痕。单位为每米的弧度变化。": (
        "Lower values retain gentler bends. Measured in radians per metre.",
        "小さくすると緩い曲げでも折り目が残ります。単位は 1 メートルあたりのラジアンです。"),
    "限制自然折角相对初始值的正反向变化。": (
        "Limits the change of the natural angle in either direction from its initial value.",
        "初期の自然角度を基準に、正負両方向の変化量を制限します。"),
    "请填写 {:g} 到 {:g} 之间的数值。": (
        "Enter a value from {:g} to {:g}.",
        "{:g} から {:g} の値を入力してください。"),
    "请统一两件布料的弯曲塑性设置。": (
        "Use matching bending plasticity on both garments.",
        "両方の衣装で曲げ塑性を揃えてください。"),
    "请更新 Pyrrha CUDA 后端，或将材质的塑性速率设为 0。": (
        "Update the Pyrrha CUDA backend or set the material’s flow rate to 0.",
        "Pyrrha CUDA バックエンドを更新するか、材質の塑性速度を 0 に設定してください。"),
    "请检查材质的塑性速率、屈服曲率和折角变化上限。": (
        "Check flow rate, yield curvature and maximum angle change on the material.",
        "材質の塑性速度、降伏曲率、角度変化の上限を確認してください。"),
    "Goal · 目标形状": (
        "Goal · Shape",
        "Goal · 目標形状"),
    "目标形状": (
        "Goal shape",
        "目標形状"),
    "按相同顶点编号跟随 · ": (
        "Follow matching vertices · ",
        "同じ頂点番号に追従 · "),
    "请选择独立的同拓扑网格。": (
        "Pick an independent mesh with matching topology.",
        "同じトポロジの独立したメッシュを選択してください。"),
    "请检查目标与布料的顶点编号和三角形顺序。": (
        "Check vertex IDs and triangle order on the goal and cloth.",
        "目標と布の頂点番号と三角形の順番を確認してください。"),
    "已连接目标形状。请检查权重和强度。": (
        "Goal connected. Check weights and strength.",
        "目標形状を接続しました。ウェイトと強度を確認してください。"),

    # Settling and displacement from the first cached frame
    "第 {frame} 帧 · 顶点 {vertex} · {mm:.6g} mm · {mmPerSecond:.6g} mm/s": (
        "Frame {frame} · Vertex {vertex} · {mm:.6g} mm · {mmPerSecond:.6g} mm/s",
        "フレーム {frame} · 頂点 {vertex} · {mm:.6g} mm · {mmPerSecond:.6g} mm/s"),
    "{:.4g} mm  ·  帧 {}": ("{:.4g} mm  ·  F{}", "{:.4g} mm  ·  F{}"),
    "无": ("None", "なし"),
    "末窗": ("Final window", "最終区間"),
    "超限": ("Over limit", "超過"),
    "连续两窗通过": ("Two windows passed", "2 区間連続合格"),
    "通过": ("Passed", "合格"),
    "末窗单步 P95 上界": ("Last max step P95", "最終区間の最大ステップ P95"),
    "对应平均速率": ("Mean speed at P95", "対応する平均速度"),
    "首尾漂移 P95": ("Window drift P95", "区間内の変位 P95"),
    "末窗峰值": ("Last window peak", "最終区間の最大値"),
    "合格窗口": ("Passing windows", "合格区間数"),
    "首次通过帧": ("First pass", "初回合格フレーム"),
    "通过后首次失效": ("First fail after pass", "合格後の初回超過"),
    "最后单点超限": ("Last point over limit", "最後に超過した頂点"),
    "全段单步峰值": ("Max step in range", "全区間のステップ最大値"),
    "参考帧": ("Reference frame", "基準フレーム"),
    "相对首帧 · 最大 P95": ("Max P95 from start", "初期比 · 最大 P95"),
    "相对缓存首帧的位移 P95 在第 {} 帧达到最大值。": (
        "Displacement P95 from the first cached frame peaks at frame {}.",
        "キャッシュ先頭からの変位 P95 はフレーム {} で最大です。"),
    "相对首帧 · 末帧 P95": ("End P95 from start", "初期比 · 最終 P95"),
    "所选区间末帧相对缓存首帧的位移。": (
        "Displacement from the first cached frame to the end of this range.",
        "キャッシュ先頭から選択区間の最終フレームまでの変位です。"),
    "相对首帧 · 峰值": ("Peak from start", "初期比 · 最大変位"),
    "最大下移": ("Largest drop", "最大下降量"),
    "最大上移": ("Largest rise", "最大上昇量"),
    "第 {frame} 帧 · 顶点 {vertex} · {mm:.6g} mm": (
        "Frame {frame} · Vertex {vertex} · {mm:.6g} mm",
        "フレーム {frame} · 頂点 {vertex} · {mm:.6g} mm"),
    "Pyrrha · 缓存停稳检查": ("Pyrrha · Cache settling", "Pyrrha · キャッシュの静止判定"),
    "{}   ·   {}   ·   {:,} 点   ·   帧 {}   ·   {:g} fps": (
        "{}   ·   {}   ·   {:,} points   ·   Frames {}   ·   {:g} fps",
        "{}   ·   {}   ·   {:,} 頂点   ·   フレーム {}   ·   {:g} fps"),
    "选择动作到位后的保持段。仅测量缓存运动，输入一致性与接触需另行核对。": (
        "Choose a hold after the motion. This measures cached motion only. Check inputs and contact separately.",
        "動作後の保持区間を選択してください。キャッシュの動きのみを測定します。入力の一致と接触は別途確認してください。"),
    "同时检查所选输出顶点": ("Also check selected output vertices", "選択した出力頂点も検査"),
    "启动检查时读取选区。仍然检查整个缓存。": (
        "The check reads your selection at startup and also measures the full cache.",
        "検査開始時に選択を読み取ります。キャッシュ全体も検査します。"),
    "窗口长度（帧间隔）": ("Window (intervals)", "区間長（フレーム間隔数）"),
    "单步 P95 上限 (mm)": ("Step P95 limit (mm)", "ステップ P95 上限 (mm)"),
    "单点上限 (mm)": ("Point limit (mm)", "頂点上限 (mm)"),
    "漂移 P95 上限 (mm)": ("Drift P95 limit (mm)", "変位 P95 上限 (mm)"),
    "开始检查": ("Run check", "検査開始"),
    "取消检查": ("Cancel check", "検査を中止"),
    "指标": ("Measure", "指標"),
    "全衣": ("Garment", "衣服全体"),
    "选区": ("Selection", "選択範囲"),
    "选中带帧号的数据可以定位。检查本身不改变时间和选择。": (
        "Select a value with a frame to go there. Running the check keeps your time and selection.",
        "フレーム番号付きの値を選ぶと移動できます。検査中は時間と選択を変更しません。"),
    "每窗含 {} 帧，跨度 {:.4g} 秒。": ("Each window spans {} frames over {:.4g} seconds.", "各区間は {} フレーム、{:.4g} 秒です。"),
    "当前输入已变更，请重新核对或求解。": ("Inputs changed. Check again or solve.", "入力が変わりました。再確認または再計算してください。"),
    "正在启动停稳检查…": ("Starting settling check…", "静止判定を開始中…"),
    "无法开始检查。": ("Could not start the check. ", "検査を開始できません。"),
    "正在取消…": ("Cancelling…", "中止中…"),
    "未取得完整报告。": ("Incomplete report.", "完全なレポートを取得できませんでした。"),
    "末窗为第 {} 帧。下方区间按窗口结束帧统计。": (
        "Final window covers frames {}. Ranges below use window end frames.",
        "最終区間はフレーム {} です。以下の範囲は区間の終了フレームで示します。"),
    "{} · {:,} 点": ("{} · {:,} points", "{} · {:,} 頂点"),
    "查看合格的结束帧区间": ("Show passing end frames", "合格した終了フレームの範囲"),
    "（最近 64 段）": (" (last 64 ranges)", "（直近 64 区間）"),
    "跳帧并选点": ("Go to vertex", "移動して頂点を選択"),
    "定位帧": ("Go to frame", "フレームに移動"),
    "定位到该段最后一个合格的窗口结束帧 {}。": (
        "Go to the last passing end frame in this range ({}).",
        "この範囲の最後に合格した終了フレーム {} に移動します。"),
    "请选择标有帧号的数值或合格区间。": (
        "Choose a value with a frame number or a passing range.",
        "フレーム番号付きの値または合格範囲を選択してください。"),
    "定位到窗口结束帧 {}。": ("Go to window end frame {}.", "区間の終了フレーム {} に移動します。"),
    "停稳报告不完整或与当前请求不一致。": (
        "The settling report is incomplete or does not match the request.",
        "静止判定のレポートが不完全か、要求と一致しません。"),
    "正在检查第 {} 帧，至 {} 帧": ("Checking frame {} of range ending at {}", "フレーム {} を検査中、終了フレーム {}"),
    "缓存、衣件或场景已变更。请重新打开停稳检查。": (
        "Cache, garment or scene changed. Reopen the settling check.",
        "キャッシュ、衣服またはシーンが変わりました。静止判定を開き直してください。"),
    "请只选择此布料缓存输出网格上的顶点。": (
        "Select only vertices of this cloth cache output mesh.",
        "このクロスのキャッシュ出力メッシュの頂点だけを選択してください。"),
    "请先挂载并显示要检查的缓存。": ("Attach and show the cache to check.", "検査するキャッシュを適用して表示してください。"),
    "请挂载当前工程中的缓存。": ("Attach a cache from this project.", "現在のプロジェクトのキャッシュを適用してください。"),
    "缓存清单位于工程目录之外。": ("Cache manifest is outside the project.", "キャッシュのマニフェストがプロジェクトの外にあります。"),
    "此缓存没有可测量的帧间隔。": ("This cache has no measurable frame intervals.", "このキャッシュには測定できるフレーム間隔がありません。"),
    "请在此缓存的有效帧内显示已挂载结果，并确认拓扑与帧率。": (
        "Show the attached result within the cache range. Check topology and frame rate.",
        "キャッシュの有効範囲で適用結果を表示し、トポロジとフレームレートを確認してください。"),
    "起止帧之间至少要包含一个完整观察窗。": (
        "Choose a frame range long enough for one complete window.",
        "開始から終了までに少なくとも 1 区間が収まるようにしてください。"),
    "三个位移上限都应大于零。": ("All three displacement limits must be positive.", "3 つの変位上限にはすべて正の値を指定してください。"),
    "该帧或顶点超出缓存范围。": ("Frame or vertex is outside the cache range.", "フレームまたは頂点がキャッシュ範囲外です。"),
    "请先暂停播放。": ("Pause playback first.", "先に再生を一時停止してください。"),
    "无法选中输出点，请检查选择限制。": (
        "Cannot select the output vertex. Check selection masks.",
        "出力頂点を選択できません。選択マスクを確認してください。"),
    "无法完成检查，请核对缓存文件和版本。": (
        "Could not complete the check. Verify the cache files and version.",
        "検査を完了できません。キャッシュファイルとバージョンを確認してください。"),
    "正在校验全部缓存帧…": ("Verifying all cache frames…", "全キャッシュフレームを確認中…"),
    "请创建新的检查任务。": ("Create a new check.", "新しい検査を開始してください。"),
    "请安装与本模块配套的 PyrrhaReviewWorker。": (
        "Install the matching PyrrhaReviewWorker.",
        "このモジュールに対応する PyrrhaReviewWorker をインストールしてください。"),
    "无法创建独立的取消目录。": ("Could not create a temporary cancellation directory.", "中止処理用の一時フォルダを作成できません。"),
    "发送检查参数失败。": ("Could not send check parameters.", "検査パラメータを送信できませんでした。"),
    "无法启动检查，请检查工具安装。": ("Could not start the check. Verify the installation.", "検査を開始できません。インストールを確認してください。"),
    "复核工具返回了无法识别的数据。": ("Unrecognized data from the review worker.", "検査ツールが不明なデータを返しました。"),
    "已取消检查。": ("Check cancelled.", "検査を中止しました。"),
    "无法读取检查结果。": ("Could not read the check result.", "検査結果を読み取れません。"),

    # manager
    "约束 {}": ("Constraint {}", "拘束 {}"),
    "形状 {}": ("Shape {}", "形状 {}"),
    "控制 {}": ("Control {}", "制御 {}"),
    "碰撞 {}": ("Collider {}", "コライダ {}"),
    "目标 {}": ("Target {}", "ターゲット {}"),
    "定位": ("Select", "選択"),
    "在场景中选择当前解算器。": ("Select the current solver in the scene.", "シーン内の現在のソルバを選択します。"),
    "选择当前衣件。在运行页可将两件衣服一起解算。": (
        "Select a garment. Use Simulation to solve two garments together.",
        "衣服を選択します。「シミュレーション」で2着を同時に計算できます。"),
    "取消": ("Cancel", "キャンセル"),
    "任务目录": ("Job Folder", "ジョブフォルダ"),
    "跳到问题帧": ("Go to Error", "エラーのフレームへ"),
    "定位输入": ("Select Input", "入力を選択"),
    "复核首错子步…": ("Review First Failed Substep…", "最初に失敗したサブステップを確認…"),
    "配置": ("Setup", "設定"),
    "材质": ("Materials", "マテリアル"),
    "约束": ("Constraints", "拘束"),
    "运行": ("Simulation", "シミュレーション"),
    "缓存": ("Cache", "キャッシュ"),
    "回绑": ("Wrap", "ラップ"),
    "输出": ("Output", "出力"),
    "调试": ("Debug", "デバッグ"),
    "场景关系": ("Role", "役割"),
    "对象": ("Object", "オブジェクト"),
    "创建布料": ("Create Cloth", "クロス作成"),
    "创建碰撞体": ("Create Collider", "コライダ作成"),
    "选择身体或道具的三角网格。按子步采集动画，软约束跟随目标。": (
        "Select a triangulated body or prop. A soft constraint follows its animation at each substep.",
        "身体や小物の三角形メッシュを選択します。各サブステップでアニメーションを取得し、ソフト拘束で追従させます。"),
    "绑定静止帧": ("Bind Rest Frame", "静止フレームをバインド"),
    "记录起始帧的网格和点序，保留固定顶点与其他约束。起步方式在运行页选择。": (
        "Record the start mesh and vertex order. Keep pins and other constraints. Choose Initialization in Simulation.",
        "開始メッシュと頂点順を記録し、固定頂点とその他の拘束を維持します。初期化方法はシミュレーションで選択します。"),
    "静止帧 {} · 请检查碰撞体与衣服的起始间距。": (
        "Rest frame {} · Check the initial gap between cloth and colliders.",
        "静止フレーム {} · 衣服とコライダの初期間隔を確認してください。"),
    "求解设置": ("Solver Settings", "ソルバ設定"),
    "数据诊断": ("Data Diagnostic", "データ診断"),
    "布料解算 · CUDA": ("Cloth Simulation · CUDA", "クロス計算 · CUDA"),
    "快测": ("Quick", "簡易"),
    "预览": ("Preview", "プレビュー"),
    "标准": ("Standard", "標準"),
    "精细": ("Fine", "高精度"),
    "{} · {} 子步": ("{} · {} substeps", "{} · {} サブステップ"),
    "自定义": ("Custom", "カスタム"),
    "只调整每帧子步数。提高子步数后仍需检查收敛和接触间隙。": (
        "Only changes substeps per frame. Check convergence and clearance even with more substeps.",
        "フレームごとのサブステップ数だけを変更します。増やした後も収束と接触間隔を確認してください。"),
    "质量": ("Quality", "品質"),
    "每帧子步": ("Substeps", "サブステップ"),
    "起始帧": ("Start Frame", "開始フレーム"),
    "结束帧": ("End Frame", "終了フレーム"),
    "取播放范围": ("Playback Range", "再生範囲を使用"),
    "检查与运行": ("Check and Run", "確認と実行"),
    "创建布料后检查场景。": ("Create cloth before checking the scene.", "クロスを作成してからシーンを確認してください。"),
    "检查": ("Check", "確認"),
    "到起始帧并选择过密面": ("Select Dense Faces at Start", "開始フレームで過密な面を選択"),
    "运行诊断": ("Run Diagnostic", "診断を実行"),
    "联合解算两件…": ("Solve Pair…", "2着を計算…"),
    "选另一件衣服，检查起始间距，在同一次解算中处理相互碰撞。": (
        "Choose a second garment, check initial clearance and solve both with mutual collisions.",
        "もう1着を選んで初期間隔を確認し、相互衝突を含めて計算します。"),
    "CUDA 不可用 · ": ("CUDA unavailable · ", "CUDA 使用不可 · "),
    "请检查当前帧和输入。": ("Check the current frame and inputs.", "現在のフレームと入力を確認してください。"),
    "从绑定帧零速起步。改变姿势、重力或支撑后，请重新解算。可在缓存页查看起步指标。": (
        "Start at zero velocity on the bound frame. Solve again after changing the pose, gravity or supports. Review startup metrics in Cache.",
        "バインドしたフレームから初速度ゼロで開始します。ポーズ、重力、支持を変更したら再計算してください。初期化の指標はキャッシュで確認できます。"),
    "诊断按帧增加高度，用于检查数据传递，不模拟布料。": (
        "The diagnostic raises the mesh each frame to test data transfer. It skips cloth physics.",
        "診断では毎フレーム高さを加えてデータ転送を確認します。クロスの物理計算は行いません。"),
    "解算": ("Simulate", "計算"),
    "已将第 {} 帧绑定为静止帧。": ("Bound frame {} as the rest frame.", "フレーム {} を静止フレームに設定しました。"),
    "绑定失败 · ": ("Bind failed · ", "バインド失敗 · "),
    "请检查子步数是否可编辑。": ("Check that substeps are editable.", "サブステップ数を編集できるか確認してください。"),
    "输出变形序列…": ("Export Deformation…", "変形を出力…"),
    "碰撞体 · ": ("Collider · ", "コライダ · "),
    "已选中 {} 个过密面 · 第 {} 帧": ("Selected {} dense faces · Frame {}", "過密な面を {} 個選択 · フレーム {}"),
    "检查未通过 · {}\n{}": ("Check failed · {}\n{}", "確認失敗 · {}\n{}"),
    "检查未通过 · ": ("Check failed · ", "確認失敗 · "),
    "{} · {} 帧 · {} 点 · {} 面\n当前帧检查通过，采集时逐帧核对拓扑。": (
        "{} · {} frames · {} vertices · {} faces\nCurrent frame passed. Capture checks topology on every frame.",
        "{} · {} フレーム · {} 頂点 · {} 面\n現在のフレームは正常です。収集時に毎フレームのトポロジを確認します。"),
    "\n重力 Y {:g} m/s² · 自碰撞{} · {} 子步\n已启用 {} / {} 个碰撞体": (
        "\nGravity Y {:g} m/s² · Self-collision {} · {} substeps\nColliders enabled {} / {}",
        "\n重力 Y {:g} m/s² · 自己衝突{} · {} サブステップ\n有効なコライダ {} / {}"),
    "开": ("on", "オン"),
    "关": ("off", "オフ"),
    "对角": ("Diagonal", "対角"),
    " · 跟随上限 0.5 mm": (" · Tracking limit 0.5 mm", " · 追従誤差上限 0.5 mm"),
    "\n预条件器 ": ("\nPreconditioner ", "\n前処理 "),
    " · 切换方法可能改变褶皱": (" · Switching may change folds", " · 変更するとしわが変わる場合があります"),
    "\n此检查只覆盖相邻面的局部距离。": (
        "\nThis checks only local distances between adjacent faces.",
        "\nこの確認は隣接面の局所的な距離だけが対象です。"),
    "请选择衣件": ("Select a garment", "衣服を選択"),
    "未配置": ("Not set", "未設定"),
    "当前衣件 · ": ("Garment · ", "衣服 · "),
    "创建或选择布料后检查场景。": (
        "Create or select cloth before checking the scene.",
        "クロスを作成または選択してからシーンを確認してください。"),
    "当前回放    输入动画": ("Playback    Input animation", "再生中    入力アニメーション"),
    "单击定位对象，双击编辑属性。": (
        "Click to select an object. Double-click to edit attributes.",
        "クリックで選択、ダブルクリックでアトリビュートを編集します。"),
    "选择一个已三角化的网格，点击「创建布料」。": (
        "Select a triangulated mesh and click Create Cloth.",
        "三角形メッシュを選択して「クロス作成」を押してください。"),
    "缺失": ("Missing", "見つかりません"),
    "静止帧 {} · 在 Constraints（约束）页固定顶点。": (
        "Rest frame {} · Fix vertices in Constraints.",
        "静止フレーム {} · 「拘束」で頂点を固定できます。"),
    "回到起始帧 {}，切换至输入。无需选择顶点。": (
        "Go to start frame {} and switch to input. No vertex selection is needed.",
        "開始フレーム {} に戻り、入力に切り替えます。頂点の選択は不要です。"),
    " · 已挂载": (" · Mounted", " · マウント済み"),
    " · 新版本已就绪，尚未挂载": (" · New version ready to mount", " · 新バージョンは未マウントです"),
    "当前回放    ": ("Playback    ", "再生中    "),
    "正在显示输入 · ": ("Showing input · ", "入力を表示中 · "),
    "使用当前回放，仅定位问题时间或输入对象。": (
        "Locate the time or input without changing playback sources.",
        "再生元を変えずに時刻または入力を特定します。"),
    "请核实当前衣件、场景及目标与失败时一致。": (
        "Check that the garment, scene and target match the failed job.",
        "衣服、シーン、ターゲットが失敗時と一致するか確認してください。"),
    "选择碰撞体": ("Select Collider", "コライダを選択"),
    "选择布料": ("Select Cloth", "クロスを選択"),
    "就绪": ("Ready", "準備完了"),
    "采集输入": ("Capturing input", "入力を収集中"),
    "启动 Worker": ("Starting worker", "ワーカーを起動中"),
    "校验输入": ("Validating input", "入力を検証中"),
    "处理数据": ("Processing data", "データを処理中"),
    "校验结果": ("Verifying results", "結果を検証中"),
    "新版本已就绪，尚未挂载": ("New version ready to mount", "新バージョンは未マウントです"),
    "失败": ("Failed", "失敗"),
    "已取消": ("Cancelled", "キャンセルしました"),
    "核对完成": ("Check complete", "確認完了"),
    "CUDA 解算": ("Simulating on CUDA", "CUDA で計算中"),
    "核对输入": ("Check Inputs", "入力を照合"),
    "复核两件输入": ("Checking both inputs", "両方の入力を照合中"),
    "同步采集两件": ("Capturing both garments", "2着を同時に収集中"),
    "联合解算": ("Solve Pair", "2着を計算"),
    "两件核对完成": ("Both garments checked", "2着の照合完了"),
    "联合版已就绪，尚未挂载": ("Pair ready to mount", "2着の結果は未マウントです"),
    "采集姿势": ("Capturing poses", "ポーズを収集中"),
    "建立材料对应": ("Mapping surfaces", "表面の対応付け中"),
    "检查 UV": ("Checking UVs", "UV を確認中"),
    "检查姿势": ("Inspecting poses", "ポーズを確認中"),
    "检查完成": ("Inspection complete", "検査完了"),
    "烘焙贴图": ("Baking maps", "マップをベイク中"),
    "复核贴图": ("Checking maps", "マップを確認中"),
    "发布贴图": ("Publishing maps", "マップを公開中"),
    "烘焙完成": ("Bake complete", "ベイク完了"),
    "核对快照": ("Checking snapshot", "スナップショットを照合中"),
    "读取碰撞目标": ("Reading collision targets", "衝突対象を読み込み中"),
    "拟合低模": ("Fitting low mesh", "低解像度メッシュをフィット中"),
    "写入拟合包": ("Writing fit package", "フィットデータを書き込み中"),
    "独立重算": ("Recomputing independently", "独立して再計算中"),
    "比对拟合包": ("Comparing fit packages", "フィットデータを比較中"),
    "拟合通过": ("Fit passed", "フィット合格"),
    "拟合超限": ("Fit exceeds limits", "フィットが許容範囲外です"),
    "已安装修正": ("Correction installed", "補正を適用しました"),
    "采样序列": ("Sampling sequence", "シーケンスをサンプリング中"),
    "启动 Alembic 转换": ("Starting Alembic conversion", "Alembic 変換を開始中"),
    "写入 Alembic": ("Writing Alembic", "Alembic を書き込み中"),
    "启动独立 Maya": ("Starting standalone Maya", "スタンドアロン Maya を起動中"),
    "回读 Alembic": ("Reading Alembic back", "Alembic を再読み込み中"),
    "输出完成": ("Export complete", "出力完了"),
    "取消待确认": ("Cancellation pending", "キャンセル待ち"),

    # environment
    "对象已更换，请重新选择。": ("Object changed. Select it again.", "オブジェクトが変わりました。選択し直してください。"),
    "属性已锁定或被连接，请检查属性编辑器。": (
        "Attribute locked or connected. Check the Attribute Editor.",
        "ロックまたは接続されています。アトリビュート エディタで確認してください。"),
    "请填写有限数值。": ("Enter a finite number.", "有限の数値を入力してください。"),
    "请填写不小于 {:g} 的有限数值。": (
        "Enter a finite number of at least {:g}.",
        "{:g} 以上の有限の数値を入力してください。"),
    "对角 · 默认": ("Diagonal · Default", "対角 · 既定"),
    "MAS · 多层": ("MAS · Multilevel", "MAS · 多階層"),
    "速度预测": ("Velocity prediction", "速度予測"),
    "自动 · 大网格": ("Auto · Large meshes", "自動 · 大規模メッシュ"),
    "始终开启": ("Always on", "常にオン"),
    "始终关闭": ("Always off", "常にオフ"),
    "自动模式按本次解算的布料顶点数决定是否开启。合计至少 32,768 点时开启，不计碰撞体。求解组共享设置，预测可能改变局部褶皱。": (
        "Auto enables prediction for a total of at least 32,768 cloth vertices in this solve, excluding colliders. "
        "The solver group shares this setting. Prediction can change local folds.",
        "自動では、今回の計算に含まれるクロスの頂点が合計 32,768 点以上の場合に有効になります。"
        "コライダは含みません。設定はソルバ内で共通です。予測によりしわの位置が変わることがあります。"),
    "共享的有限元预条件器。MAS 有时能加快求解，切换可能改变褶皱。": (
        "Shared FEM preconditioner. MAS may speed up the solve and change folds.",
        "共有 FEM 前処理です。MAS は計算を高速化する場合があり、しわも変わることがあります。"),
    "求解组共享的 Y 方向重力加速度。输入 0 可关闭重力。": (
        "Shared gravity along Y. Enter 0 to disable gravity.",
        "共通の Y 方向の重力加速度です。0 で重力を無効にします。"),
    "本件自碰撞": ("Self-collision", "この衣服の自己衝突"),
    "起步方式": ("Initialization", "初期化"),
    "检查初始承托": ("Checking initial support", "初期支持を確認中"),
    "分解静力平衡矩阵": ("Factoring equilibrium matrix", "静的釣り合い行列を分解中"),
    "反求材料应力": ("Fitting material stress", "材料応力を逆算中"),
    "起步指标": ("Startup metrics", "初期化の指標"),
    "衣服质量": ("Garment mass", "衣服の質量"),
    "应力反求耗时": ("Stress fit time", "応力逆算の所要時間"),
    "其中矩阵分解耗时": ("Of which matrix factorization", "うち行列分解の所要時間"),
    "初始膜应力积分": ("Initial membrane stress integration", "初期膜応力の時間積分"),
    "v2 · 正系数项隐式求解": ("v2 · Positive terms implicit", "v2 · 正係数の項を陰的に評価"),
    "v1 · 全部取子步起点值": ("v1 · All at substep start", "v1 · 全項をサブステップ開始時に評価"),
    "受力残差 RMS": ("RMS residual acceleration", "残留加速度 RMS"),
    "最大膜应力范数": ("Peak membrane stress norm", "膜応力ノルムの最大値"),
    "最大参考弯角偏移": ("Peak rest angle shift", "静止曲げ角の最大変化"),
    "承托法线数": ("Support normals used", "支持法線の採用数"),
    "反求固定点支反力 Y": ("Fitted pin reaction Y", "固定点の推定反力 Y"),
    "反求法向支反力 Y": ("Fitted normal reaction Y", "法線方向の推定反力 Y"),
    "首子步接触力 Y（末次装配）": (
        "First substep contact force Y (last assembly)", "最初のサブステップの接触力 Y（最終組立）"),
    "首帧末接触力 Y（末次装配）": (
        "First frame final contact force Y (last assembly)", "最初の1フレーム終了時の接触力 Y（最終組立）"),
    "首子步动能": ("First substep kinetic energy", "最初のサブステップの運動エネルギー"),
    "首子步最大速度": ("First substep peak speed", "最初のサブステップの最大速度"),
    "首子步非重力合力 Y": ("First substep force Y excluding gravity", "最初のサブステップの重力を除く合力 Y"),
    "首帧内最大 P95 位移": ("First frame peak P95 displacement", "最初の1フレーム内の最大 P95 変位"),
    "首帧内峰值位移": ("First frame peak displacement", "最初の1フレーム内の最大変位"),
    "首帧内最大质心偏移 Y": ("First frame peak centre of mass shift Y", "最初の1フレーム内の最大重心変位 Y"),
    "位移相对绑定帧。接触力取末次牛顿装配，非重力合力由动量变化估计。余量已扣除接触半径。": (
        "Displacements use the bound frame. Contact forces use the last Newton assembly. Momentum change estimates the net force excluding gravity. Margins exclude contact radii.",
        "変位はバインド時が基準です。接触力は最終ニュートン反復の組立値、重力を除く合力は運動量の変化からの推定値です。余裕は接触半径を差し引いています。"),
    "定位网格元素": ("Select Component", "要素を選択"),
    "网格拓扑已改变，请重新检查。": ("Topology changed. Check the mesh again.", "トポロジが変更されました。メッシュを再確認してください。"),
    "常规": ("Standard", "標準"),
    "仅接触": ("Contact only", "接触のみ"),
    "无下坠": ("Sag-free", "たるみ防止"),
    "无下坠会在每次解算前反求初始应力。仅接触可用相同碰撞体做普通起步对照。": (
        "Sag-free fits initial stress before each solve. Use Contact only for a baseline with the same colliders.",
        "たるみ防止では計算ごとに初期応力を求めます。同じコライダで接触のみの場合と比較できます。"),
    "请先摆好衣形。解算时会检查初始承托，保留重力和动态响应。": (
        "Pose the cloth first. The solver checks support at startup. Gravity and motion stay active.",
        "衣服の形を整えてください。計算開始時に支持を確認し、重力と動的な応答を保ちます。"),
    "请停用固定点、软目标和缝线。碰撞体离开后布料可自由下落。": (
        "Disable pins, soft targets and stitches. The cloth can fall when the collider moves away.",
        "固定点、ソフトターゲット、縫合を無効にします。コライダが離れると布は自由に落下します。"),
    "初始承托检查…": ("Check Initial Support…", "初期支持の確認…"),
    "仅测起始帧的间隙、合力和力矩。可以定位接触候选点。": (
        "Check gaps, forces and moments at the start frame. Select candidate contacts.",
        "開始フレームの間隔、合力、モーメントを確認し、接触候補点を選択できます。"),
    "\n请打开「初始承托检查」定位。": (
        "\nOpen Check Initial Support to locate the problem.", "\n「初期支持の確認」で該当箇所を選択できます。"),
    "Pyrrha · {} · 初始承托": ("Pyrrha · {} · Initial Support", "Pyrrha · {} · 初期支持"),
    "接触对象": ("Collider", "コライダ"),
    "半径和 mm": ("Sum of radii mm", "半径の和 mm"),
    "候选点": ("Candidates", "候補点"),
    "估计 Y 力 N": ("Est. Y force N", "推定 Y 力 N"),
    "选择双方最近面": ("Select Closest Faces", "両方の最近接面を選択"),
    "选择衣服候选点": ("Select Candidate Vertices", "衣服の候補頂点を選択"),
    "选择承托不足的衣片": ("Select Unsupported Pieces", "支持が不足する布片を選択"),
    "选择衣服自身最近面": ("Select Closest Cloth Pair", "衣服内で最も近い面の組を選択"),
    "衣服自身有 {} 对面间距不足，最近余量 {:.5g} mm。请先分开褶层。": (
        "{} cloth pairs are too close. Minimum margin {:.5g} mm. Separate the layers first.",
        "衣服内で {} 組の面の間隔が不足しています。最小余裕は {:.5g} mm です。先に布の層を離してください。"),
    "自碰撞 · {:.4g} mm 内有 {} 对不共享顶点的面": (
        "Self contact · Within {:.4g} mm · {} face pairs with no shared vertices",
        "自己衝突 · {:.4g} mm 以内に頂点を共有しない面が {} 組"),
    " · 最近余量 {:.5g} mm": (" · Minimum margin {:.5g} mm", " · 最小余裕 {:.5g} mm"),
    "起始帧衣服自身的面 {} 和 {} 间距不足。请在初始承托检查中定位。": (
        "Cloth faces {} and {} are too close at the start. Locate them in Check Initial Support.",
        "開始時に衣服の面 {} と {} が近すぎます。「初期支持の確認」で位置を確認してください。"),
    "重新检查承托": ("Recheck Support", "支持を再確認"),
    "候选点位于接触带内。估计值只平衡各片的合力和力矩，未计摩擦。实际接触力请在解算后查看。": (
        "Candidates lie in the contact band. Estimates balance force and moment per piece without friction. Inspect actual contact forces after simulation.",
        "候補点は接触帯内にあります。推定値は摩擦を除いた布片ごとの合力とモーメントの釣り合いから求めます。実際の接触力は計算後に確認してください。"),
    "{} 起始余量 {:.5g} mm，必须大于 0。请先分开两个表面。": (
        "{} has a starting margin of {:.5g} mm. Separate the surfaces until the margin is positive.",
        "{} の初期余裕は {:.5g} mm です。正の値になるまで両面を離してください。"),
    "{} / {} 片受力或力矩无法配平。请检查顶点 {} 所在衣片的承托。": (
        "{} / {} pieces cannot balance force and moment. Check the piece containing vertex {}.",
        "{} / {} 枚で力とモーメントが釣り合いません。頂点 {} を含む布片の支持を確認してください。"),
    "{} 片可配平 · {} 个候选法向。仍需反求和正向验证。": (
        "Pieces in balance {} · Candidate normals {}. Stress fitting and simulation are still needed.",
        "釣り合う布片 {} 枚 · 候補法線 {} 本。応力逆算と順方向の検証が必要です。"),
    "起始帧 {} · 固定点 {} · 软目标 {}\n{}": (
        "Start {} · Pins {} · Soft targets {}\n{}", "開始フレーム {} · 固定点 {} · ソフトターゲット {}\n{}"),
    "质量 {:.3f} g · 重力 Y {:.5f} N · 激活距离 {:.3f} mm": (
        "Mass {:.3f} g · Gravity Y {:.5f} N · Activation distance {:.3f} mm",
        "質量 {:.3f} g · 重力 Y {:.5f} N · 有効化距離 {:.3f} mm"),
    "\n固定点估计支反力 Y {:.5f} N": (
        "\nEstimated pin reaction Y {:.5f} N", "\n固定点の推定反力 Y {:.5f} N"),
    "仅接触需要启用碰撞体，并清除固定点、软目标和缝线。": (
        "For Contact only, enable a collider and remove pins, soft targets and stitches.",
        "接触のみではコライダを有効にし、固定点、ソフトターゲット、縫合を外してください。"),
    "无下坠需要固定点或能承托衣服的碰撞体。": (
        "Sag-free needs pins or a supporting collider.",
        "たるみ防止には固定点または衣服を支えるコライダが必要です。"),
    "联合解算前，请把两件衣服的起步方式都设为常规。": (
        "Set both garments to Standard initialization before a joint solve.",
        "連成計算の前に両方の衣服の初期化を標準に設定してください。"),
    "请重新选择起步方式。": ("Select an initialization mode again.", "初期化方法を選び直してください。"),
    "无下坠反求未通过。请检查静止帧的衣形、厚度与承托。": (
        "Sag-free fitting failed. Check the start shape, thickness and supports.",
        "初期応力を求められません。開始時の衣服の形、厚さ、支持を確認してください。"),
    "初始承托不足。请检查每片布的接触间隙、受力方向和固定点。": (
        "Insufficient support. Check the initial gap, contact directions and pins on each piece.",
        "初期の支持が不足しています。布片ごとに接触間隔、力の向き、固定点を確認してください。"),
    "初始受力无法配平。请扩大实际承托区域并检查局部褶皱。": (
        "Forces do not balance. Widen the supporting area and check nearby folds.",
        "初期の力が釣り合いません。支持領域を広げ、周辺のしわを確認してください。"),
    " · 顶点 {}": (" · Vertex {}", " · 頂点 {}"),
    "关闭后允许同一件布料互穿，外部碰撞体仍有效。": (
        "Disabling this allows cloth to pass through itself. External collisions stay active.",
        "オフにすると同じ衣服の面同士がすり抜けます。外部との衝突は有効です。"),
    "自碰撞已关闭，同一衣件的布面可以互穿。": (
        "Self-collision is off. This garment can pass through itself.",
        "自己衝突がオフです。同じ衣服の面同士がすり抜けます。"),
    "重力 Y · m/s²": ("Gravity Y · m/s²", "重力 Y · m/s²"),
    "预条件器": ("Preconditioner", "前処理"),
    "同一求解组的外部碰撞体。停用会保留模型和连接。": (
        "External colliders on this solver. Disabling a collider preserves its mesh and connections.",
        "同じソルバの外部コライダです。無効にしてもメッシュと接続は残ります。"),
    "启用": ("Enabled", "有効"),
    "选择模型": ("Select Mesh", "メッシュを選択"),
    "从碰撞表面向外的接触半径，单位为毫米。": (
        "Contact radius in millimeters, measured outward from the surface.",
        "表面から外側への接触半径をミリメートルで指定します。"),
    "此碰撞体与布料间的摩擦系数，无单位。0 表示无摩擦。": (
        "Unitless cloth friction coefficient. Use 0 for frictionless contact.",
        "クロスとの摩擦係数です。単位はありません。0 で摩擦がなくなります。"),
    "接触半径 · mm": ("Radius · mm", "接触半径 · mm"),
    "摩擦系数": ("Friction", "摩擦係数"),
    "自身碰撞": ("Self-contact", "自己衝突"),
    "仅影响此碰撞体内部的接触。关闭前，请检查动画中的模型是否自相交。": (
        "Only affects contact within this collider. Check the animation for self-intersections before disabling it.",
        "このコライダー内部の接触だけに影響します。無効にする前にアニメーションでメッシュの自己交差を確認してください。"),
    "请检查外物的输入网格连接。": ("Check the collider input mesh connection.", "コライダの入力メッシュ接続を確認してください。"),
    "已停用 · ": ("Disabled · ", "無効 · "),
    "已启用 {} / {} 个碰撞体": ("Colliders enabled {} / {}", "有効なコライダ {} / {}"),
    "请在列表中选择碰撞体。": ("Select a collider from the list.", "一覧からコライダを選択してください。"),

    # materials
    "轻薄": ("Lightweight", "薄手"),
    "硬挺": ("Stiff", "硬め"),
    "面密度 {:g} g/m² · 拉伸 {:g} Pa\n剪切 {:g} · 弯曲 {:g} N·m": (
        "Density {:g} g/m² · Stretch {:g} Pa\nShear {:g} · Bending {:g} N·m",
        "面密度 {:g} g/m² · 引張 {:g} Pa\nせん断 {:g} · 曲げ {:g} N·m"),
    "预设 · 仅作起始参数": ("Presets · Starting values", "プリセット · 初期値"),
    "从预设新建并应用": ("Create and Apply Preset", "プリセットから作成して適用"),
    "场景中的物理材质": ("Physical Materials in Scene", "シーンの物理マテリアル"),
    "应用": ("Apply", "適用"),
    "编辑材质": ("Edit Material", "編集"),
    "另存为…": ("Save As…", "別名で保存…"),
    "将当前衣件的材质另存为场景节点，保持已有引用。": (
        "Save a new material node without changing existing assignments.",
        "既存の割り当てを保ち、別のマテリアルノードとして保存します。"),
    "仅此件独立": ("Make Unique", "この衣服専用にする"),
    "复制当前衣件使用的物理材质，只替换这一件的引用。": (
        "Duplicate the physical material and reassign only this garment.",
        "物理マテリアルを複製し、この衣服だけに割り当てます。"),
    "旧版内置参数": ("Legacy defaults", "旧版の既定値"),
    "请指定物理材质": ("Assign a physical material", "物理マテリアルを指定"),
    "请创建或选择布料。": ("Create or select cloth.", "クロスを作成または選択してください。"),
    "影响 {} 件布料\n{}": ("Garments affected · {}\n{}", "対象の衣服 · {} 着\n{}"),
    "衣件已变更，请重新选择。": ("Garment changed. Select it again.", "衣服が変わりました。選択し直してください。"),
    "已另存 · ": ("Saved as · ", "別名で保存 · "),
    "已应用 · ": ("Applied · ", "適用済み · "),
    "另存物理材质": ("Save Physical Material As", "物理マテリアルを別名で保存"),
    "场景节点名称": ("Scene node name", "シーンノード名"),

    # constraints
    "固定顶点": ("Fixed Vertices", "固定頂点"),
    "固定所选顶点": ("Fix Selected Vertices", "選択頂点を固定"),
    "用当前选区替换全部固定顶点。解算时这些顶点保持在静止帧的世界位置。": (
        "Replace all fixed vertices with the selection. These vertices keep their rest-frame world positions.",
        "固定頂点を選択中の頂点で置き換えます。静止フレームのワールド位置に固定されます。"),
    "选中固定顶点": ("Select Fixed", "固定頂点を選択"),
    "在当前布料上选中所有已固定的顶点。": ("Select all fixed vertices on this cloth.", "このクロスの固定頂点をすべて選択します。"),
    "清除固定": ("Clear Fixed", "固定を解除"),
    "解除这件布料的全部顶点固定，保留静止帧、跟随权重和其他约束。": (
        "Release all fixed vertices. Keep the rest frame, follow weights and other constraints.",
        "全頂点の固定を解除します。静止フレーム、追従ウェイト、他の拘束は残ります。"),
    "固定顶点 · {} 个": ("Fixed Vertices · {}", "固定頂点 · {} 個"),
    "用所选顶点替换": ("Replace with Selection", "選択頂点で置換"),
    "请先在 Setup（配置）页绑定静止帧。": (
        "Bind the rest frame in Setup first.",
        "先に「設定」で静止フレームをバインドしてください。"),
    "已清除固定顶点。": ("Released all fixed vertices.", "固定をすべて解除しました。"),
    "已固定 {} 个顶点。": ("Fixed {} vertices.", "{} 頂点を固定しました。"),
    "网格拓扑已改变。请清除原有固定顶点，再重新绑定静止帧。": (
        "Topology changed. Clear fixed vertices and bind the rest frame again.",
        "トポロジが変わりました。固定を解除し、静止フレームを再バインドしてください。"),
    "请重新设置固定顶点。": ("Set fixed vertices again.", "固定頂点を設定し直してください。"),
    "新建约束 · 先选顶点": ("New Constraint · Select vertices first", "拘束の作成 · 先に頂点を選択"),
    "Grab · 抓取": ("Grab", "Grab · つかむ"),
    "Attach · 附着": ("Attach", "Attach · 追従"),
    "Pin · 弹性固定": ("Pin", "Pin · 弾性固定"),
    "创建": ("Create", "作成"),
    "当前编辑通道": ("Active Channel", "編集チャンネル"),
    "使用当前选择": ("Use Selection", "選択を使用"),
    "定位目标": ("Find Target", "対象を選択"),
    "到绑定帧": ("Go to Bind Frame", "バインド時刻へ"),
    "检查绑定": ("Check Binding", "バインド確認"),
    "比较当前布面与约束保存的位置。确认后才更新布点。": (
        "Compare the current surface to stored positions. Update only after confirmation.",
        "現在の表面と保存位置を比較します。確認後にのみ更新します。"),
    "编辑属性": ("Edit Attributes", "属性を編集"),
    "暂停施力": ("Mute strength", "強度をミュート"),
    "已暂停 · ": ("Muted · ", "ミュート中 · "),
    "按零强度采集这个约束，保留强度曲线、权重和目标运动。取消勾选可恢复。": (
        "Capture this constraint at zero strength. Keep its curve, weights and target motion. Uncheck to restore.",
        "強度を 0 として記録します。強度カーブ、ウェイト、ターゲットの動きは保持されます。オフにすると元に戻ります。"),
    "已更改施力设置，请核对旧缓存。": (
        "Strength setting changed. Check the previous cache.",
        "強度の設定を変更しました。以前のキャッシュを確認してください。"),
    "已有动画时，修改强度会在当前帧打键。": (
        "Changing animated strength sets a key on the current frame.",
        "アニメーション付きの強度を変更すると現在のフレームにキーを設定します。"),
    "在当前帧记录强度关键帧。曲线可在 Maya 曲线编辑器中调整。": (
        "Key strength here. Edit the curve in Maya's Graph Editor.",
        "現在の強度にキーを設定します。Maya のグラフ エディタで調整できます。"),
    "强度": ("Strength", "強度"),
    "填充值": ("Fill value", "塗りつぶし値"),
    "整件填充": ("Fill All", "全体に適用"),
    "选区填充": ("Fill Selection", "選択に適用"),
    "清空跟随图并绑定新拓扑": ("Clear Follow Map and Bind Topology", "追従を消去して再バインド"),
    "跟随输入 · ": ("Follow Input · ", "入力に追従 · "),
    "待拾取": ("Pick target", "対象を指定"),
    "请选择一件布料。": ("Select a garment.", "衣服を選択してください。"),
    "上游动画 · 按子步跟随": ("Follow input animation at each substep", "サブステップごとに入力に追従"),
    "绑定帧 {:g} · ": ("Bind frame {:g} · ", "バインドフレーム {:g} · "),
    "请选择手部控制器或 Locator，再拾取目标。": (
        "Select a hand control or locator, then pick the target.",
        "手のコントローラまたはロケータを選び、対象を指定してください。"),
    "世界位置软约束": ("Soft world-space constraint", "ワールド空間のソフト拘束"),
    "动画输入": ("Animated input", "入力アニメーション"),
    "跟随权重": ("Follow weights", "追従ウェイト"),
    "抓取权重": ("Grab weights", "Grab ウェイト"),
    "约束权重": ("Constraint weights", "拘束ウェイト"),
    "只选一个控制器、关节或 Locator。": (
        "Select one control, joint or locator.",
        "コントローラ、ジョイント、ロケータのいずれかを1つ選択してください。"),
    "已按绑定帧记录目标偏移。": ("Saved target offset at the bind frame.", "バインド時のオフセットを保存しました。"),
    "强度由其他节点控制，请在属性编辑器检查输入连接。": (
        "Another node controls strength. Check incoming connections in the Attribute Editor.",
        "別のノードが強度を制御しています。アトリビュート エディタで接続を確認してください。"),
    "已改强度，请核对旧缓存。": ("Strength changed. Recheck the cache.", "強度が変わりました。キャッシュを再確認してください。"),
    "已在第 {:g} 帧记录强度。": ("Keyed strength at frame {:g}.", "フレーム {:g} に強度のキーを設定しました。"),
    "已更新 {} 个顶点，请核对旧缓存。": (
        "Updated {} vertices. Recheck the cache.",
        "{} 頂点を更新しました。キャッシュを再確認してください。"),
    "跟随权重已清零，请重新设置。": ("Follow weights cleared. Set them again.", "追従ウェイトを消去しました。設定し直してください。"),

    # paint
    "请在采集结束后绘制。": ("Wait for capture to finish before painting.", "収集が終わってからペイントしてください。"),
    "绘制权重": ("Paint Weights", "ウェイトをペイント"),
    "在回绑结果上绘制混合权重。": ("Paint blend weights on the wrap result.", "ラップ結果にブレンドウェイトをペイントします。"),
    "在解算结果网格上绘制当前通道。": (
        "Paint the active channel on the simulation output.",
        "計算結果に現在のチャンネルをペイントします。"),
    "结束绘制": ("Finish", "終了"),
    "取消当前笔": ("Cancel Stroke", "ストロークを取消"),
    "替换": ("Replace", "置換"),
    "增加 / 减少": ("Add / Subtract", "加算 / 減算"),
    "平滑": ("Smooth", "スムーズ"),
    "半径 · cm": ("Radius · cm", "半径 · cm"),
    "不透明度": ("Opacity", "不透明度"),
    "硬度": ("Hardness", "硬さ"),
    "仅选中顶点": ("Selected Vertices Only", "選択頂点のみ"),
    "黑 0 保留原动画，白 1 跟随驱动。\n混合总量仍生效。请核对接触状态。": (
        "Black (0) keeps animation. White (1) follows the driver.\nGlobal blend still applies. Check contact.",
        "黒 (0) で元の動き、白 (1) で追従します。\n全体のブレンドも有効です。接触を確認してください。"),
    "黑 0 · 白 1　修改权重后请核对旧缓存。": (
        "Black 0 · White 1. Recheck the cache after painting.",
        "黒 0 · 白 1。変更後にキャッシュを再確認してください。"),
    "\nEsc 取消当前笔，Q 退出。": ("\nEsc cancels the stroke. Q exits.", "\nEsc でストロークを取り消し、Q で終了します。"),
    "加减量": ("Amount", "増減量"),
    "替换值": ("Value", "置換値"),
    "已退出绘制。请核对接触状态。": ("Painting finished. Check contact.", "ペイント終了。接触を確認してください。"),
    "已退出绘制。修改权重后请核对旧缓存。": (
        "Painting finished. Recheck the cache after editing.",
        "ペイント終了。変更後にキャッシュを再確認してください。"),

    # debug
    "约束绘制": ("Constraint Display", "拘束の表示"),
    "在视口显示约束": ("Show Constraints in Viewport", "ビューポートに拘束を表示"),
    "仅显示当前衣件。切换页面或播放动画时保持显示。": (
        "Only the active garment. Stays visible across tabs and during playback.",
        "現在の衣服のみが対象です。タブ切り替え時や再生中も表示します。"),
    "当前顶点": ("vertex", "の現在の頂点"),
    "固定点": ("Anchor", "固定位置"),
    "拉开时，黄虚线连接顶点和绑定位置。": (
        "A dashed yellow line joins the vertex to its bind position when they separate.",
        "離れると黄色の破線で頂点とバインド位置を結びます。"),
    "绿实线指向目标位置，绿虚线连接控制器。": (
        "Solid green lines point to targets. Dashed green lines lead to the controller.",
        "緑の実線は対象位置を、破線はコントローラを示します。"),
    "亮度随强度和权重变化，空心表示已松开。": (
        "Brightness reflects strength and weight. Hollow markers indicate release.",
        "明るさは強度とウェイトに応じて変化し、白抜きは解放状態を示します。"),
    "请重启 Maya 加载支持约束显示的新版插件。": (
        "Restart Maya to load the plug-in with constraint display support.",
        "Maya を再起動して拘束表示対応のプラグインを読み込んでください。"),
    "部分标记已隐藏。": ("Some markers are hidden. ", "一部のマーカーは非表示です。"),

    # versions
    "输入": ("Input", "入力"),
    "失败任务…": ("Failed Jobs…", "失敗したジョブ…"),
    "查看当前衣件的单件及联合任务，复核首错子步。": (
        "Review the first failed substep for single or paired jobs with this garment.",
        "この衣服の単独または同時計算で最初に失敗したサブステップを確認します。"),
    "挂载所选版本": ("Mount Version", "選択版をマウント"),
    "定位文件": ("Show Files", "ファイル"),
    "刷新": ("Refresh", "更新"),
    "解除两件挂载": ("Unmount Pair", "2着とも解除"),
    "两件都返回输入动画。磁盘上的版本会保留，可以撤销。": (
        "Return both garments to input. Files stay on disk. Supports undo.",
        "2着とも入力に戻します。ファイルは保持され、取り消しも可能です。"),
    "检查与比较": ("Review and Compare", "確認と比較"),
    "查看解算指标": ("Solver Metrics", "計算指標"),
    "停稳检查…": ("Settling…", "静止判定…"),
    "检查正在回放的版本。可同时选择解算输出网格的顶点。": (
        "Check the playing version. Optionally select vertices on the output mesh.",
        "再生中のバージョンを確認します。出力メッシュの頂点も選択できます。"),
    "比较缓存版本…": ("Compare Caches…", "キャッシュ比較…"),
    "预览当前挂载与另一版本的逐帧位移。可先在列表中选中对照版本。": (
        "Preview frame-by-frame displacement between the mounted version and another version selected in the list.",
        "マウント中の版と一覧で選択した別の版の変位をフレームごとに確認します。"),
    "挂载所选两件": ("Mount Pair", "2着をマウント"),
    "当前衣件已变化或正在运行任务。": ("Garment changed or a job is running.", "衣服が変わったか、ジョブが実行中です。"),
    "解除失败 · ": ("Unmount failed · ", "解除失敗 · "),
    "请在采集结束后刷新当前衣件。": ("Refresh the garment after capture.", "収集後に衣服を更新してください。"),
    "切换失败 · 请确认缓存可编辑且当前衣件未改变。": (
        "Switch failed. Check that the cache is editable and the garment is unchanged.",
        "切り替え失敗。キャッシュが編集可能で衣服が変わっていないか確認してください。"),
    "切换至独立版本前，先解除两件挂载。": (
        "Unmount the pair before switching to a single garment.",
        "単独版に切り替える前に2着のマウントを解除してください。"),
    "本件输入": ("Cloth Input", "この入力"),
    "本件缓存": ("Cloth Cache", "このキャッシュ"),
    "核对所选两件": ("Check Selected Pair", "選択した2着を照合"),
    "核对当前两件": ("Check Current Pair", "現在の2着を照合"),
    "查看联合间距…": ("Pair Clearance…", "2着の間隔…"),
    "当前衣件已变化，请刷新版本。": ("Garment changed. Refresh versions.", "衣服が変わりました。一覧を更新してください。"),
    "挂载失败 · ": ("Mount failed · ", "マウント失敗 · "),
    "衣件已更改，请刷新版本。": ("Garment changed. Refresh versions.", "衣服が変わりました。一覧を更新してください。"),
    "文件已更改，请刷新版本。": ("Files changed. Refresh versions.", "ファイルが変わりました。一覧を更新してください。"),
    "当前版本不可用，请先挂载完整缓存。": (
        "Version unavailable. Mount a complete cache.",
        "使用できません。完全なキャッシュをマウントしてください。"),
    "核对失败 · ": ("Check failed · ", "照合失敗 · "),
    "无法打开此版指标，请刷新版本列表。": ("Metrics unavailable. Refresh the list.", "指標を開けません。一覧を更新してください。"),
    "无法打开失败记录，请刷新后重试。": (
        "Cannot open failure log. Refresh and retry.",
        "失敗記録を開けません。更新して再試行してください。"),
    "无法检查当前缓存。": ("Cannot check the current cache.", "現在のキャッシュを確認できません。"),
    "无法比较缓存。": ("Cannot compare caches.", "キャッシュを比較できません。"),
    "请先创建布料。": ("Create cloth first.", "先にクロスを作成してください。"),
    "当前": ("Current", "現在"),
    "未挂载": ("Unmounted", "未マウント"),
    "衣件或拓扑不匹配": ("Garment or topology mismatch", "衣服またはトポロジが不一致"),
    "拓扑或连接不匹配": ("Topology or connection mismatch", "トポロジまたは接続が不一致"),
    "两件待核对": ("Pair unchecked", "2着とも未照合"),
    "两件已核对": ("Pair verified", "2着とも照合済み"),
    "联合版已过期": ("Pair outdated", "2着の結果が古くなっています"),
    "已核对": ("Verified", "照合済み"),
    "已过期": ("Outdated", "期限切れ"),
    "旧版求解设置": ("Older solver settings", "旧ソルバ設定"),
    "待核对": ("Unchecked", "未照合"),
    "诊断": ("Diagnostic", "診断"),
    "联合": ("Pair", "同時計算"),
    " 对角": (" Diagonal", " 対角"),
    "\n配对  ": ("\nPaired with  ", "\nペア  "),
    "失败记录 · {} 项…": ("Failures · {}…", "失敗記録 · {} 件…"),
    "当前 · 缺失或已损坏\n": ("Current · Missing or damaged\n", "現在 · 欠損または破損\n"),
    "已完成 {} 版 · 未完成 {} 项": ("Complete {} · Unfinished {}", "完了 {} 件 · 未完了 {} 件"),

    # review
    "已录制 · ": ("Recorded · ", "記録済み · "),
    "目标与代理": ("Target and proxy", "ターゲットとプロキシ"),
    "仅动画目标": ("Animated target only", "アニメーションのみ"),
    "仅解算代理": ("Solved proxy only", "計算プロキシのみ"),
    "双显时每条边分两段，粉色为录制的动画目标，青色为解算代理。": (
        "Each edge is split between the recorded target (pink) and solved proxy (cyan).",
        "各エッジを分割し、記録した対象をピンク、計算結果をシアンで表示します。"),
    "仅最大值": ("Peak Only", "最大値のみ"),
    "只绘制偏差最大顶点的黄线和标记。": (
        "Show only the yellow line and marker at the largest deviation.",
        "偏差が最大の頂点の黄線とマーカーだけを表示します。"),
    "隐藏偏差线": ("Hide vectors", "偏差線を隠す"),
    "黄线 × {}": ("Vectors × {}", "偏差線 × {}"),
    "从目标向代理方向放大偏差线。两个线框始终使用真实位置。": (
        "Scale vectors from target to proxy. Both wireframes stay at actual positions.",
        "対象からプロキシへの偏差線を拡大します。ワイヤは実際の位置に残ります。"),
    "录制目标": ("Recorded target", "記録した対象"),
    "解算代理": ("Solved proxy", "計算プロキシ"),
    "在视口查看碰撞体": ("View Colliders in Viewport", "ビューポートでコライダを表示"),
    "结束查看 · Q": ("Exit · Q", "終了 · Q"),
    "查看碰撞体": ("View Colliders", "コライダを表示"),
    "此版没有可用的碰撞表面记录。重新解算可生成新记录。": (
        "No recording available. Simulate again to record contact.",
        "有効な接触記録がありません。再計算で記録できます。"),
    "切到缓存后可查看已录制的碰撞体。": (
        "Switch to cache playback to see recorded colliders.",
        "キャッシュ再生で記録したコライダを表示できます。"),
    "此版关闭了该碰撞体的自身碰撞。": (
        "This version disables self-contact on this collider.",
        "このバージョンでは、このコライダーの自己衝突が無効です。"),
    "{} 点 · 接触半径 {:g} mm · 摩擦 {:g}": (
        "{} vertices · Radius {:g} mm · Friction {:g}",
        "{} 頂点 · 半径 {:g} mm · 摩擦 {:g}"),
    "帧 {} · 最大偏差 {:.6g} mm\n顶点 {} · 目标取自解算时的动画": (
        "Frame {} · Peak error {:.6g} mm\nVertex {} · Target sampled during simulation",
        "フレーム {} · 最大偏差 {:.6g} mm\n頂点 {} · 対象は計算時に収集したものです"),
    "请移到整数帧查看碰撞记录。": ("Go to a whole frame to view contacts.", "整数フレームに移動してください。"),
    "请移到当前缓存范围内。": ("Go to a frame within the cache.", "キャッシュ範囲内に移動してください。"),
    "布料已回退到输入，请先检查当前缓存。": (
        "Cloth reverted to input. Check the cache.",
        "入力に戻りました。キャッシュを確認してください。"),
    "此帧记录缺失或损坏，请换帧检查或重新解算。": (
        "Recording missing or damaged. Try another frame or simulate again.",
        "記録がないか破損しています。別のフレームで確認するか再計算してください。"),
    "无法打开碰撞记录，请刷新版本或检查附件。": (
        "Cannot open recording. Refresh versions or check files.",
        "記録を開けません。一覧を更新するか関連ファイルを確認してください。"),

    # wraps
    "间隔通过": ("Clearance passed", "間隔確認済み"),
    "已修正并复核": ("Corrected and verified", "補正・確認済み"),
    "未检查接触": ("Contact unchecked", "接触未確認"),
    "相交或接触": ("Intersection or contact", "交差または接触"),
    "间隔不足": ("Insufficient clearance", "間隔不足"),
    "超出位移上限": ("Displacement limit exceeded", "変位上限超過"),
    "受零权重限制": ("Blocked by zero weights", "ゼロウェイトによる制限"),
    "面形变过大": ("Excessive face deformation", "面の変形が過大"),
    "未找到可行修正": ("No feasible correction", "補正不能"),
    "检查输入失效": ("Check inputs invalid", "検査入力が無効"),
    "两面": ("Either", "両面"),
    "同向": ("Aligned", "同方向"),
    "反向": ("Opposed", "逆方向"),
    "新建": ("New", "新規"),
    "设选点": ("Set Selected", "選択に設定"),
    "填全部": ("Fill All", "全体に設定"),
    "权重": ("Weight", "ウェイト"),
    "0 保留目标动画，1 跟随驱动。混合总量作用于整张图。": (
        "0 keeps target animation. 1 follows the driver. Global blend scales the map.",
        "0 は元の動き、1 はドライバに追従します。全体のブレンドが全ウェイトに作用します。"),
    "最大距离 · mm": ("Max distance · mm", "最大距離 · mm"),
    "歧义间隔 · mm": ("Tie margin · mm", "曖昧幅 · mm"),
    "表面朝向": ("Orientation", "面の向き"),
    "两个不共点的候选面距离相近时，停止自动匹配。": (
        "Stop automatic matching if two faces with no shared vertex are nearly equidistant.",
        "頂点を共有しない候補面がほぼ等距離なら自動対応を停止します。"),
    "检查对应": ("Check Match", "対応確認"),
    "创建回绑": ("Create Wrap", "ラップ作成"),
    "选问题顶点": ("Select Issues", "問題点を選択"),
    "返回结果": ("Back to Result", "結果に戻る"),
    "起始帧的两件衣服应对齐。结果沿用目标的点序、UV 和动画。": (
        "Align both garments at the start. The result keeps target vertex order, UVs and animation.",
        "開始時に両方の衣服を合わせます。対象の頂点順、UV、アニメーションを維持します。"),
    "启用回绑": ("Enable Wrap", "ラップを有効化"),
    "混合": ("Blend", "ブレンド"),
    "原目标": ("Source", "元の対象"),
    "选结果": ("Result", "結果"),
    "属性": ("Edit", "属性"),
    "输出此回绑…": ("Export Wrap…", "ラップを出力…"),
    "重新绑定…": ("Rebind…", "再バインド…"),
    "解除回绑…": ("Unbind…", "解除…"),
    "已设置 {} 个回绑顶点。": ("Set {} wrap vertices.", "ラップの {} 頂点を設定しました。"),
    "请核对回绑目标和所选顶点。": ("Check the wrap target and vertex selection.", "ラップ対象と選択頂点を確認してください。"),
    "衣服面": ("Cloth Face", "衣服面"),
    "碰撞面": ("Collider Face", "衝突面"),
    "已登记的网格": ("Registered meshes", "登録メッシュ"),
    "已启用碰撞体": ("Enabled colliders", "有効なコライダ"),
    "当前所选网格": ("Selected meshes", "選択メッシュ"),
    "检查与修正会按此来源重新登记网格。改变全局碰撞开关不会替换已登记的网格。": (
        "Checks and corrections register meshes again from this source. The global collision switch leaves the list intact.",
        "確認と補正ではこの入力からメッシュを再登録します。全体の衝突設定を変えても登録は残ります。"),
    "验收面": ("Surfaces", "検査面"),
    "要求间隔 · mm": ("Clearance · mm", "必要間隔 · mm"),
    "修正上限 · mm": ("Limit · mm", "補正上限 · mm"),
    "仅检查": ("Check Only", "確認のみ"),
    "限幅修正": ("Limit Correction", "上限付き補正"),
    "关闭检查与修正": ("Disable Checks and Corrections", "確認と補正を無効化"),
    "仅调整回绑结果。确认身体表面法线朝外、衣片位于外侧。": (
        "Only the wrap result changes. Check that body normals point outward and cloth lies outside.",
        "ラップ結果だけを調整します。身体の法線が外向きで衣服が外側にあることを確認してください。"),
    "修正要求碰撞面朝外。只检查当前时刻和登记表面，未检查自穿插。": (
        "Correction requires outward normals. Only registered surfaces at the current time are checked. Self-intersections are excluded.",
        "補正には外向きの法線が必要です。現在時刻の登録面だけを確認します。自己交差は対象外です。"),
    "请在采集结束后操作。": ("Wait for capture to finish.", "収集が終わるまでお待ちください。"),
    "回绑对象已变更，请重新选择。": ("Wrap changed. Select it again.", "ラップが変わりました。選択し直してください。"),
    "请先结束绘制并重新核对。": ("Finish painting and check again.", "ペイントを終了して再確認してください。"),
    "已恢复 ": ("Restored ", "復元済み "),
    "。可用 Maya 撤销。": (". Use Maya Undo to revert.", "。Maya で取り消せます。"),
    "请选择一个独立的目标网格，不要选组件。": (
        "Select one independent target mesh without components.",
        "コンポーネントを含めず、独立した対象メッシュを1つ選択してください。"),
    "对应检查通过，可以绑定。": ("Match verified. Ready to bind.", "対応を確認しました。バインドできます。"),
    "无法绑定 · ": ("Cannot bind · ", "バインド不可 · "),
    "选择已改变，请重新检查。": ("Selection changed. Check again.", "選択が変わりました。再確認してください。"),
    "原始目标连接已变更，请重新检查。": (
        "Target connection changed. Check again.",
        "元の対象の接続が変わりました。再確認してください。"),
    "对应连接已断开。": ("Mapping disconnected.", "対応の接続が切れています。"),
    "缺少登记网格，请改用已启用碰撞体或当前选择。": (
        "No registered mesh. Use enabled colliders or the selection.",
        "登録メッシュがありません。有効なコライダか選択を使用してください。"),
    "请选择一个或多个独立碰撞网格。": (
        "Select one or more independent collision meshes.",
        "独立した衝突メッシュを1つ以上選択してください。"),
    "设置失败 · ": ("Setup failed · ", "設定失敗 · "),
    "验收面已变化，请重新检查。": ("Check surfaces changed. Check again.", "検査面が変わりました。再確認してください。"),
    "无法定位回绑结果。": ("Cannot locate wrap result.", "ラップ結果が見つかりません。"),
    "检查未通过": ("Check failed", "確認失敗"),
    "显示原动画": ("Showing original animation", "元の動きを表示中"),
    "请检查驱动缓存和回绑连接。": (
        "Check the driver cache and wrap connections.",
        "ドライバのキャッシュとラップ接続を確認してください。"),
    "顶点 {} 最多移动 {:.3f} mm": ("Vertex {} moved up to {:.3f} mm", "頂点 {} の最大移動量 {:.3f} mm"),
    "显示原始回绑，未通过验收。": ("Check failed. Showing uncorrected wrap.", "確認失敗。補正前のラップを表示します。"),
    " 请核对验收面连接。": (" Check surface connections.", " 検査面の接続を確認してください。"),
    "第 {:g} 帧  ·  {}": ("Frame {:g}  ·  {}", "フレーム {:g}  ·  {}"),
    "连接缺失": ("Missing connection", "接続なし"),
    "距离 {:.4f} → {:.4f} mm\n下界 {:.4f} mm · 要求 {:g} mm": (
        "Distance {:.4f} → {:.4f} mm\nLower bound {:.4f} mm · Required {:g} mm",
        "距離 {:.4f} → {:.4f} mm\n下限 {:.4f} mm · 必要 {:g} mm"),
    "衣服面 {}": ("Cloth face {}", "衣服面 {}"),
    "碰撞面 {}": ("Collider face {}", "衝突面 {}"),
    "请先创建或选择一件源布料。": ("Create or select source cloth.", "元のクロスを作成または選択してください。"),
    "驱动  ·  ": ("Driver  ·  ", "ドライバ  ·  "),
    "参考帧 {}  ·  {}": ("Reference frame {}  ·  {}", "基準フレーム {}  ·  {}"),
    "目标 ": ("Target ", "対象 "),
    "请选择一个目标网格": ("Select a target mesh", "対象メッシュを選択"),
    "确认重绑": ("Confirm Rebind", "再バインドを確定"),
    "绑定帧 {}  ·  {}  ·  {}": ("Bind frame {}  ·  {}  ·  {}", "バインドフレーム {}  ·  {}  ·  {}"),
    "最近面": ("Closest face", "最近接面"),
    "指定对应或区域": ("Explicit mapping or regions", "指定の対応または領域"),
    "按当前起始帧重新建立对应，保留权重。": (
        "Rebuild the mapping at the current start frame. Keep weights.",
        "現在の開始フレームで対応を再構築し、ウェイトを維持します。"),
    "此绑定需要原材料对应或区域数组，请在脚本中重绑。": (
        "Rebind by script using the original mapping or region arrays.",
        "元の対応または領域配列を使ってスクリプトで再バインドしてください。"),

    # output
    "请将 Maya 帧率设为缓存帧率。": (
        "Match the Maya frame rate to the cache.",
        "Maya のフレームレートをキャッシュに合わせてください。"),
    "帧段须在缓存内，起始帧不能晚于结束帧。": (
        "Use an ordered frame range inside the cache.",
        "キャッシュ内で開始が終了を超えない範囲を指定してください。"),
    "请在回绑页核对目标、启用状态和间隔。": (
        "Check target, enable state and clearance in Wrap.",
        "「ラップ」で対象、有効状態、間隔を確認してください。"),
    "请在缓存页重新挂载可用版本。": ("Mount an available version in Cache.", "「キャッシュ」で有効な版を再マウントしてください。"),
    "目标缺少所选 UV，请重选 UV 集。": (
        "UV set missing on target. Select another set.",
        "対象に UV がありません。別の UV セットを選択してください。"),
    "工程所在磁盘空间不足，请缩短帧段或清理空间。": (
        "Not enough disk space. Shorten the range or free space.",
        "空き容量が不足しています。範囲を短くするか容量を確保してください。"),
    "变形序列": ("Deformation Sequence", "変形シーケンス"),
    "姿势烘焙": ("Pose Baking", "ポーズベイク"),
    "以已挂载的结果为准。核对输入只比较求解参数和采集数据。": (
        "Uses the mounted result. Input checks compare only solver settings and captured data.",
        "マウント中の結果を使用します。入力照合は計算設定と収集データのみを比較します。"),
    "前往缓存": ("Go to Cache", "キャッシュへ"),
    "全段": ("Full", "全範囲"),
    "世界空间": ("World", "ワールド"),
    "物体空间": ("Object", "オブジェクト"),
    "世界空间直接写入点。物体空间另存父级世界变换，只应用一次。": (
        "World writes points directly. Object saves the parent world transform separately. Apply it once.",
        "ワールドでは座標を直接出力します。オブジェクトでは親のワールド変換を別に保存し、一度だけ適用します。"),
    "另存绑定输入": ("Save Bind Input", "バインド入力を別途保存"),
    "当前场景在绑定帧的输入动画。与运动分开保存。": (
        "Save the scene input at the bind frame separately from the motion.",
        "バインド時の入力を動きとは別に保存します。"),
    "同时生成 Alembic": ("Include Alembic", "Alembic も出力"),
    "序列含米制双精度位置。Alembic 为厘米，另启独立 Maya 回读。": (
        "Sequence positions use double precision in meters. Alembic uses centimeters and is read back in a separate Maya process.",
        "シーケンスは倍精度のメートル単位です。Alembic はセンチメートル単位で、別の Maya で再読み込みします。"),
    "允许未检查间隔": ("Allow Unchecked Clearance", "間隔未確認を許可"),
    "允许导出尚未做间隔检查的回绑。已检查但未通过的回绑仍会停止。": (
        "Allow wraps with unchecked clearance. Failed checks still block export.",
        "間隔未確認のラップも出力します。確認に失敗した場合は停止します。"),
    "检查输出": ("Check Export", "出力を確認"),
    "确认输出": ("Export", "出力を確定"),
    "序列目录": ("Sequence Folder", "出力先"),
    "Alembic 目录": ("Alembic Folder", "Alembic 保存先"),
    "至": ("to", "～"),
    "坐标": ("Space", "座標系"),
    "找不到原目标。请核对衣件和回绑关系。": (
        "Target missing. Check the garment and wrap.",
        "元の対象がありません。衣服とラップを確認してください。"),
    "当前 UV 集": ("Current UV set", "現在の UV セット"),
    "请修复网格连接。": ("Repair the mesh connection.", "メッシュ接続を修復してください。"),
    "解算网格": ("Simulation mesh", "計算メッシュ"),
    "请重新挂载当前工程中的缓存。": ("Remount a cache from this project.", "このプロジェクトのキャッシュを再マウントしてください。"),
    "诊断数据": ("Diagnostic data", "診断データ"),
    "布料解算": ("Cloth simulation", "クロス計算"),
    "{} · {} · {} – {} 帧\n{:g} fps · {:,} 点": (
        "{} · {} · Frames {} – {}\n{:g} fps · {:,} vertices",
        "{} · {} · {} – {} フレーム\n{:g} fps · {:,} 頂点"),
    "输入已核对": ("Inputs verified", "入力照合済み"),
    "输入已过期": ("Inputs outdated", "入力が古くなっています"),
    "输入待核对": ("Inputs unchecked", "入力未照合"),
    "请先选择一件布料。": ("Select a garment first.", "先に衣服を選択してください。"),
    "请挂载完整的缓存。": ("Mount a complete cache.", "完全なキャッシュをマウントしてください。"),
    "请在缓存页切到缓存回放。": ("Switch to cache playback in Cache.", "「キャッシュ」でキャッシュ再生に切り替えてください。"),
    "未选用缓存": ("No cache selected", "キャッシュ未選択"),
    "场景有变动，请重新检查输出。": ("Scene changed. Check the export again.", "シーンが変わりました。出力を再確認してください。"),
    "目标或版本已变，请核对后重试。": (
        "Target or version changed. Check and retry.",
        "対象または版が変わりました。確認して再試行してください。"),
    "无 UV": ("No UVs", "UV なし"),
    "（部分缺失）": (" (partial)", "（一部欠損）"),
    "{} → {} · {:,} 点": ("{} → {} · {:,} vertices", "{} → {} · {:,} 頂点"),
    "另存第 {} 帧输入": ("Save input at frame {}", "フレーム {} の入力を別途保存"),
    "未检查回绑间隔": ("Wrap clearance unchecked", "ラップ間隔未確認"),
    "输出时逐帧核对回绑间隔": ("Check wrap clearance on each exported frame", "出力時に毎フレームのラップ間隔を確認"),
    "序列数据 ": ("Sequence data ", "シーケンスデータ "),
    "目标或动画已变，请重新检查输出。": (
        "Target or animation changed. Check the export again.",
        "対象または動きが変わりました。出力を再確認してください。"),
    "最近输出": ("Last export", "前回の出力"),
    "其他场景的输出": ("Export from another scene", "別シーンの出力"),
    "{} · {}\n{} – {} 帧 · {:,} 点": (
        "{} · {}\nFrames {} – {} · {:,} vertices",
        "{} · {}\n{} – {} フレーム · {:,} 頂点"),
    "\n回读最大误差 {:.6g} mm": ("\nPeak readback error {:.6g} mm", "\n最大再読込誤差 {:.6g} mm"),
    "\n间隔下界 {:.6f} mm": ("\nClearance lower bound {:.6f} mm", "\n間隔下限 {:.6f} mm"),
    "\n{} 帧重新三角化": ("\nRetriangulated frames · {}", "\n再三角形化したフレーム数 · {}"),
    "找不到最近输出，请检查工程位置。": (
        "Last export missing. Check the project location.",
        "前回の出力がありません。プロジェクトの場所を確認してください。"),
    "无法打开输出目录，请检查文件位置。": (
        "Cannot open export folder. Check the file location.",
        "出力先を開けません。ファイルの場所を確認してください。"),

    # pose_page
    "请填写整数帧或连续区间，例如 20, 24-143。": (
        "Enter whole frames or ranges, e.g. 20, 24-143.",
        "整数フレームまたは範囲を入力してください。例 20, 24-143"),
    "请检查帧号，起始帧须早于或等于结束帧。": (
        "Start frame must be at or before the end frame.",
        "開始フレームは終了フレーム以前にしてください。"),
    "请缩短采集范围，每个连续区间最多 4096 帧。": (
        "Limit each range to 4096 frames.",
        "各範囲は 4096 フレーム以内にしてください。"),
    "请移除重复的姿势帧或重叠的区间。": (
        "Remove duplicate frames and overlapping ranges.",
        "重複するフレームや範囲を削除してください。"),
    "回绑输出": ("Wrap output", "ラップ出力"),
    "原始蒙皮": ("Original skin", "元のスキン"),
    "独立低模": ("Separate low mesh", "独立した低解像度メッシュ"),
    "使用所选低模": ("Use Selected Low Mesh", "選択したローメッシュを使用"),
    "连续区间用短横线，如 24-143 或 -3--1。也可用逗号或空格分隔单帧。": (
        "Use a hyphen for ranges such as 24-143 or -3--1. Separate frames with spaces or commas.",
        "範囲は 24-143 や -3--1 のようにハイフンで指定します。単独フレームは空白かカンマで区切ります。"),
    "加当前帧": ("Add Current", "現在を追加"),
    "自动": ("Auto", "自動"),
    "按两端面数估算。局部加密时可填写原细分分母。": (
        "Estimate from face counts. For local refinement, enter the original subdivision denominator.",
        "面数から推定します。局所細分化では元の分割数を入力できます。"),
    "标记高低模间的距离，不改变几何和法线。": (
        "Flag distances between meshes without changing geometry or normals.",
        "形状や法線を変えずに高低メッシュ間の距離を示します。"),
    "翻转绿通道": ("Flip Green Channel", "緑チャンネルを反転"),
    "采集并检查": ("Capture and Inspect", "収集して確認"),
    "确认烘焙": ("Confirm Bake", "ベイク確定"),
    "逐帧明细": ("Frame Details", "各フレームの詳細"),
    "单帧拟合…": ("Fit Pose…", "単一ポーズをフィット…"),
    "连续拟合与预览…": ("Fit and Preview Clip…", "連続フィットとプレビュー…"),
    "先采集连续区间的独立低模，或重新复核当前工程里的片段。": (
        "Capture a range on a separate low mesh or recheck a clip in this project.",
        "独立したローメッシュの範囲を収集するか、プロジェクト内のクリップを再確認します。"),
    "连续贴图…": ("Clip Maps…", "連続マップ…"),
    "检查独立预览，生成逐帧贴图，或重新复核工程里的贴图。": (
        "Inspect the preview, bake per-frame maps or recheck existing maps in this project.",
        "プレビューを検査し、フレームごとにベイクするか既存のマップを再確認します。"),
    "贴图目录": ("Map Folder", "マップ保存先"),
    "接收低模的目标 UV 集": ("Target UV set on the low mesh", "ローメッシュの対象 UV セット"),
    "帧": ("Frames", "フレーム"),
    "添加时间滑块的当前整数帧。": (
        "Add the current whole frame from the time slider.",
        "タイムスライダの現在の整数フレームを追加します。"),
    "尺寸": ("Size", "サイズ"),
    "精度": ("Precision", "精度"),
    "细分分母": ("Subdivision", "分割数"),
    "扩边": ("Padding", "余白"),
    "偏差提示": ("Deviation", "偏差警告"),
    "褶皱图层与混合…": ("Wrinkle Layers and Mixing…", "しわレイヤーと合成…"),
    "目标 UV": ("Target UV", "対象 UV"),
    "代表帧": ("Pose Frames", "代表フレーム"),
    "添加": ("Add", "追加"),
    "烘焙设置": ("Bake Settings", "ベイク設定"),
    "请只选一个三角低模或它的变换节点。": (
        "Select one triangulated low mesh or its transform.",
        "三角形のローメッシュまたはそのトランスフォームを1つ選択してください。"),
    "将逐帧核对回绑间隔。": ("Wrap clearance will be checked each frame.", "毎フレームのラップ間隔を確認します。"),
    "请先在回绑页检查间隔。": ("Check clearance in Wrap first.", "「ラップ」で先に間隔を確認してください。"),
    "接收面未检查接触间隔。": ("Receiver clearance unchecked.", "受け側の接触間隔は未確認です。"),
    "低模  ": ("Low  ", "低解像度  "),
    "低模没有 UV，请先展开。": (
        "Unwrap the low mesh first. UVs are missing.",
        "UV がありません。先にローメッシュを展開してください。"),
    "请选择同源的三角低模。": ("Select a matching triangulated low mesh.", "対応する三角形のローメッシュを選択してください。"),
    "请挂载真实布料解算结果。诊断缓存不能烘焙。": (
        "Mount a cloth simulation. Diagnostic caches cannot be baked.",
        "クロス計算結果をマウントしてください。診断キャッシュはベイクできません。"),
    "挂载物理缓存后可从指定帧烘焙法线。": (
        "Mount a physical cache to bake normals at chosen frames.",
        "物理キャッシュをマウントすると指定フレームで法線をベイクできます。"),
    "高模  ": ("High  ", "高解像度  "),
    "请恢复缓存连接": ("Restore the cache connection", "キャッシュを再接続"),
    "请停在当前缓存范围内的整数帧。": (
        "Go to a whole frame in the mounted range.",
        "マウント範囲内の整数フレームに移動してください。"),
    "请确认当前衣件、低模和目标 UV。": ("Check garment, low mesh and UV set.", "衣服、ローメッシュ、対象 UV を確認してください。"),
    "请将代表帧放在已挂载的帧段内。": (
        "Use pose frames within the mounted range.",
        "マウント範囲内の代表フレームを指定してください。"),
    "目标或参数已变化，请重新检查。": (
        "Target or settings changed. Inspect again.",
        "対象または設定が変わりました。再確認してください。"),
    "场景、版本或参数已变，请重新检查。": (
        "Scene, version or settings changed. Inspect again.",
        "シーン、版または設定が変わりました。再確認してください。"),
    "仅烘焙已检查的快照。": ("Bake only the inspected snapshot.", "確認済みのスナップショットだけをベイクします。"),
    "请先采集并检查。": ("Capture and inspect first.", "先に収集して確認してください。"),
    "查看单帧拟合…": ("View Pose Fit…", "単一フィットを表示…"),
    "查看贴图任务…": ("View Map Job…", "マップジョブを表示…"),
    "查看连续任务…": ("View Clip Job…", "連続ジョブを表示…"),
    "先采集并检查同源三角低模，修正单帧轮廓。": (
        "Inspect a matching triangulated low mesh to adjust its silhouette at one frame.",
        "対応する三角形のローメッシュを収集・確認して1フレームの輪郭を補正します。"),
    "回绑网格无法直接安装修正，请切换到独立低模。": (
        "Use a separate low mesh. Wrap meshes cannot accept this correction directly.",
        "ラップには直接補正を適用できません。独立したローメッシュに切り替えてください。"),
    "本次烘焙": ("Current bake", "今回のベイク"),
    "上次烘焙": ("Last bake", "前回のベイク"),
    "其他场景的烘焙": ("Bake from another scene", "別のシーンのベイク"),
    "{} · {} · {} 帧": ("{} · {} · {} frames", "{} · {} · {} フレーム"),
    "请先采集并检查同源的独立三角低模。": (
        "Capture and inspect a matching independent triangulated low mesh first.",
        "対応する独立した三角形のローメッシュを先に収集して確認してください。"),
    "贴图目录不存在。": ("Map folder missing.", "マップ保存先がありません。"),
    "无法打开贴图目录，请检查文件位置。": (
        "Cannot open map folder. Check the file location.",
        "マップ保存先を開けません。ファイルの場所を確認してください。"),

    # scene
    "请使用未启用其他渲染覆盖的 Viewport 2.0 视口。": (
        "Use a standard Viewport 2.0 panel with no other render override.",
        "別の描画オーバーライドがない Viewport 2.0 を使用してください。"),
    "请先显示解算输出网格，并关闭模板显示。": (
        "Show the simulation output and turn off template display.",
        "計算メッシュを表示し、テンプレート表示を解除してください。"),
    "退出绘制，先选这件布料上的顶点，再启用选区。": (
        "Leave paint mode, select cloth vertices and enable the selection mask.",
        "ペイントを終了し、衣服の頂点を選択して選択マスクを有効にしてください。"),
    "绘制期间输入已改变，请检查拓扑和权重图后重试。": (
        "Inputs changed during painting. Check topology and weights.",
        "ペイント中に入力が変わりました。トポロジとウェイトを確認してください。"),
    "请使用可编辑的本地布料并解锁权重属性。": (
        "Use editable local cloth and unlock its weights.",
        "編集可能なローカルクロスのウェイトをロック解除してください。"),
    "布面、权重、缓存或控制器发生变化，请重新检查。": (
        "Surface, weights, cache or control changed. Check again.",
        "表面、ウェイト、キャッシュまたは制御が変わりました。再確認してください。"),
    "请选择有效的缓存帧，或切回输入动画。": (
        "Choose a valid cached frame or switch to input.",
        "有効なキャッシュフレームを選ぶか入力に切り替えてください。"),
    "当前布面与磁盘缓存不符，请先核对回放。": (
        "Surface differs from disk cache. Check playback.",
        "ディスクのキャッシュと異なります。再生を確認してください。"),
    "当前缓存与布料不符，请重新核对版本。": (
        "Cache and cloth differ. Verify the version.",
        "キャッシュとクロスが一致しません。版を確認してください。"),
    "在约束页选中对应约束，选择控制器后点「使用当前选择」。": (
        "In Constraints, choose the constraint, select a control and click Use Selection.",
        "「拘束」で対象の拘束を選び、コントローラを選択して「選択を使用」を押してください。"),
    "在约束页重新拾取目标，更新绑定偏移。": (
        "Pick the target again in Constraints to update the offset.",
        "「拘束」で対象を再指定してオフセットを更新してください。"),
    "请回到起始帧，在 Setup（配置）页绑定静止帧。": (
        "Go to the start frame and bind the rest frame in Setup.",
        "開始フレームに戻り、「設定」で静止フレームをバインドしてください。"),
    "请切到起始帧，在 Setup（配置）页绑定静止帧。": (
        "Go to the start frame and bind the rest frame in Setup.",
        "開始フレームで「設定」から静止フレームをバインドしてください。"),
    "请先在 Cache（缓存）页切回输入动画。": (
        "Switch to input animation in Cache first.",
        "「キャッシュ」で入力に切り替えてください。"),
    "网格拓扑已改变，请重新绑定静止帧。如有固定顶点，先在约束页清除。": (
        "Topology changed. Clear fixed vertices in Constraints before rebinding the rest frame.",
        "トポロジが変わりました。「拘束」で固定を解除し、静止フレームを再バインドしてください。"),
    "请使用本地布料，并解锁需要修改的属性。": (
        "Use local cloth and unlock the attributes you need.",
        "ローカルクロスを使い、必要な属性のロックを解除してください。"),
    "请选择当前布料上的部分顶点。": (
        "Select a subset of the active cloth's vertices.",
        "現在のクロスの一部の頂点を選択してください。"),
    "请只选择当前布料上的顶点。": ("Select vertices only on the active cloth.", "現在のクロスの頂点だけを選択してください。"),
    "选区包含其他网格，请只选择当前布料上的顶点。": (
        "Selection includes other meshes. Select vertices only on the active cloth.",
        "他のメッシュが含まれています。現在のクロスの頂点だけを選択してください。"),
    "请在约束页重新设置或清除固定顶点。": (
        "Reset or clear fixed vertices in Constraints.",
        "「拘束」で固定頂点を設定し直すか解除してください。"),
    "请在 Constraints（约束）页固定顶点、设置跟随权重或创建约束。": (
        "Fix vertices, set follow weights or add constraints in Constraints.",
        "「拘束」で固定、追従ウェイト設定、または拘束の作成を行ってください。"),
    "请先在约束页选择跟随输入，为布料顶点设置权重。": (
        "Choose Follow Input in Constraints and set vertex weights.",
        "「拘束」で「入力に追従」を選択し、頂点ウェイトを設定してください。"),
    "点序已变动，请在约束页清空跟随图并重新设置。": (
        "Vertex order changed. Clear and repaint the follow map in Constraints.",
        "頂点順が変わりました。「拘束」で追従を消去し、設定し直してください。"),
    "点序已变动，请重建对应约束。": (
        "Vertex order changed. Recreate the constraint.",
        "頂点順が変わりました。拘束を作成し直してください。"),
    "检查目标和上级变换的缩放，避免零缩放。": (
        "Check target and parent transforms for zero scale.",
        "対象と親のスケールがゼロになっていないか確認してください。"),
    "请在材质页重新指定物理材质。": (
        "Reassign a physical material in Materials.",
        "「マテリアル」で物理マテリアルを割り当て直してください。"),
    "请检查该帧是否改变了三角索引或点序。": (
        "Check triangle indices and vertex order at this frame.",
        "このフレームの三角形インデックスと頂点順を確認してください。"),

    # resolution
    "请先选择衣件。": ("Select a garment first.", "先に衣服を選択してください。"),
    "起始帧 {} · 最小三角高 {:.5g} mm · 布厚 {:.5g} mm": (
        "Start {} · Minimum triangle height {:.5g} mm · Thickness {:.5g} mm",
        "開始 {} · 最小三角形高さ {:.5g} mm · 厚さ {:.5g} mm"),
    "\n{} 个面过密，最小的是面 {}。请调整局部网格，保留布厚所需的间隙。": (
        "\n{} dense faces. Smallest face ID {}. Adjust the local mesh to allow for thickness.",
        "\n過密面 {} 個、最小面 ID {}。厚さの分だけ間隔を確保してください。"),
    "\n{} 个面接近临界值，仍需检查建场结果。": (
        "\n{} faces near the limit. Check initialization.",
        "\n{} 面が限界に近いため初期化結果を確認してください。"),
    "场景或衣件已变更，请重新检查。": ("Scene or garment changed. Check again.", "シーンまたは衣服が変わりました。再確認してください。"),
    "检查结果已变化，请重新检查。": ("Result changed. Check again.", "結果が変わりました。再確認してください。"),
    "时间已变化，请重新检查。": ("Time changed. Check again.", "時刻が変わりました。再確認してください。"),

    # diagnostics
    "第 {} 帧": ("Frame {}", "フレーム {}"),
    " · 第 {} 步": (" · Step {}", " · ステップ {}"),
    "顶点 {} 跟随偏差 {:.4f} mm，超过 0.5 mm。": (
        "Vertex {} tracking error {:.4f} mm exceeds 0.5 mm.",
        "頂点 {} の追従誤差 {:.4f} mm が 0.5 mm を超えました。"),
    "跟随偏差超过 0.5 mm。": ("Tracking error exceeds 0.5 mm.", "追従誤差が 0.5 mm を超えました。"),
    "提高跟随强度或子步数，并检查运动空间。": (
        " Increase follow strength or substeps and check available space.",
        "追従強度かサブステップを増やし、動作空間を確認してください。"),
    "初始接触距离不足，请先分开衣片与碰撞体。": (
        "Initial clearance too small. Separate cloth and colliders.",
        "初期間隔が不足しています。クロスとコライダを離してください。"),
    "碰撞体运动经过固定点 {}，请调整固定范围或目标轨迹。": (
        "Collider crosses fixed vertex {}. Adjust the fixed region or target path.",
        "コライダが固定頂点 {} を通ります。固定範囲か対象の軌道を調整してください。"),
    "接触间隙不足。检查手部与身体之间的空间、厚度和跟随强度。": (
        "Insufficient clearance. Check hand-to-body spacing, thickness and follow strength.",
        "間隔不足です。手と身体の間隔、厚さ、追従強度を確認してください。"),
    "合并网格面": ("Combined face", "結合面"),
    "布料面": ("Cloth face", "クロス面"),
    " {} {}，碰撞面 {}。": (" {} {}, collider face {}.", " {} {}、衝突面 {}。"),
    "建场失败。请打开任务目录中的 engine.log，检查初始自交、布厚与碰撞间隙。": (
        "Initialization failed. Check engine.log in the job folder, initial intersections, thickness and clearance.",
        "初期化失敗。ジョブの engine.log、初期の自己交差、厚さ、接触間隔を確認してください。"),
    "牛顿迭代达到上限。请增加每帧子步，并检查抓取目标附近的挤压。": (
        "Newton iteration limit reached. Increase substeps and check compression near the grab target.",
        "ニュートン反復の上限です。サブステップを増やし、つかむ位置の圧迫を確認してください。"),
    "线搜索未收敛。请缩小单步位移并检查接触。": (
        "Line search failed. Reduce motion per step and check contact.",
        "ラインサーチが収束しません。移動量を減らし接触を確認してください。"),
    "解算未完成。请检查此时的运动和接触，详细原因见任务日志。": (
        "Simulation incomplete. Check motion, contact and the job log.",
        "計算未完了です。動き、接触、ジョブログを確認してください。"),
    "静止帧有过密三角形，请在解算页点击检查并定位问题面。": (
        "Dense triangles at rest. Use Check in Simulation to locate them.",
        "静止時に過密な三角形があります。「シミュレーション」で確認して特定してください。"),
    "碰撞面索引发生变化，请保持点序和三角索引不变。": (
        "Collider indices changed. Preserve vertex order and triangle indices.",
        "衝突面のインデックスが変わりました。頂点順と三角形インデックスを維持してください。"),
    "布料三角索引发生变化，请保持点序和拓扑不变。": (
        "Cloth indices changed. Preserve vertex order and topology.",
        "クロス面のインデックスが変わりました。頂点順とトポロジを維持してください。"),
    "最大跟随偏差": ("Peak tracking error", "最大追従誤差"),
    "最小可见余量": ("Minimum visible clearance", "最小表示面間隔"),
    "最小代理余量": ("Minimum proxy clearance", "最小プロキシ間隔"),
    "最多受控点": ("Peak driven vertices", "最大制御頂点数"),
    "最大有效权重和": ("Peak total effective weight", "最大有効ウェイト合計"),
    "最大加权均方根误差": ("Peak weighted RMS error", "最大加重 RMS 誤差"),
    "最大单点偏差": ("Peak vertex error", "最大頂点誤差"),
    "首次解除": ("First release", "最初の解放"),

    # rebind
    "请退出绘制并选中要检查的约束。": (
        "Finish painting and choose a constraint to check.",
        "ペイントを終了し、確認する拘束を選択してください。"),
    "约束已经变化，请重新选择。": ("Constraint changed. Select it again.", "拘束が変わりました。選択し直してください。"),
    "绑定帧无效，请检查约束。": ("Invalid bind frame. Check the constraint.", "バインド時刻が無効です。拘束を確認してください。"),
    "已到第 {:g} 帧。请核对当前布面和缓存版本，再检查绑定。": (
        "At frame {:g}. Check the cloth and cache before inspecting the binding.",
        "フレーム {:g} です。クロスとキャッシュを確認してからバインドを検査してください。"),
    "输入动画 · 使用当前帧显示的输入布面": ("Input animation · Current input surface", "入力アニメーション · 現在の入力面"),
    "缓存 {} · 采样帧 {} · {}": ("Cache {} · Sample {} · {}", "キャッシュ {} · サンプル {} · {}"),
    "缓存 {} 子步": ("Cache substeps {}", "キャッシュ {} サブステップ"),
    "诊断缓存": ("Diagnostic cache", "診断キャッシュ"),
    " · 场景 {} 子步": (" · Scene substeps {}", " · シーン {} サブステップ"),
    "（不同）": (" (different)", "（相違あり）"),
    "此约束只读。请检查引用、节点锁或绑定位置属性锁。": (
        "Read-only constraint. Check references and node or position locks.",
        "読み取り専用です。参照、ノードや位置のロックを確認してください。"),
    "权重全为零。请先为需要约束的顶点设置权重。": (
        "All weights are zero. Set vertex weights first.",
        "ウェイトがすべてゼロです。頂点ウェイトを設定してください。"),
    "已存布点与当前布面一致，无需更新。": ("Stored positions already match the surface.", "保存位置と現在の表面は一致しています。"),
    "Maya 撤销已关闭。请开启撤销再更新。": (
        "Enable Maya Undo before updating.",
        "更新前に Maya の元に戻す機能を有効にしてください。"),
    "有权重": ("Weighted", "ウェイトあり"),
    "满权重": ("Full weight", "最大ウェイト"),
    "整件布料": ("Whole cloth", "クロス全体"),
    "当前目标": ("Current targets", "現在の対象"),
    "更新后目标": ("New targets", "更新後の対象"),
    "前三行比较保存的世界位置与当前布面。后两行比较有权重点的驱动目标与布面，未乘动画强度。整件布料按等权计算，其他行按顶点权重计算。": (
        "The first three rows compare stored positions with the current surface. The last two compare weighted targets before applying strength. Only the whole cloth row uses equal weights.",
        "上3行は保存位置と現在の表面を比較します。下2行は強度適用前の対象と表面を比較します。クロス全体のみ等配分で、他は頂点ウェイトを使用します。"),
    "更新后目标仍有偏移。请检查绑定帧的控制器动画。若需重设目标偏移，请单独拾取目标。": (
        "Offsets remain. Check the control at bind time. Pick the target again to reset the offset.",
        "ずれが残ります。バインド時の制御を確認してください。オフセットを再設定する場合だけ対象を再指定します。"),
    "本次只有零权重点会改变，将影响以后为这些点增加权重的结果。": (
        "Only zero-weight points change. This affects future painting.",
        "ゼロウェイトの点だけが変わります。後からウェイトを加えると影響します。"),
    "更新将替换此约束的全部 {} 个布点。保留目标偏移矩阵、权重和动画，不替换缓存。褶皱和接触可能变化，请另算一版比较。": (
        "Replace all {} positions. Keep target offset, weights, animation and cache. Compare folds and contact with a new solve.",
        "全 {} 点を置き換えます。オフセット、ウェイト、動き、キャッシュを維持します。別の計算でしわや接触を比較してください。"),
    "Pyrrha · 检查绑定位置": ("Pyrrha · Check Binding", "Pyrrha · バインド位置確認"),
    "{} · 绑定帧 {:g}": ("{} · Bind frame {:g}", "{} · バインドフレーム {:g}"),
    "范围": ("Scope", "範囲"),
    "点数": ("Vertices", "頂点数"),
    "最大 (mm)": ("Max (mm)", "最大 (mm)"),
    "峰值点号": ("Peak vertex", "最大頂点 ID"),
    "关闭": ("Close", "閉じる"),
    "确认更新布点": ("Update Bind Positions", "バインド位置を更新"),
    "场景、工程或约束已有变化。": ("Scene, project or constraint changed.", "シーン、プロジェクトまたは拘束が変わりました。"),
    "未更新。请关闭窗口并重新检查。\n": ("No update. Close and check again.\n", "更新していません。閉じて再確認してください。\n"),
    "已更新 {} 的绑定布点，可撤销。旧缓存保留，请另算一版。": (
        "Updated bind positions for {}. Undo is available. The old cache remains. Simulate again.",
        "{} のバインド位置を更新しました。取り消せます。既存キャッシュは残ります。再計算してください。"),
    "请先点「到绑定帧」回到第 {:g} 帧，核对显示布面。": (
        "Use Go to Bind Frame to return to frame {:g} and check the surface.",
        "「バインド時刻へ」でフレーム {:g} に戻り表面を確認してください。"),

    # wrap_remove
    "结果材质与原网格不一致。请先保存并统一两边的材质分配。": (
        "Material assignments differ. Save and align them first.",
        "マテリアルが異なります。保存して割り当てを合わせてください。"),
    "结果上有顶点偏移。请先保存这部分修改。": ("Save vertex edits on the result first.", "結果の頂点編集を先に保存してください。"),
    "请先保留并移走结果上的自定义属性。": (
        "Save and remove custom attributes on the result first.",
        "結果のカスタム属性を保存して移動してください。"),
    "请先处理下列外部连接，解除不会代为删除。": (
        "Resolve the external connections below. Unbinding leaves them intact.",
        "下記の外部接続を処理してください。解除時には削除されません。"),
    "请先保存并移走结果上的下游变形或历史。": (
        "Save and move downstream deformers or history first.",
        "下流デフォーマや履歴を保存して移動してください。"),
    "请先核对并解锁相关属性。": ("Check and unlock related attributes.", "関連属性を確認しロックを解除してください。"),
    "无法解除。请核对原网格、结果及连接。\n": (
        "Cannot unbind. Check the source, result and connections.\n",
        "解除できません。元のメッシュ、結果、接続を確認してください。\n"),
    "解除回绑并恢复原网格": ("Unbind Wrap and Restore Mesh", "ラップを解除して元に戻す"),
    "保留原网格、蒙皮、动画和材质。驱动衣件与缓存保持不变。": (
        "Keep the original mesh, skin, animation and materials. The driver and cache stay unchanged.",
        "元のメッシュ、スキン、動き、マテリアルを保持します。ドライバとキャッシュは変わりません。"),
    "移除所列结果形状、回绑节点及其权重和显示设置。可用 Maya 撤销。": (
        "Remove the listed output shape, wrap node, weights and display settings. Maya Undo is available.",
        "一覧の出力形状、ラップノード、ウェイト、表示設定を削除します。Maya で取り消せます。"),
    "返回": ("Back", "戻る"),
    "确认解除": ("Unbind", "解除を確定"),
    "恢复 {}\n移除 {}\n节点 {}": ("Restore {}\nRemove {}\nNode {}", "復元 {}\n削除 {}\nノード {}"),
    "早期场景未记录结果 ID。请核实上方形状路径。": (
        "Legacy scene without an output ID. Verify the shape path above.",
        "旧シーンに結果 ID がありません。上のパスを確認してください。"),
    "将断开并保留动画曲线 ": ("Disconnect and keep animation curves ", "接続解除して保持するアニメーションカーブ "),
    "请重新选择回绑并检查。": ("Select the wrap again and check.", "ラップを選び直して確認してください。"),
    "对象或选择已变化，请重新核对。": (
        "Object or selection changed. Check again.",
        "対象または選択が変わりました。再確認してください。"),

    # wrap_scene
    "验收面记录损坏，请重新指定。": (
        "Surface record damaged. Specify surfaces again.",
        "検査面データが破損しています。再指定してください。"),
    "原目标已变更，请重新检查。": ("Source changed. Check again.", "元の対象が変わりました。再確認してください。"),
    "目标点数已变，请重新检查。": ("Vertex count changed. Check again.", "頂点数が変わりました。再確認してください。"),
    "无匹配区域": ("No matching region", "対応領域なし"),
    "朝向不符": ("Orientation mismatch", "向き不一致"),
    "超出距离": ("Too far", "距離超過"),
    "候选面过近": ("Ambiguous faces", "候補面が近すぎます"),
    "{} {} 点": ("{} · {} vertices", "{} · {} 頂点"),

    # runtime
    "CUDA Worker 未安装。诊断与缓存回放仍可用。": (
        "CUDA worker missing. Diagnostics and cache playback are available.",
        "CUDA ワーカーが未導入です。診断とキャッシュ再生は利用できます。"),
    "CUDA 运行目录无效，请检查 Worker 安装。": (
        "Invalid CUDA runtime directory. Check the worker installation.",
        "CUDA 実行フォルダが無効です。ワーカーを確認してください。"),
    "缺少原生模块 ": ("Missing native module ", "ネイティブモジュールなし "),
    "CUDA 检查超时。": ("CUDA probe timed out.", "CUDA 確認がタイムアウトしました。"),
    "CUDA 检查退出，代码 {}": ("CUDA probe exited with code {}", "CUDA 確認終了コード {}"),

    # pose_report
    "请拆开重叠的 UV，再检查目标。": ("Separate overlapping UVs and check again.", "重なる UV を分離して再確認してください。"),
    "请检查所选 UV 的面角、退化和范围，使用单块 0–1 UV。": (
        "Check UV corners, degeneracy and range within one 0–1 tile.",
        "UV の面頂点、縮退、範囲を確認し、0–1 の単一タイルを使用してください。"),
    "请检查硬边、切线和退化面。": (
        "Check hard edges, tangents and degenerate faces.",
        "ハードエッジ、接線、縮退面を確認してください。"),
    "快照或缓存发生变化，请重新采集。": (
        "Snapshot or cache changed. Capture again.",
        "スナップショットまたはキャッシュが変わりました。再収集してください。"),
    "请确认高模来自低模的线性细分，再检查绑定帧和细分分母。": (
        "Verify linear subdivision of the low mesh, bind frame and subdivision count.",
        "線形細分化、バインドフレーム、分割数を確認してください。"),
    "请检查缓存版本、回放状态和场景帧率。": (
        "Check cache, playback and frame rate.",
        "キャッシュ、再生状態、フレームレートを確認してください。"),
    "请到回绑页检查目标、接触间隔和修正上限。": (
        "Check the target, clearance and correction limit in Wrap.",
        "「ラップ」で対象、間隔、補正上限を確認してください。"),
    "磁盘空间不足，请缩小尺寸或减少帧数。": (
        "Low disk space. Reduce resolution or frame count.",
        "容量不足です。解像度かフレーム数を減らしてください。"),
    "采集期间场景已改变，请重新检查。": (
        "Scene changed during capture. Inspect again.",
        "収集中にシーンが変わりました。再確認してください。"),
    "{} 帧 · {} · 细分分母 {}": ("{} frames · {} · Subdivision {}", "{} フレーム · {} · 分割数 {}"),
    "{:,} → {:,} 面 · 每帧覆盖 {:,} 像素": (
        "{:,} → {:,} faces · {:,} pixels per frame",
        "{:,} → {:,} 面 · 各フレーム {:,} ピクセル"),
    "Z ≤ 0 占 {:.3%} · 超 {:g} mm 占 {:.2%}": (
        "Z ≤ 0 in {:.3%} · Above {:g} mm in {:.2%}",
        "Z ≤ 0 は {:.3%} · {:g} mm 超は {:.2%}"),
    "有漏采或扩边争用，请查看明细。": (
        "Check details for missed samples or padding conflicts.",
        "未収集や余白の競合があります。詳細を確認してください。"),
    "请保留 RGB 三通道，避免仅从 XY 重建正 Z。": (
        "Keep RGB. Reconstructing positive Z from XY loses information.",
        "RGB を保持し、XY から正の Z だけを再構築しないでください。"),
    "形状偏差最大 {:.2f} mm，法线图无法修正轮廓。": (
        "Peak deviation {:.2f} mm. Normal maps cannot correct the silhouette.",
        "最大偏差 {:.2f} mm。法線マップで輪郭は補正できません。"),
    "高模  {}    {:,} 点    {} 面": (
        "High  {}    {:,} vertices    {} faces",
        "高解像度  {}    {:,} 頂点    {} 面"),
    "{}  {}    {:,} 点    {} 面": (
        "{}  {}    {:,} vertices    {} faces",
        "{}  {}    {:,} 頂点    {} 面"),
    "物理版本  ": ("Simulation version  ", "計算版  "),
    "{}    {} × {}    RGB{}    绿通道{}    扩边 {} px": (
        "{}    {} × {}    RGB{}    Green {}    Padding {} px",
        "{}    {} × {}    RGB{}    緑 {}    余白 {} px"),
    "正向": ("Normal", "正方向"),
    "材料对应    分母 {}    {:,} 锚点    最大误差 {:.6g} mm": (
        "Mapping    Subdivision {}    {:,} anchors    Peak error {:.6g} mm",
        "対応    分割数 {}    {:,} アンカー    最大誤差 {:.6g} mm"),
    "UV    {} 岛    {} 条缝    {} 个镜像面    覆盖 {:,} px": (
        "UV    {} islands    {} seams    {} mirrored faces    {:,} px",
        "UV    {} シェル    {} シーム    {} 反転面    {:,} px"),
    "无像素中心    高模 {} 面    低模 {} 面    整岛 {}": (
        "No pixel centers    High {} faces    Low {} faces    {} islands",
        "ピクセル中心なし    高 {} 面    低 {} 面    {} シェル"),
    "扩边    {:,} px    跨岛争用 {:,} px": (
        "Padding {:,} px    Contested {:,} px",
        "余白 {:,} px    競合 {:,} px"),
    "接触间隔来自所选帧的回绑检查。": (
        "Clearance comes from wrap checks at selected frames.",
        "間隔は選択フレームのラップ検査値です。"),
    "接收面未检查接触间隔。几何偏差指同一材料位置在高低模间的距离。": (
        "Receiver clearance unchecked. Deviation compares corresponding material points.",
        "接触間隔は未確認です。偏差は同じ材料点間の距離です。"),
    "Z ≤ 0 像素": ("Z ≤ 0 pixels", "Z ≤ 0 画素"),
    "超 {:g} mm 像素": ("Pixels above {:g} mm", "{:g} mm 超の画素"),
    "平均偏差 mm": ("Mean error mm", "平均偏差 mm"),
    "最大偏差 mm": ("Max error mm", "最大偏差 mm"),
    "间隔下界 mm": ("Min gap mm", "間隔下限 mm"),
    "最大修正 mm": ("Max correction mm", "最大補正 mm"),
    "法线反向像素": ("Reversed pixels", "法線反転画素"),
    "未检查": ("Unchecked", "未確認"),
    "姿势烘焙 · 逐帧复核": ("Pose Baking · Frame Review", "ポーズベイク · 各フレームの確認"),
    "选择一帧可查看该帧文件。": ("Select a frame to see its files.", "フレームを選んでファイルを表示します。"),
    "检查报告 · 尚未生成贴图": ("Inspection report · No maps yet", "検査結果 · マップ未作成"),
    "打开帧目录": ("Open Frame Folder", "保存先を開く"),
    "复制法线路径": ("Copy Normal Map Path", "法線パスをコピー"),
    "请先选择一帧。": ("Select a frame first.", "フレームを選択してください。"),
    "贴图已移走。": ("Maps moved.", "マップが移動されました。"),
    "已复制第 {} 帧的法线路径。": ("Copied normal map path for frame {}.", "フレーム {} の法線パスをコピーしました。"),

    # report_dialog
    "Pyrrha · {} · {} 解算指标": ("Pyrrha · {} · {} Solver Metrics", "Pyrrha · {} · {} 計算指標"),
    "正在读取该版本的任务记录…": ("Reading job records…", "ジョブ記録を読み込み中…"),
    "对象 / 指标": ("Object / Metric", "対象 / 指標"),
    "值": ("Value", "値"),
    "跳到该帧": ("Go to Frame", "フレームへ"),
    "定位对象": ("Select Object", "対象を選択"),
    "指标文件缺失或不完整。请在任务目录检查对应记录。": (
        "Incomplete metrics. Check the job folder.",
        "記録が不完全です。ジョブフォルダを確認してください。"),
    "按子步测量，余量已扣除双方厚度半径。软约束边缘可能出现较大偏差。": (
        "Substep measurements exclude both radii from clearance. Soft constraint edges can show larger errors.",
        "各サブステップの間隔から両方の半径を引いています。ソフト拘束の境界で誤差が大きくなる場合があります。"),
    "此版本没有运动碰撞体或约束的子步记录。": (
        "No substep records for moving colliders or constraints.",
        "移動コライダまたは拘束のサブステップ記録がありません。"),
    "动画跟随": ("Follow Input", "入力に追従"),
    "抓取": ("Grab", "つかむ"),
    "固定": ("Pin", "固定"),
    "附着": ("Attach", "追従"),
    "碰撞": ("Collision", "衝突"),
    "当前对象、场景或采集状态不允许定位。请核实所选版本。": (
        "Cannot locate in the current scene or capture state. Check the version.",
        "現在のシーンまたは収集状態では特定できません。版を確認してください。"),
    "已挂载此版本。子帧指标来自求解过程，布料缓存只保存整帧。": (
        "Mounted. Subframes show solver measurements. Caches store whole frames only.",
        "マウント済み。サブフレームは計算時の測定値です。キャッシュは整数フレームのみです。"),
    "此版本未在回放。跳帧只更改时间，不切换缓存。": (
        "Inactive version. Jumping changes time only.",
        "未再生の版です。移動で時刻だけが変わります。"),

    # layer_dialog
    "联合解算 · 两件布料": ("Joint Simulation · Two Garments", "同時計算 · 2着"),
    "选择一起解算的两件布料": ("Choose two garments to simulate", "同時計算する2着を選択"),
    "另一件": ("Other garment", "もう1着"),
    "检查两件": ("Check Pair", "2着を確認"),
    "定位起始两面": ("Select Initial Faces", "初期面を選択"),
    "起始检查": ("Initial check", "初期確認"),
    "间距 mm": ("Gap mm", "間隔 mm"),
    "需大于 mm": ("Must exceed mm", "下限超 mm"),
    "余量 mm": ("Margin mm", "余裕 mm"),
    "按余量排列的起始接触检查": ("Initial contacts sorted by margin", "余裕順の初期接触確認"),
    "衣件互相碰撞，共用一组碰撞体。解算后到缓存页挂载两件，当前回放保持不变。": (
        "Both garments collide with each other and share colliders. Mount the pair in Cache after solving. Current playback stays unchanged.",
        "衣服同士が衝突し、コライダを共有します。計算後に「キャッシュ」で2着をマウントします。現在の再生は変わりません。"),
    "场景或衣件已变，请关闭后重新打开。": (
        "Scene or garment changed. Reopen this window.",
        "シーンまたは衣服が変わりました。開き直してください。"),
    "请检查两件衣服的材质、帧段和起始间距。": (
        "Check both materials, frame ranges and initial clearance.",
        "両方のマテリアル、フレーム範囲、初期間隔を確認してください。"),
    "请等待当前任务结束后重新检查。": ("Check again after the current job finishes.", "ジョブ終了後に再確認してください。"),
    "本件    ": ("Current    ", "現在    "),
    "输入已更改，请重新检查两件。": ("Inputs changed. Check both garments again.", "入力が変わりました。2着を再確認してください。"),
    " · 半径 {} mm": (" · Radius {} mm", " · 半径 {} mm"),
    "通过 · ": ("Passed · ", "合格 · "),
    "阻断 · ": ("Blocked · ", "停止 · "),
    "{} – {} 帧   ·   {:g} fps   ·   {} 子步   ·   {}": (
        "Frames {} – {}   ·   {:g} fps   ·   {} substeps   ·   {}",
        "{} – {} フレーム   ·   {:g} fps   ·   {} サブステップ   ·   {}"),
    "材质参数一致   ·   自接触已开启   ·   {} 个碰撞体": (
        "Matching materials · Self-contact on · {} colliders",
        "マテリアル一致 · 自己接触オン · コライダ {} 個"),
    "{}   {} · {:,} 点": ("{}   {} · {:,} vertices", "{}   {} · {:,} 頂点"),
    "两件与所有启用碰撞体的起始距离均通过。": (
        "Initial clearance passed for both garments and all enabled colliders.",
        "2着とすべての有効なコライダの初期間隔が合格しました。"),
    "两件的起始间距通过。没有启用的碰撞体。": (
        "Initial clearance passed. No colliders enabled.",
        "2着の初期間隔が合格しました。有効なコライダはありません。"),
    "已选起始输入的两面。视口仍在播放缓存，可在缓存页切回本件输入。": (
        "Initial faces selected. Switch from cache to garment input in Cache to see them.",
        "初期面を選択しました。「キャッシュ」でこの衣服の入力に切り替えてください。"),
    "未提交 · ": ("Not submitted · ", "未送信 · "),

    # menu
    "采集完成后再创建约束。": ("Create constraints after capture.", "収集後に拘束を作成してください。"),
    "请选择同一件布料上的顶点。": ("Select vertices on one garment.", "同じ衣服の頂点を選択してください。"),
    "请重新连接权重所属的衣件。": (
        "Reconnect the garment that owns these weights.",
        "ウェイトを持つ衣服を接続し直してください。"),
    "权重通道已变更，请重新选择。": (
        "Weight channel changed. Select it again.",
        "ウェイトチャンネルが変わりました。選択し直してください。"),
    "请先选择一件布料，并检查 ": ("Select cloth and check the connection for ", "クロスを選択して "),
    " 的连接。": (" .", " の接続を確認してください。"),

    # tasks
    "当前任务完成后再输出。": ("Export after the current job finishes.", "ジョブ終了後に出力してください。"),

    # atlas_run
    "校验请求": ("Validating request", "要求を検証中"),
    "核对姿势来源": ("Checking pose source", "ポーズ元を確認中"),
    "回读原贴图": ("Reading source maps", "元マップを読み込み中"),
    "重算像素": ("Recomputing pixels", "画素を再計算中"),
    "编码法线差异": ("Encoding normal differences", "法線差をエンコード中"),
    "打包图层": ("Packing layers", "レイヤーを梱包中"),
    "写入图层": ("Writing layers", "レイヤーを書き込み中"),
    "解包核验": ("Verifying unpacked data", "展開して検証中"),
    "发布图层": ("Publishing layers", "レイヤーを公開中"),
    "混合法线": ("Mixing normals", "法線を合成中"),
    "回读并重算": ("Reading and recomputing", "再読込・再計算中"),
    "比对结果": ("Comparing results", "結果を比較中"),
    "发布序列": ("Publishing sequence", "シーケンスを公開中"),
    "请核对图层": ("Review layers", "レイヤーを確認してください"),
    "已发布图层": ("Layers published", "レイヤー公開済み"),
    "图层核验通过": ("Layers verified", "レイヤー検証済み"),
    "已输出混合贴图": ("Mixed maps exported", "合成マップ出力済み"),
    "序列核验通过": ("Sequence verified", "シーケンス検証済み"),
    "场景或项目已切换，需重新核验": ("Scene or project changed. Verify again.", "シーンまたはプロジェクト変更。再検証してください"),

    # clip_run
    "连续拟合": ("Fitting clip", "連続フィット中"),
    "写入片段": ("Writing clip", "クリップを書き込み中"),
    "读取片段摘要": ("Reading clip summary", "クリップ概要を読み込み中"),
    "比对片段": ("Comparing clip", "クリップを比較中"),
    "片段已复核": ("Clip verified", "クリップ検証済み"),
    "片段超限": ("Clip exceeds limits", "クリップが許容範囲外です"),
    "核对场景": ("Checking scene", "シーンを確認中"),
    "请确认预览": ("Confirm preview", "プレビューを確認してください"),
    "已创建独立预览": ("Preview created", "独立プレビュー作成済み"),

    # clip_maps
    "采集拟合预览": ("Capturing fit preview", "フィットプレビューを収集中"),
    "读取贴图摘要": ("Reading map summary", "マップ概要を読み込み中"),
    "请确认贴图": ("Confirm maps", "マップを確認してください"),
    "连续贴图已复核": ("Clip maps verified", "連続マップ検証済み"),
    "核对贴图输入": ("Checking map inputs", "マップ入力を確認中"),
    "检查逐帧风险": ("Checking frame risks", "各フレームのリスクを確認中"),
    "烘焙连续贴图": ("Baking clip maps", "連続マップをベイク中"),
    "重算并比对像素": ("Recomputing and comparing pixels", "画素を再計算・比較中"),
    "重算拟合片段": ("Recomputing fit", "フィットを再計算中"),
    "复查贴图文件": ("Rechecking map files", "マップファイルを再確認中"),
    "写入贴图包": ("Writing map package", "マップを書き込み中"),
    "核对贴图回执": ("Checking map receipt", "マップ記録を確認中"),

    # material_task
    "核对贴图预览": ("Checking map preview", "マッププレビューを確認中"),
    "请确认预览材质": ("Confirm preview material", "プレビューマテリアルを確認"),
    "核对安装文件": ("Checking installation files", "適用ファイルを確認中"),
    "已安装预览材质": ("Preview material installed", "プレビューマテリアル適用済み"),

    # layer_start
    "缺少完整的起始接触检查，请加载与管理器配套的 Maya 插件。": (
        "Initial contact check incomplete. Load the matching Maya plug-in.",
        "初期接触確認が不完全です。対応する Maya プラグインを読み込んでください。"),
    "A 与 B": ("A and B", "A と B"),
    "{} 与 {}": ("{} and {}", "{} と {}"),
    "{} 面 {} 和 {} 面 {}": ("{} face {} and {} face {}", "{} 面 {} と {} 面 {}"),
    "起始帧 {} 的间距 {} mm，需大于 {} mm。请分开{}。": (
        "At frame {} the gap is {} mm and must exceed {} mm. Separate {}.",
        "開始フレーム {} の間隔は {} mm です。{} mm を超えるように {} を離してください。"),

    # layer_capture
    "请选择两件不同的布料。": ("Choose two different garments.", "異なる衣服を2着選択してください。"),
    "两件布料都要启用自接触。": ("Enable self-contact on both garments.", "両方で自己接触を有効にしてください。"),
    "先将两件布料的厚度设为相同值。": ("Match both thicknesses first.", "両方の厚さを合わせてください。"),
    "两件布料的面密度不同，请先统一材质。": ("Match both surface densities.", "両方の面密度を合わせてください。"),
    "请统一两件布料的拉伸参数。": ("Match both stretch parameters.", "両方の引張値を合わせてください。"),
    "请统一两件布料的剪切参数。": ("Match both shear parameters.", "両方のせん断値を合わせてください。"),
    "请统一两件布料的弯曲参数。": ("Match both bending parameters.", "両方の曲げ値を合わせてください。"),
    "两件布料的身份必须不同。": ("Garment IDs must differ.", "衣服 ID は異なる必要があります。"),
    "工程或衣件已改变，已停止联合采集。": (
        "Project or garment changed. Pair capture stopped.",
        "プロジェクトまたは衣服が変わりました。収集を停止しました。"),
    "未能同时采集两件布料。": ("Cannot capture both garments together.", "同時に収集できません。"),
    "采集目录变化，未提交解算。": ("Capture directory changed. Job skipped.", "収集先が変わったため送信を停止しました。"),
    "布料拓扑或身份已变化，请重新采集。": (
        "Cloth topology or ID changed. Capture again.",
        "クロスのトポロジまたは ID が変わりました。再収集してください。"),
    "联合输入摘要无效。": ("Invalid joint input digest.", "同時計算の入力ダイジェストが無効です。"),
    "两次采集的输入不同，未提交解算。请检查绑定与动画。": (
        "Captures differ. Job skipped. Check binding and animation.",
        "収集結果が異なります。バインドと動きを確認してください。"),
    "请先完成两件输入的采集与核对。": ("Capture and check both inputs first.", "両方の入力を収集して照合してください。"),
    "完成记录与本次联合任务不一致。": ("Completion record does not match the joint job.", "完了記録が同時計算と一致しません。"),

    # layer_scene
    "找不到唯一的衣件。": ("Cannot identify a unique garment.", "衣服を一意に特定できません。"),
    "显示网格的面序与采集不一致。": ("Display mesh face order differs from capture.", "表示メッシュの面順が収集時と異なります。"),
    "衣件或碰撞体已变化，请重新检查。": (
        "Garment or collider changed. Check again.",
        "衣服またはコライダが変わりました。再確認してください。"),
    "时间已变化，请重试。": ("Time changed. Retry.", "時刻が変わりました。再試行してください。"),
    "衣件已变化，请重新检查。": ("Garment changed. Check again.", "衣服が変わりました。再確認してください。"),
    "当前帧的面序与记录不一致。": ("Face order differs from recording.", "面順が記録と異なります。"),
    "请先挂载此联合版本，并让两件都显示缓存。": (
        "Mount this pair and enable cache playback for both garments.",
        "この2着をマウントして両方のキャッシュを再生してください。"),
    "至少一件已回退到输入，请核对缓存。": (
        "At least one garment reverted to input. Check the cache.",
        "入力に戻った衣服があります。キャッシュを確認してください。"),

    # layer_result
    "联合版本的两份记录不一致。": ("Joint records disagree.", "同時計算の記録が一致しません。"),
    "联合缓存路径被重定向。": ("Joint cache path redirected.", "同時キャッシュのパスが転送されました。"),
    "联合清单过大。": ("Joint manifest too large.", "マニフェストが大きすぎます。"),
    "缺少联合版本中的一件衣服。": ("One garment is missing from the pair.", "衣服が1着見つかりません。"),
    " 的拓扑或身份与联合版本不符。": (
        " has a topology or ID mismatch with the pair.",
        " のトポロジまたは ID がペアと一致しません。"),
    "共同完成记录与两件结果不符。": (
        "Joint completion record differs from the results.",
        "完了記録が両方の結果と一致しません。"),
    "黑 0 保留原动画，白 1 跟随驱动。\n混合总量仍生效。请核对接触状态。\nEsc 取消当前笔，Q 退出。": (
        "Black (0) keeps animation. White (1) follows the driver.\nGlobal blend still applies. Check contact.\nEsc cancels the stroke. Q exits.",
        "黒 (0) で元の動き、白 (1) で追従します。\n全体のブレンドも有効です。接触を確認してください。\nEsc でストロークを取り消し、Q で終了します。"),
    "黑 0 · 白 1　修改权重后请核对旧缓存。\nEsc 取消当前笔，Q 退出。": (
        "Black 0 · White 1. Recheck the cache after painting.\nEsc cancels the stroke. Q exits.",
        "黒 0 · 白 1。変更後にキャッシュを再確認してください。\nEsc でストロークを取り消し、Q で終了します。"),
    "解算器": ("Solver", "ソルバ"),
    "布料": ("Cloth", "クロス"),
    "物理材质": ("Material", "マテリアル"),
    "面板语言": ("Panel language", "パネル言語"),

    # Output job messages
    "请先安装配套烘焙程序 PyrrhaBakeWorker.exe。": ("Install the matching PyrrhaBakeWorker.exe first.", "対応する PyrrhaBakeWorker.exe をインストールしてください。"),
    "校验文件不完整。": ("Incomplete verification file.", "検証ファイルが不完全です。"),
    "烘焙程序返回的指纹无效。": ("Invalid fingerprint from the bake worker.", "ベイクのフィンガープリントが無効です。"),
    "请选择当前衣件或它的回绑目标。": ("Select the garment or its wrap target.", "衣服またはそのラップ対象を選択してください。"),
    "请先在回绑页检查间隔，或选择回绑前的蒙皮。": ("Check clearance in Wrap or select the original skin.", "「ラップ」で間隔を確認するか元のスキンを選択してください。"),
    "请选择一张独立的低模网格。": ("Select an independent low mesh.", "独立したローメッシュを選択してください。"),
    "请核对高模缓存与目标网格的连接。": ("Check the high mesh cache and target connections.", "高解像度キャッシュと対象の接続を確認してください。"),
    "衣件已改变，请重新选择。": ("Garment changed. Select it again.", "衣服が変わりました。選択し直してください。"),
    "实际采集对象已改变，请重新选择。": ("Capture target changed. Select it again.", "収集対象が変わりました。選択し直してください。"),
    "已有烘焙任务。": ("A bake is already running.", "ベイク実行中です。"),
    "衣件、动画或审核信息有变，请重新采集并检查。": ("Garment, animation or review changed. Capture and inspect again.", "衣服、動き、検査情報の変更後は再収集して確認してください。"),
    "姿势快照已改变，请重新采集。": ("Pose snapshot changed. Capture again.", "ポーズが変わりました。再収集してください。"),
    "写入取消请求失败 · ": ("Cannot write cancellation request · ", "キャンセル要求の書き込み失敗 · "),
    "工程已切换，请重新采集。": ("Project changed. Capture again.", "プロジェクトが変わりました。再収集してください。"),
    "烘焙程序返回了多份结果。": ("Bake worker returned multiple results.", "ベイク結果が複数あります。"),
    "未知的烘焙阶段。": ("Unknown bake phase.", "不明なベイク段階です。"),
    "烘焙程序返回了其他姿势或目标。": ("Unexpected pose or target in bake results.", "ベイク結果のポーズまたは対象が異なります。"),
    "请核对低模和各帧风险后再烘焙。": ("Check the low mesh and frame risks before baking.", "ベイク前にローメッシュと各フレームのリスクを確認してください。"),
    "交付的贴图与已检查快照不一致。": ("Maps differ from the reviewed snapshot.", "マップが検査時と一致しません。"),
    "已核对 {} 组姿势贴图": ("Verified {} sets of pose maps", "ポーズマップ {} 組を検証済み"),
    "烘焙程序意外停止。": ("Bake worker stopped unexpectedly.", "ベイクが予期せず停止しました。"),
    "烘焙程序异常退出": ("Bake worker exited unexpectedly", "ベイクが異常終了しました"),
    "第 {} 帧 · {}": ("Frame {} · {}", "フレーム {} · {}"),
    "找不到此版 Maya 的 mayapy.exe。可单独输出变形序列。": ("mayapy.exe missing for this Maya version. Export the sequence alone.", "対応する mayapy.exe がありません。シーケンスだけを出力できます。"),
    "请先选择这件布料或它的回绑结果。": ("Select this cloth or its wrap result.", "このクロスまたはラップ結果を選択してください。"),
    "请到回绑页检查间隔，或明确允许未检查的回绑。": ("Check clearance in Wrap or allow unchecked wraps.", "「ラップ」で間隔を確認するか未確認のラップを許可してください。"),
    "请按当前间隔检查模式重新预检。": ("Check again with the current clearance mode.", "現在の間隔モードで再確認してください。"),
    "Alembic 需要完整的 UV 或无 UV 的网格。也可只导出序列。": ("Alembic requires complete UVs or none. You can export the sequence alone.", "Alembic は完全な UV または UV なしが必要です。シーケンスだけでも出力できます。"),
    "无法唯一定位结果网格，请检查回绑和缓存连接。": ("Cannot identify one output mesh. Check wrap and cache connections.", "出力が一意ではありません。ラップとキャッシュ接続を確認してください。"),
    "目标、动画或版本已变，请重新检查输出。": ("Target, animation or version changed. Check export again.", "対象、動き、版が変わりました。出力を再確認してください。"),
    "预检后目标或缓存已变，请重新检查输出。": ("Target or cache changed after inspection. Check export again.", "検査後に対象かキャッシュが変わりました。出力を再確認してください。"),
    "已有输出任务。": ("An export is already running.", "出力中です。"),
    "后台状态与输出任务不符。": ("Worker status differs from the export job.", "ワーカー状態が出力ジョブと一致しません。"),
    "取消请求写入失败 · ": ("Cannot write cancellation request · ", "キャンセル要求の書き込み失敗 · "),
    "绑定输入": ("Bind input", "バインド入力"),
    "运动": ("Motion", "モーション"),
    " · 第 {} 帧": (" · Frame {}", " · フレーム {}"),
    "输出清单与提交的序列不匹配。": ("Manifest differs from the submitted sequence.", "マニフェストが送信したシーケンスと異なります。"),
    "mayapy 异常退出 · {}": ("mayapy exited unexpectedly · {}", "mayapy 異常終了 · {}"),
    "已通过 Alembic 回读": ("Alembic readback verified", "Alembic 再読込確認済み"),
    "已生成变形序列": ("Deformation sequence created", "変形シーケンスを作成しました"),
    "已保留变形序列": ("Deformation sequence retained", "変形シーケンスは保持されました"),
    "混合贴图": ("Mixed maps", "合成マップ"),
    "褶皱图层": ("Wrinkle layers", "しわレイヤー"),
    "未采用结果，文件可能已发布。请切回原工程核验。": ("Result skipped. Files may be published. Verify in the original project.", "結果を適用しませんでした。公開済みの可能性があるため元のプロジェクトで確認してください。"),
    "程序异常退出。": ("Worker exited unexpectedly.", "ワーカーが異常終了しました。"),
    "核对中立层、来源和旋转风险后再发布。": ("Review the neutral layer, sources and rotation risks before publishing.", "公開前に基準レイヤー、入力元、回転リスクを確認してください。"),
    "{} 层 · {} 个区域": ("{} layers · {} regions", "{} レイヤー · {} 領域"),
    "共 {} 帧": ("{} frames", "{} フレーム"),
    "{} 至 {} 帧": ("Frames {} to {}", "フレーム {} ～ {}"),
    " · 首次超限在第 {} 帧": (" · First exceeded at frame {}", " · 最初の超過フレーム {}"),
    "已取消，已有文件保持不变。": ("Cancelled. Existing files kept.", "キャンセルしました。既存ファイルは保持されます。"),
    "请核对当前衣件、接收面与碰撞目标。": ("Check garment, receiver and collision targets.", "衣服、受け側、衝突対象を確認してください。"),
    "第 {} 帧首次超出误差上限，只有诊断信息。": ("Frame {} first exceeded the limit. Diagnostics only.", "フレーム {} で初めて上限を超えました。診断のみです。"),
    "核对采样点和中点": ("Checking samples and midpoints", "サンプルと中点を確認中"),
    "请检查报告，再确认创建独立预览。": ("Review the report before creating a separate preview.", "レポートを確認して独立プレビューを作成してください。"),
    "已创建 ": ("Created ", "作成済み "),
    "检查已释放，请重新核对场景。": ("Review released. Check the scene again.", "確認を解除しました。シーンを再確認してください。"),
    "已停止核对，未创建预览。": ("Check stopped. No preview created.", "確認停止。プレビュー未作成です。"),
    "正在等待后台任务结束。": ("Waiting for background job to finish.", "バックグラウンド処理の終了待ちです。"),
    "取消标记写入失败，将忽略进程结果 · ": ("Cannot write cancellation marker. Ignoring result · ", "キャンセル情報を書けないため結果を無視します · "),
    "已取消，不使用本次结果。": ("Cancelled. Result discarded.", "キャンセルして結果を破棄しました。"),
    "拟合程序异常退出。": ("Fit worker exited unexpectedly.", "フィットが異常終了しました。"),
    "请查看局部误差并核对当前网格。": ("Inspect local errors and check the current mesh.", "局所誤差と現在のメッシュを確認してください。"),
    "拟合超出误差上限，未生成可安装点列。": ("Fit exceeds limit. No positions available to install.", "フィットが上限を超えました。適用する位置データはありません。"),
    "已安装 {}，请重新采集并检查后再烘焙。": ("Installed {}. Capture and inspect again before baking.", "{} を適用しました。ベイク前に再収集して確認してください。"),
    "已释放上次检查，请重新采集预览。": ("Previous review released. Capture the preview again.", "前回の確認を解除しました。プレビューを再収集してください。"),
    "已停止，未授予复核结果。已写完的贴图包可以重新复核。": ("Stopped before approval. Completed maps can be verified again.", "承認前に停止しました。完成マップは再検証できます。"),
    "请检查实际风险和文件大小，再确认整组烘焙。": ("Check risks and file sizes before baking all frames.", "一括ベイク前にリスクとファイルサイズを確認してください。"),
    "已复核 {} 帧 · {}": ("Verified {} frames · {}", "{} フレーム検証済み · {}"),
    "已停止采集拟合预览。": ("Preview capture stopped.", "プレビューの収集を停止しました。"),
    "等待后台程序停止。": ("Waiting for the worker to stop.", "ワーカーの停止待ちです。"),
    "取消标记写入失败，将忽略结果 · ": ("Cannot write cancellation marker. Ignoring result · ", "キャンセル情報を書けないため結果を無視します · "),
    "第 {:g} 帧": ("Frame {:g}", "フレーム {:g}"),
    "请确认只更换独立预览的材质。": ("Confirm replacement of only the independent preview material.", "独立プレビューだけのマテリアル変更を確認してください。"),
    "正在逐文件核对。": ("Checking each file.", "各ファイルを確認中です。"),
    "已停止，未安装材质。": ("Stopped. Material unchanged.", "停止しました。マテリアルの変更はありません。"),
    "已更换独立预览的材质，可一次撤销。": ("Preview material replaced. One undo restores it.", "プレビューのマテリアルを変更しました。一度で取り消せます。"),
    "场景或工程已切换，请重新核对。": ("Scene or project changed. Check again.", "シーンまたはプロジェクトが変わりました。再確認してください。"),
    "请重新核对独立预览。": ("Check the separate preview again.", "独立プレビューを再確認してください。"),
}
