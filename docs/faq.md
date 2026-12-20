# 常见问题 / FAQ

## 这是 Makera 官方工具吗？/ Is this an official Makera tool?

不是。nccheck 是独立的社区工具，与 Makera 公司无隶属、背书或合作关系。它读的文件格式（Studio 导出的 `.nc` 与工程 `.mks`）是 Makera 的产品产生的，这正是它存在的理由，但判定逻辑与数据模型与官方无关。

No. nccheck is an independent community tool with no affiliation, endorsement or sponsorship from Makera. The file formats it reads (Studio-exported `.nc` and project `.mks`) are produced by Makera's products — that is its reason to exist — but its verdict logic and data model are its own.

## 支持哪些机器和 Studio 版本？/ Which machines and Studio versions?

检查模型是为 Makera Z1 / Z1 Pro 家族建的（插件里出厂带这个机型层）。引擎本身与机型无关：任何能给出可达盒、禁区与上限的机器都可以建插件（见 [configuration.md](configuration.md) 例三），但出厂只有这一个机型的公布层。`.mks` 解析针对 `scene_v3` 场景格式； Studio 改格式时解析器会干净报错而不是猜（见 [formats.md](formats.md)）。

The check model is built for the Makera Z1 / Z1 Pro family (the shipped model layer). The engine itself is model-agnostic: any machine you can describe with a reachable box, forbidden zones and caps can get a plugin (see worked example (iii) in [configuration.md](configuration.md)), but only this family's published layer ships. `.mks` parsing targets the `scene_v3` scene format; when Studio changes the format, the parser errors cleanly instead of guessing (see [formats.md](formats.md)).

## 为什么文件里分不出 Z1 和 Z1 Pro？/ Why can't the file tell a Z1 from a Z1 Pro?

因为 Studio 自己就不写区别：两台机器的真实导出在 `MACHINE` 块里写同一个 `id` 与机器名，`.mks` 机器块亦然。所以 nccheck 的变体比较只在声明带显式变体标记时进行；登记册是 Pro 而文件声明不了变体时，报告发 INFO「变体未比」留痕，绝不误报成不一致。这不是检查器的缺陷，是输入数据的粒度上限。按本页的分类，这是原理性限制：文件没写的区别，任何版本都比不出来。

Because Studio itself writes no distinction: real exports from both machines carry the same `id` and machine name in the `MACHINE` block, and likewise in the `.mks` machine block. nccheck therefore compares variants only when a declaration carries an explicit variant marker; when the registry is a Pro and the file cannot state a variant, the report leaves an INFO 'variant not compared' — never a false mismatch. This is a granularity limit of the input data, not a checker defect. In this FAQ's terms it is a principled limit: a distinction the file does not carry cannot be compared by any version.

## 它会修改我的文件吗？/ Does it modify my files?

不会。检查器对一切输入只读：`.nc` / `.mks` 只读解析； Studio 刀具库以只读方式打开（带 WAL 时打开的是临时副本）。它唯一会写的文件是你显式要求输出的：审计的 `--tl0-out` 证据 JSON，以及你自己重定向的报告。它不与机器通信，不发送任何指令。

Never. The checker is read-only on every input: `.nc` / `.mks` are parsed read-only; the Studio library database is opened read-only (a temporary copy when WAL sidecars are present). The only files it ever writes are ones you explicitly ask for: the audit's `--tl0-out` evidence JSON, and reports you redirect yourself. It never talks to the machine and never sends it instructions.

## 它在本地运行吗？数据去哪？/ Does it run locally? Where does my data go?

完全本地。纯 Python 标准库，无网络调用、无遥测、无账号。你的机器实测数据（单机插件）本来就只存在于你本地的 JSON 文件里。

以后若加遥测，会先公告且必须由你主动 opt-in：不 opt-in，就不会做任何 discovery，也不会收集或发送任何连接信息。

nccheck 没有发控制机器命令的计划：它查文件，不驱动机器。

Fully locally. Pure Python standard library, no network calls, no telemetry, no accounts. Your machine's measured data (the unit plugin) lives only in your local JSON files to begin with.

If telemetry is ever added, it will be announced first and strictly opt-in: without opting in, there is no discovery and no connection information is collected or sent.

nccheck has no plans to send machine-control commands: it checks files, it does not drive machines.

## 它能替代 Studio 自带的模拟吗？/ Does it replace Studio's own simulation?

不能，也不试图。Studio 的模拟按它自己的机型模型演刀路； nccheck 按**你登记的这台实机**（实测可达盒、G54、对刀仪位置、上限）核同一份文件，并给出可脚本化的结论与退出码。两者是不同的层：模拟看"刀路长什么样"，nccheck 看"这台机器能不能安全地走它"。

No, and it does not try. Studio's simulation plays the toolpath against its own model of the machine; nccheck verifies the same file against **your registered unit** (measured reachable box, G54, setter position, caps) and returns a scriptable verdict and exit code. They are different layers: the simulation shows what the toolpath looks like; nccheck asks whether this machine can safely run it.

## 它能替代开切前的人工预检吗？/ Does it replace the human pre-flight check?

不能。文件检查看不见的东西永远存在：主轴上实际装的是哪支刀、板上有没有没登记的销和工具、坯料是不是报告里假设的那一块。nccheck 垫在人工预检**之前**，把能在文件层拦下的先拦下，让人工预检专注于实物层。上面列的这几样都属原理性限制，不是待补功能：信息产生在实物层、从不进文件 （见下文「能力边界」一节）。

No. Some things are invisible to any file checker: which tool is actually in the spindle, unregistered pins and tools left on the plate, whether the blank is the one the report assumed. nccheck sits **in front of** the human pre-flight check — it catches what can be caught at the file layer so the human check can concentrate on the physical layer. Everything in that list is a principled limit, not a pending feature: the information is created at the physical layer and never enters any file (see "The hard boundary" below).

## 为什么从网上下载的文件总是 tool-data FAIL？/ Why do downloaded files always FAIL tool-data?

多半是同刀异名：对方文件头写一种语言/命名，你的库里同一支刀是另一个名字，而检查器按名核对。先逐条分：刀号、刀径都对得上而只有名字不同 → 命名差异；刀径也对不上 → 真问题。但别把整份报告一起放行：同一份外来文件里可能同时有真的超限（例如对方按他的机器设的转速超过你的登记上限，`modal` WARN）—— 逐项判，别整份判。详见指南「检查别人的文件」。

Usually it is the same tool under a different name: the author's header names it in another language or scheme than your library's entry, and the check compares names. Triage each finding: number and diameter agree, only the name differs → naming; the diameter disagrees too → a real problem. But do not wave the whole report through: the same foreign file can carry a genuine exceedance (e.g. a spindle speed set for the author's machine, above your registered cap — a `modal` WARN). Judge per check, not per file. See the guide's "checking someone else's file".

## 为什么我的 .mks 结论比导出的 .nc 弱？/ Why is my .mks verdict weaker than the exported .nc's?

因为工程里存的几何更少：只有切削与近表面运动，没有安全高度快移、没有快移/进给之分。`.mks` 检查是工程阶段检查，能在出 NC 之前拦下参数、深度、坯料相对的问题；机器运动的最终真相是导出的 NC，开切前照常查 `.nc`。两边结论不同不是 bug，是覆盖不同（见 [formats.md](formats.md) 的覆盖限度）。其中没存下来的快移不是「尚未支持」：那信息根本不在工程文件里，就 `.mks` 输入而言是原理性的—— 补法是查导出的 NC，不是等新版本。

Because a project stores less geometry: cutting and near-surface motion only — no safe-height rapids, no rapid/feed distinction. A `.mks` check is a project-stage check that catches parameter, depth and stock-relative problems before export; the exported NC is the final truth of machine motion, and is what you check before a cut. The two verdicts differing is not a bug; it is different coverage (see the coverage limits in [formats.md](formats.md)). The unstored rapids are not a "not yet": that information is not in the project file at all, which makes the limit principled for `.mks` input — the remedy is checking the exported NC, not waiting for a new version.

## machine-identity 为什么只是 WARN 不是 FAIL？/ Why is machine-identity only a WARN?

因为文件仍可检查—— 错的只是"参数可能属于另一台机器"这个前提需要人确认。把它定成 FAIL 会让"我故意拿 A 机型文件对 B 机型参数试一下"这类正当用法直接中断；定成 WARN 保证你一定看见它，同时不剥夺你的裁定权。

Because the file can still be checked — what is wrong is only the premise "the parameters may belong to another machine", which needs a human's confirmation. Making it a FAIL would hard-stop legitimate uses like deliberately trying model A's file against model B's parameters; a WARN guarantees you see it without taking the decision away from you.

## 我能给自己的机型/机器建插件吗？/ Can I add my own machine model or unit?

能，而且这正是插件设计的目的。机型：复制示例机型插件、填身份与公布参数；单机：写身份（品牌+型号必填）+ 实测覆盖即可。你声明的机型在公共集里没有也没关系—— 单机自备完整参数即独立加载。完整步骤与三个例子见 [configuration.md](configuration.md)。

Yes — that is what the plugin design is for. A model: copy the example model plugin and fill in the identity and published parameters. A unit: identity (brand + model are mandatory) plus your measured overrides. Your declared model need not exist in the public set — a complete unit plugin loads standalone. Full steps and three worked examples are in [configuration.md](configuration.md).

## 有中文输出吗？/ Is there Chinese output?

有。`--lang zh`，或设环境变量 `NCCHECK_LANG=zh`（优先级： `--lang` > 环境变量 > 英文）。英文与简体中文两套目录完整对齐；JSON 报告的结构与字段名不随语言变。

Yes. `--lang zh`, or the environment variable `NCCHECK_LANG=zh` (precedence: `--lang` > env > English). The English and Simplified Chinese catalogues are complete and aligned; JSON structure and field names never change with locale.

## 商业使用怎么算？/ What about commercial use?

本项目以 PolyForm Noncommercial 1.0.0 发布：个人与非商业使用免费；**商业使用须事先取得作者的书面许可**。联系方式见仓库根目录 `LICENSE` 与 README 的许可一节。

The project is published under the PolyForm Noncommercial License 1.0.0: personal and other noncommercial use is free; **commercial use requires the author's prior written permission**. See `LICENSE` in the repository root and the licence section of the README for the contact route.

## 报告和我在机器上看到的不一致，怎么办？/ The report disagrees with my machine — what do I do?

先别信任何一边：按报告头确认参数身份与来源是不是你这台机器的，再确认实测方法。确认是检查器错了，请开 issue 附输入文件、完整报告与你的实测依据—— 检查器是确定性的，可复现的反例是最好的 bug 报告。

Trust neither side first: check the report header — are the identity and source really your machine's? — then re-check your measurement method. If the checker is wrong, open an issue with the input file, the full report, and your measurement: the checker is deterministic, so a reproducible counterexample is the best possible bug report.

# 能力边界：哪些事 nccheck 永远查不了 / The hard boundary: what nccheck can never check

先说原理：文件检查器只能核两样东西—— 文件里写了什么，以及文件内容与你声明的机器数据（登记册、刀具库、障碍物声明）结合能推出什么。运行时在机器上产生、从不写入任何文件的信息，不在任何文件里，任何版本都变不出来。下面这些就属于这一类—— 不是「还没做」，是原理上做不了，请不要按「以后会支持」去期待它们：

- **机器侧探得的工件原点 / 各工件坐标系偏置值**：探针在开跑时在实机上建立，只存在于控制器里，从不写入要检查的文件。
- **机器侧设定的 Z0**：探出来的还是手动设的，都是运行时在机器上产生的值，文件里没有。
- **实时自动找平形貌**：找平网格是开跑时在实机上逐点测出来的；文件至多带「是否找平」这类设置，测得的形貌不在任何文件里。
- **探针 / 对刀仪的标定精度**：那是物理测量本身准不准的问题，不是文件内容—— 文件检查器核不了测量的质量。
- **「这份 NC 会让 Studio 崩吗？」—— 回答不了**：另一个程序会不会崩，是它自己的运行时行为，文件检查器无法预测。nccheck 能给的只有独立解析：它干净读过，说明「文件本身是坏的」可能性降低，但不保证 Studio 不崩（Studio 在合法文件上也可能崩）；反过来，它报了问题，也不证明 Studio 就一定会崩。
- **Gerber 等 CAM 源文件的正确性**：nccheck 读的是 CAM 生成出来的刀路文件，不读 CAM 的输入；源图形对不对要在 CAM 里核（生成结果错了，倒可能在文件层现形）。
- **实物层事实**：主轴上实际装的是哪支刀、板上有没有没登记的销与工具、坯料是不是假设的那一块—— 都在文件之外，归人工预检。

The principle, in one sentence: a file checker can only verify what the file contains, and what follows from the file combined with the machine data you declare (registry, tool library, obstacle declarations). Information that is created on the physical machine at run time and is never written into any file is in no file — and no version can conjure it. The items below are that class: not "not yet", but impossible in principle. Please do not expect them in any future version.

- **The work origin / work-offset values probed on the machine**: established by the probe on the physical machine at run time; they live in the controller and are never written into the file being checked.
- **A Z0 set on the machine**, whether probed or set by hand: a value created on the machine at run time; it is in no file.
- **The live auto-levelling map**: the levelling grid is measured point by point on the physical machine at run time; a file may carry the levelling *setting*, never the measured surface.
- **Probe / tool-setter calibration accuracy**: that is the quality of a physical measurement, not file content — a file checker cannot grade a measurement.
- **"Will this NC file make Studio crash?" — unanswerable**: whether another program crashes is that program's own run-time behaviour, which no file checker can predict. What nccheck does offer is an independent parse: a clean read makes "the file itself is malformed" less likely, but does not guarantee Studio won't crash (Studio can crash on a valid file); and a problem nccheck flags does not prove Studio will crash either.
- **The correctness of Gerber and other CAM source files**: nccheck reads the toolpath files CAM generates, not CAM's inputs; source geometry must be verified in the CAM (though a wrong result may still surface at the file layer).
- **Physical-layer facts**: which tool is actually in the spindle, unregistered pins or tools left on the plate, whether the blank is the one assumed — all outside every file; they belong to the human pre-flight check.

# 来自社区的问题 / From the community

以下问题收集自 Makera 用户社区的真实提问（已匿名化并通用化，不带出处与署名）。每条都按 nccheck 现在能查什么、查不了什么如实作答—— 能查的说怎么查，查不了的明说查不了。凡说到查不了，本节都会标明类别：是尚未支持（原理上可做、已登记为未来事项），还是原理上永不可查（那信息根本不在文件里，任何版本都一样）—— 后者会写明原因，免得你去等一个永远不会来的功能。

The questions below were collected from real posts in the Makera user community (anonymised and generalised — no sources, no names). Each answer states honestly what nccheck can and cannot check today. Where an answer says "cannot", it says which kind: not yet (possible in principle, and recorded as future work), or impossible in principle (the information is in no file, for any version, ever) — the latter always comes with the reason, so you never wait for a feature that cannot exist.

## CAM 里仿真没问题，上机后刀却往模型里扎、Z 跑到负值—— 原点/坐标系错位，开切前怎么发现？/ My CAM simulation looks fine, but on the machine the tool plunges into the model and Z goes negative — how do I catch an origin/coordinate mismatch before cutting?

先查文件自己声明的坐标系：Studio 导出的文件头带原点声明 （哪个角、Z 在顶面还是底面），nccheck 按声明把整份刀路折算回板架，再用 z-floor 与 travel-box 核—— 原点声明与刀路对不上、深度穿过坯料底面、坐标跑出可达盒，都会在开切前报出来。但要分清界限：nccheck 验的是**文件声明的**坐标系自不自洽；机器上探针实际建立的工件坐标系在不在同一个位置，是上机对刀的事，任何文件检查器都看不见。这不是待补的功能，是原理性限制：那个值是开跑时在机器上产生的，从不写入任何文件（见上文「能力边界」一节）。

Start with the frame the file declares about itself: a Studio export's header carries an origin declaration (which corner, Z at the top or the bottom face), and nccheck folds the whole toolpath back into the plate frame from that declaration, then applies the z-floor and travel-box checks — a declaration that disagrees with the path, depths that pass through the bottom of the stock, or coordinates outside the reachable box are all reported before you cut. One boundary to keep clear: nccheck validates the frame the file *declares*; whether the work offset the probe actually established on the machine sits in the same place is a machine-side matter no file checker can see. That is not a missing feature but a principled limit: the value is created on the machine at run time and is never written into any file (see "The hard boundary" above).

## 预览里毛坯和原点显示不对、刀路在毛坯外面，但据说文件能跑—— 信预览还是信文件？翻面后原点怎么确认？/ The preview shows the stock and origin wrong and the path outside the stock, but the file supposedly runs — trust the preview or the file? And how do I confirm the origin after a flip?

信文件—— 前提是你查的是**导出的文件本身**。nccheck 读的就是即将上机的那份 `.nc` / `.mks`，不读预览、不读 CAM 工程的显示状态：预览是渲染层的解释，文件是机器要执行的指令，两者冲突时以文件为准，用检查结论对预览的显示问题下判断。翻面加工要泼一盆冷水：`.mks` 里翻面 setup 的坐标系在工程内无法折算回板架，nccheck 把这类 setup 的板架类检查明确标为不适用（not applicable），而不是假装查过—— 翻面后的原点确认仍然靠上机重新对刀与定位销，文件层只能核翻面前的那一面。这一点同样是原理性的：翻面后的位置信息根本不在工程数据里，不是检查器没做，而是没有东西可查。

Trust the file — provided you check the *exported file itself*. nccheck reads the `.nc` / `.mks` that is about to run, not the preview and not the CAM project's display state: the preview is a rendering-layer interpretation, the file is what the machine will execute, and when they disagree the file wins — use the check verdict to judge the preview, not the other way round. One cold shower for two-sided work: a flipped setup inside an `.mks` cannot be folded back into the plate frame from the project data, so nccheck marks the frame checks for such setups explicitly not applicable instead of pretending to have checked them. Confirming the origin after a flip still comes down to re-probing and registration pins on the machine; the file layer can only vouch for the pre-flip side. That too is principled: the post-flip position is simply not in the project data — there is nothing for any checker to check.

## 对好刀、设了定位点，开切后刀却在材料上方空切——Z 高度不对，开切前怎么发现？/ The tool is set and the origin probed, but the cut starts centimetres above the material — how do I catch a wrong Z height beforehand?

分文件侧与机器侧。文件侧：报告会列出这份文件的实际 Z 范围与每道工序的切深（对照你登记的坯料厚度与 Z 原点声明折算）—— 文件里的 Z 原点写错了面（顶面写成底面之类），深度数字立刻就不对版，z-floor 也会报。机器侧：刀设好了、定位点也探了，但机器上的 Z0 本身偏了几厘米—— 这件事不写在任何文件里，nccheck 和任何文件检查器一样看不见；那一类空切只能靠上机后的首刀观察与人工预检拦。把话说死：这是原理上查不了，不是版本问题——Z0 是运行时在机器上产生的值，不落进任何文件，今后任何版本的文件检查器都一样看不见。

Split it into file side and machine side. File side: the report lists the file's actual Z range and each operation's cutting depth, folded against your registered stock thickness and the declared Z origin — if the file's Z origin names the wrong face (bottom instead of top, say), the depth numbers are visibly wrong and the z-floor check fires. Machine side: the tool is set, the point is probed, but the machine's Z0 itself is off by centimetres — that fact is written in no file, and nccheck, like every file checker, cannot see it. That class of air-cutting is caught only by watching the first pass and by the human pre-flight check. To be blunt: this is impossible in principle, not a version gap — Z0 is a value created on the machine at run time and written into no file, so no future version of any file checker will see it either.

## 刀路会不会撞到定位挡块和固定螺丝？CAM 里要给夹具留多少避让？/ Will the toolpath hit my stops and hold-down screws? How much clearance do fixtures need in CAM?

分两层。机器自带的对刀仪/定位器是核心禁区：nccheck 用你登记的定位器位置生成 setter-zone，刀路扫掠（含主轴盒的外伸）压到就报，不需要你每次声明。你自己的挡块、压板、螺丝属于**项目级障碍物**：用 `--obstacle` 把每件的板架包围盒与顶高声明出来，检查器拿同一套扫掠逻辑核它们，还会核障碍物之间、障碍物与定位器禁区的重叠。「留多少避让」没有通用数字—— 避让就是你声明的障碍物几何本身：把实物量准、包围盒画对，间隙自然体现在盒与刀路的距离里；声明里没写的障碍物，检查器看不见。这也是原理性的：检查器只能核输入里声明过的几何，没声明的实物不在任何输入里，任何版本都一样。

Two layers. The machine's own tool setter / locator is a core forbidden zone: nccheck builds the setter-zone from your registered setter position and reports any toolpath sweep (including the spindle box's overhang) that enters it — no per-job declaration needed. Your own stops, clamps and screws are **project obstacles**: declare each one's plate-frame bounding box and top height with `--obstacle`, and the checker runs the same sweep logic against them, including overlap between obstacles and against the setter zone. There is no universal clearance number — the clearance *is* the obstacle geometry you declare: measure the physical objects accurately, draw the boxes right, and the gap shows up as the distance between box and toolpath. An obstacle you do not declare is an obstacle the checker cannot see. That is principled, too: the checker can only verify geometry that some input declares; an undeclared physical object is in no input, in any version.

## 轮廓从零件内部起刀、钻孔从工件下面穿过；标定动作撞坏探头—— 进刀、退刀、空移和标定动作会不会撞，开切前怎么查？/ Entries start inside the part, drills pass under the workpiece, a calibration move broke a probe — can entries, retracts, rapids and calibration moves be checked beforehand?

文件内的运动可以查，而且不分快慢：nccheck 对定位器禁区的扫掠，快移（G0）与进给一视同仁—— 快移撞定位器同样 FAIL，不会因为「只是空移」放行；进刀点落在不该落的区域、退刀路径扫过禁区，同样在扫掠里现形。钻孔深度穿过坯料底面由 z-floor 拦。但机器自己的标定/对刀动作（回零、测长、探针标定循环）不是文件内容，是固件与向导在运行时生成的运动，任何文件里都没有—— 这类撞探头事故文件检查拦不住，只能靠机边操作规程。这不是功能缺口，是原理边界：那些运动从不落进任何文件（见上文「能力边界」一节）。

Motion that is in the file can be checked, at any speed: nccheck's sweep against the setter zone treats rapids (G0) and feed moves identically — a rapid into the setter is a FAIL too, never waved through as "only a travel move". Entry points landing where they should not, and retract paths sweeping the zone, show up in the same sweep. Drilling deeper than the stock is caught by the z-floor check. But the machine's own calibration and probing cycles (homing, tool-length measurement, probe calibration) are not file content — they are motion the firmware and wizard generate at run time and exist in no file. A file checker cannot intercept that class of probe crash; only machine-side operating procedure can. That is not a feature gap but the principled boundary: those motions are written into no file (see "The hard boundary" above).

## CAM 里设的起始深度、偏置没按预期生效—— 怎么确认生成的刀路真的按设置走了？/ My CAM start depth / offset settings did not take effect — how do I confirm the generated path actually followed them?

绕开设置，直接查产物：nccheck 从不读你的 CAM 设置，它读的是**生成出来的文件**—— 实际深度、实际进给、实际转速全从刀路本身提取，再对照你的登记册与刀具库核。设置有没有生效，不用猜：文件里的第一层深度、最终深度与你设的数对不对得上，报告里逐项列着。CAM 升级后某个选项悄悄失效，只要它改变了生成的刀路，就会在文件层现形；它若只改了界面没改输出，那也没有什么可拦的。

Bypass the settings and check the product: nccheck never reads your CAM settings — it reads the *generated file*. Actual depths, feeds and speeds are extracted from the toolpath itself and checked against your registry and tool library. Whether a setting took effect is not a matter of guessing: the first-layer depth and final depth in the file either match what you set or they do not, and the report lists them item by item. If a CAM update silently breaks an option and that changes the generated path, it shows up at the file layer; if it changed only the UI and not the output, there is nothing to catch.

## 下载的 .nc 导入 Studio 直接崩溃，或者按开始什么都不动—— 怎么判断是文件问题还是设置问题？/ A downloaded .nc crashes Studio on import, or pressing start does nothing — file problem or settings problem?

用一个独立于 Studio 的读者先读一遍：nccheck 与 Studio 没有共用代码，它能干净解析并出报告，说明「文件本身是坏的」可能性降低，嫌疑就转向 Studio 的导入设置与工程配置；它若报解析错误，会点名文件坏在哪一行、哪一处—— 那就是文件问题，不用在设置里翻找。注意这一步只分「文件 vs 设置」：文件干净不等于文件适合你的机器，适合与否是报告里其余检查的事，两步分开走。最后把一个期待说死：你若问的是「这份 NC 会不会让 Studio 崩」—— 这个问题原理上回答不了：另一个程序会不会崩是它自己的运行时行为，文件检查器预测不了；干净解析不保证 Studio 不崩（它在合法文件上也可能崩），报了问题也不证明它一定会崩。

Read it first with a reader that owes Studio nothing: nccheck shares no code with Studio, so if it parses the file cleanly and produces a report, "the file itself is malformed" becomes less likely and suspicion shifts to Studio's import settings and project configuration; if it reports a parse error, it names the line and place where the file is broken — that is a file problem, and no amount of settings-hunting will fix it. Note this step only separates "file vs settings": a clean file is not automatically a file fit for your machine — fitness is what the rest of the report is for. Keep the two steps separate. And one question to close off explicitly: if what you are asking is "will this NC file make Studio crash?" — that is unanswerable in principle: whether another program crashes is that program's own run-time behaviour, which no file checker can predict. A clean parse does not guarantee Studio won't crash (it can crash on a valid file), and a flagged problem does not prove it will.

## 分享的项目只给了 G 代码，没写刀长和料厚—— 只看文件，怎么知道它假定的刀长/料厚和我的不一样？/ A shared project ships only G-code, with no tool length or stock thickness stated — from the file alone, how do I know what it assumed?

文件其实写了，只是写在机器读的地方：Studio 导出的文件头（`.mks` 是工程参数）里有刀具与坯料声明—— 哪支刀、什么直径、坯料多大、多厚。nccheck 把这些声明逐项抽出来，对照**你的**刀具库与登记册核：它假定的刀在你库里不存在或参数对不上、它假定的料厚与你登记的坯料不同，都会报出来。这正是检查别人文件的标准流程；唯一常见的假警报是同刀异名（对方命名与你库里不同），逐条分名与径即可（见上文「为什么下载的文件总是 tool-data FAIL」）。

The file does state it — in the places machines read: a Studio export's header (an `.mks`'s project parameters) declares the tools and the stock — which tool, what diameter, what stock size and thickness. nccheck extracts each declaration and compares it against *your* tool library and registry: a tool it assumed that your library does not have, parameters that disagree, or an assumed stock thickness different from your registered blank are all reported. This is exactly the standard foreign-file workflow; the one common false alarm is the same tool under a different name, which you triage name-vs-diameter item by item (see "Why do downloaded files always FAIL tool-data?" above).

## 用第三方 CAM 或改过的其他机型后处理器出的文件能直接跑吗？会不会带这台机器不支持的命令？/ Can I run files from a third-party CAM or a modified post for another machine? Could they carry commands this machine does not support?

nccheck 的解析器与 modal 检查会把两类问题摆到台面上：解析不了的命令、畸形的行会被点名报出；转速/进给越过你登记的上限、缺失必要的模态声明也会 FAIL。文件里带了这台机器方言之外的指令，通常就死在解析或模态这一层。但把话说满：nccheck 不是一台完整的方言模拟器—— 它核的是它建模的那组命令与模态，不保证穷举固件接受/拒绝的每一个边角；解析通过只说明「没有撞上已知的墙」，第一次跑陌生后处理器的文件仍建议空跑一遍再正式开切。注意这一条与原理性限制不同：它属于「尚未穷举」—— 更完整的方言建模在原理上做得到，现版本只是没有声称穷举。

nccheck's parser and modal check put two classes of problem on the table: commands it cannot parse and malformed lines are named in the report; spindle speeds and feeds beyond your registered caps WARN, and an inch-unit declaration (G20) FAILs. A file carrying instructions outside this machine's dialect usually dies at exactly this parse/modal layer. To be precise about scope: nccheck is not a complete dialect emulator — it checks the command and modal set it models, and does not promise to enumerate every corner the firmware accepts or rejects. A clean parse means "hit no known wall"; for a file from an unfamiliar post-processor, an air run before the real cut is still good practice. Note this one is *not* a principled limit: it is a "not yet" — a more complete dialect model is possible in principle; the current version simply does not claim exhaustiveness.

## 后处理器出来的是 .cnc，机器要 .nc—— 改个扩展名就能用吗？/ My post outputs .cnc but the machine wants .nc — can I just rename the extension?

能，而且 nccheck 对待它一视同仁：检查的是文件**内容**，扩展名只是标签——`.cnc` 文件会被以与 `.nc` 完全相同的方式解析与检查，结论不因改名而变。反过来也成立：一个坏文件改叫 `.nc` 也不会变好。先用 nccheck 查一遍内容，查过了再改名上机，顺序不要反。

Yes, and nccheck treats it identically: what is checked is the file's *content* — the extension is only a label. A `.cnc` file is parsed and checked in exactly the same way as an `.nc`, and renaming changes no verdict. The converse also holds: a bad file renamed to `.nc` does not get better. Check the content with nccheck first, then rename and run it — in that order.

## 同一份文件换台机器跑（Z1 / Z1 Pro / Carvera 等），项目还分版本—— 下错版本会怎么样？开切前怎么确认文件是给这台机器的？/ The same file on a different machine (Z1 / Z1 Pro / Carvera…), and projects ship per-model versions — what happens with the wrong version, and how do I confirm a file targets my machine?

先看文件声明与参数归属对不对得上：nccheck 的 machine-identity 检查把文件声明的机型与你所用登记册（插件）的机型身份逐项比，对不上就 WARN 并把两边身份都写在报告里—— 下错版本最常见的下场就是在这里被拦下人工确认。今天的覆盖范围如实说：机型插件出厂带 Z1 家族，文件在 Z1 与 Z1 Pro 之间本身就分不出来（见上文专条），身份比对只到文件能声明的粒度；Carvera 等其他品牌目前没有出厂机型插件—— 插件格式是开放的，谁都可以按 [configuration.md](configuration.md) 给自己的机型建一个，建好之后同一套身份核对就对它生效。没有出厂插件属于 「尚未」类，不是原理限制—— 数据补上即可，不需要检查器改什么原理。

Start with whether the file's declaration and your parameters belong to each other: nccheck's machine-identity check compares the model identity the file declares against the identity of the registry (plugin) you check it with, and on a mismatch it WARNs with both identities printed in the report — the most common fate of a wrong-version download is being stopped here for a human decision. Today's coverage, stated plainly: the shipped model plugins cover the Z1 family; files themselves cannot distinguish a Z1 from a Z1 Pro (see the dedicated entry above), so identity comparison only reaches the granularity the file can declare. Other brands such as Carvera ship with no model plugin yet — the plugin format is open, anyone can build one for their machine following [configuration.md](configuration.md), and once built, the same identity checking applies to it. A missing shipped plugin is a "not yet", not a principled limit — supply the data and the same checking applies; nothing about the checker has to change in principle.

## 切到一半机器索要一把我没有的刀；没提示换刀直接下刀打穿—— 开切前怎么核对文件用到的刀和我手头的刀对不对得上？/ Mid-cut the machine asked for a tool I don't own; another file cut with no tool-change prompt and punched through — how do I reconcile the file's tools against mine beforehand?

这正是 tool-data 检查的本职：文件里出现的**每一把**刀都会被抽出来，对照你的刀具库逐项核—— 刀号、名称、直径、柄径与库记录对不上，或者文件索要的刀在你库里根本不存在，开切前就是 FAIL，不用等切到一半才发现。文件缺换刀声明、刀号与实际调用对不上这类文件层的不一致，也在同一检查与模态检查里现形。界限照例说清：nccheck 核的是文件与**你的库**之间的一致性；库里登记错了（比如实物刀与库记录不符），文件层再一致也救不了—— 库的准确性是人工预检的地盘。而且这一点是原理性的：检查器比对的是文件与库记录，两边都是记录，实物本身不在任何一边里，任何版本都核不了实物与记录是否相符。

This is the tool-data check's core job: *every* tool the file calls is extracted and reconciled against your tool library item by item — number, name, diameter and shank checked against the library record, and a tool the file demands that your library does not contain at all is a FAIL before you start, not a surprise mid-cut. A file missing its tool-change declarations, or tool numbers that disagree with the calls, likewise surfaces in this check and the modal check. The usual boundary applies: nccheck reconciles the file against *your library*; if the library itself is wrong (the physical tool does not match its record), file-layer consistency cannot save you — the library's accuracy belongs to the human pre-flight check. That part is principled: the checker compares a file against records — both sides are records, and the physical tool itself is in neither, so no version can verify that a record matches the physical tool.
