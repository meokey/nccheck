# 检查与结论参考 / Checks & findings reference

每项检查一个条目，固定模板：**查什么 / 何时触发 / 严重度 / 怎么办**。检查 ID 是稳定标识（报告、JSON 与本文档共用），不随语言变。每个 G/M 码的覆盖状态（modeled / known-skip / unknown-WARN）与每机型 unknown 数据见[覆盖范围](coverage.md)。

**严重度哲学 / Severity philosophy**

- **FAIL** = 刀刃或主轴盒进入禁区几何（事故类），或身份/数据硬矛盾。 任一 FAIL → 结论 FAIL、退出码 1。
- **WARN** = 估算级数据（结论在容差带内会翻）、部分覆盖、或需要人裁定的出入。 WARN 不影响退出码，但永远不会被藏起来。
- **SKIP** = 输入不足、本项未跑；报告永远写明原因。
- **INFO**（发现级）= 判定依据与留痕：用了哪层数据、哪部分没核。

**总 verdict / Overall verdict**：FAIL > WARN > SKIP > PASS 汇总—— 有 WARN 或 SKIP 的运行永不报裸 PASS；退出码仍只认 FAIL（WARN/SKIP 退出 0）。

目录 / Contents: [machine-identity](#machine-identity) · [travel-box](#travel-box) · [setter-zone](#setter-zone) · [z-floor](#z-floor) · [tool-data](#tool-data) · [modal](#modal) · [north-overhang](#north-overhang) · [gantry-fit](#gantry-fit) · [zone-overlap](#zone-overlap) · [spindle-box](#spindle-box) · [project-data](#project-data) · [stock-bounds](#stock-bounds) · [tool-consistency](#tool-consistency) · [审计结论](#审计结论--audit-findings) · [伸出长出处层级](#伸出长出处层级--stickout-source-tiers)

One entry per check, in a fixed template: **What it catches / When it fires / Severity / What to do**. Check IDs are stable identifiers shared by reports, JSON output and this document; they never change with locale. Per-code coverage states (modeled / known-skip / unknown-WARN) and per-machine unknown data are on the [coverage page](coverage.md).

- **FAIL** = blade or spindle box inside forbidden geometry (the accident class), or a hard identity/data contradiction. Any FAIL → verdict FAIL, exit code 1.
- **WARN** = estimate-grade data (the verdict would flip inside a tolerance band), partial coverage, or a discrepancy a human must judge. WARNs never affect the exit code and are never hidden.
- **SKIP** = inputs missing, the check did not run; the report always states why.
- **INFO** (finding level) = the basis of a verdict: which data tier was used, what was not covered.

The overall verdict aggregates FAIL > WARN > SKIP > PASS — a run with warnings or skipped checks never reports a bare PASS; the exit code stays FAIL-only (WARN/SKIP exit 0).

---

## machine-identity

机器身份与登记册参数归属 / Machine identity vs registry parameters

**查什么 / What it catches.** 待检文件自报的机型，与检查所用参数所属的机器，是否是同一台（类）机器。 参数永远属于某台具名机器；给 A 机型做的文件拿 B 机型的参数核，几何结论再精确也是错的。

**何时触发 / When it fires.** 文件有机器声明（NC 表头 `;@MKR|MACHINE|`、或 .mks 工程机器块）且登记册带身份块时才比对：品牌、型号在两边都有值且不同 → 出入；变体只在声明本身带显式变体标记时才比——Studio 的 NC 表头与 .mks 都把 Z1 Pro 写成与 Z1 相同的机器名，所以"声明里没写 Pro"不等于 "声明了非 Pro"：登记册带变体而文件声明不了时，只发 INFO 「变体未比」。 文件没声明 → SKIP；登记册无身份块 → SKIP 并注明。

**严重度 / Severity.** 出入 = WARN（永不 FAIL：文件仍可检查，但你必须看见参数可能属于另一台机器）；一致 = INFO。

**怎么办 / What to do.** 确认你选对了机器（`--machine`），或给登记册补上正确的身份块；如果文件确实是给另一机型做的，换该机型的插件再核。

相关配置 / Related config: `machine` 身份块（见 [configuration.md](configuration.md)）。

Whether the machine the file declares is the machine the checking parameters belong to. Parameters always belong to a named machine; judging a file made for model A by model B's parameters is wrong no matter how precise the geometry is.

It compares only when the file declares a machine (the NC header `;@MKR|MACHINE|`, or the .mks machine block) and the registry carries an identity block. Brand/model compare when both sides state them. A variant compares only when the declaration carries an explicit variant marker — Studio NC headers and .mks projects name a Z1 Pro exactly like a Z1, so "no Pro in the declaration" is not "declared non-Pro": when the registry names a variant the file cannot state, an INFO records that the variant went uncompared. No declaration → SKIP; no identity block in the registry → SKIP, noted.

Mismatch = WARN (never FAIL: the file can still be checked, but you must see that the parameters may belong to another machine); match = INFO.

Confirm you selected the right machine (`--machine`), or fix the registry's identity block; if the file really was made for another model, re-check it with that model's plugin.

---

## travel-box

刀心位于可达盒内 / Tool centre inside reachable box

**查什么 / What it catches.** 每段刀路的刀心（起点与终点）是否在登记册的刀心可达盒内。 出盒意味着主轴要去它到不了的地方—— 至多是 soft limit 停机，但也说明文件或 G54 前提错了。

**何时触发 / When it fires.** 任一端点出盒（容差 0.01 mm）即触发。 坐标系经 Studio 表头证实时按板架核；无表头的手写文件坐标系无法确认，同一触发降级为 WARN 并注明。 另有刀盘外伸：刀心在盒内、但刀盘（按刀半径）伸出盒界 → WARN（齐平加工时刀盘在板外空中外伸属正常，但要确认悬出区域无障碍）。

**严重度 / Severity.** 刀心出盒 = FAIL（坐标系未证实则 WARN）；刀盘外伸 = WARN；无任何刀路 = SKIP。

**怎么办 / What to do.** 先核 G54 与文件坐标系是否与登记册前提一致，再核文件本身是不是给这台机器出的。 不要靠"机器自己会停"放行—— 停机点可能在撞上别的东西之后。

相关配置 / Related config: `reachable_box_plate`、`frames`。

Whether every move's tool centre (start and end points) stays inside the registry's tool-centre reachable box. Leaving the box means the spindle is being sent somewhere it cannot go — a soft-limit stop at best, and a sign the file or the G54 premise is wrong.

Any endpoint outside the box (0.01 mm tolerance) fires it. With a Studio-verified frame the verdict is at full strength; for headerless hand-written files the frame is unconfirmed and the same trigger degrades to WARN, noted. Frame verification requires a substantive header before the first move (at least two substantive blocks, one of them MACHINE, TOOL, or STOCK); a lone or trailing header block verifies nothing, and late TOOL/MACHINE/STOCK blocks never apply retroactively. Separately, a tool centre inside the box whose disc (at tool radius) overhangs the box edge is a WARN — surfacing passes legally overhang in open air, but you must confirm the overhang region is clear. Moves whose tool diameter is unknown WARN inside this check: their disc overhang is unverified, never a radius-zero pass.

Centre outside = FAIL (WARN when the frame is unverified); disc overhang = WARN; no motion at all = SKIP.

First verify the G54 / frame premise against the registry, then whether the file was made for this machine at all. Do not rely on "the machine will stop itself" — the stop may come after something else is hit.

---

## setter-zone

对刀仪禁区（3D 刀刃扫掠） / Tool-setter forbidden zone (3D blade sweep)

**查什么 / What it catches.** 刀刃的三维扫掠体是否碰对刀仪 （测长仪）。 对每段刀路按其自身高度区间取低于对刀仪顶面 （+余量）的子段，刀盘扫掠该子段与柱体相交 = 撞刀。 柱体按包围半径（根部直径）全高建模—— 上下两段直径不同、分界高度未测，全高取大半径是保守方向。

**何时触发 / When it fires.** 两个嵌套体积：**柱体本身**— 扫掠相交即触发，进给与快速一律； **避让方区**（由中心 ± `zone_half_size` 派生，已含设计余量）—— 进给段进入触发，快速段进入只警告（快速在高空的段落由高度子段逻辑先行过滤，只有真的低空穿区才报）。 整份文件没有任何可知高度的段 → SKIP。

**严重度 / Severity.** 碰柱 = FAIL；进给入避让区 = FAIL；快速入避让区 = WARN。 坐标系未证实的文件不降级本检查的柱体判定口径之外—— 注意 .mks 流程无快移/进给之分，合成段一律按进给对待（保守）。

**怎么办 / What to do.** 这是事故类，没有"应该没事"的放行方式：改刀路或改摆位，让低空段绕开对刀仪；若怀疑登记的柱体位置/半径不对，回到机器上重测 `setter` 节再核。

相关配置 / Related config: `setter`（`centre`、 `zone_half_size`、`column_radius`、`top_height`）、 `defaults.setter_margin` / `--margin`。

**已知缺口 / Known gap.** 对刀仪电线自底板下穿出、在北缘外固定后向上延伸，上升段位于底板北缘外数毫米处。 超尺寸板北缘悬出会压上升段，找平刀盘扫北缘条带时也可能够到它。 本检查只建模柱体，**不查电线上升段**；上升段位置可登记在 unit 配置的 `setter_cable` 节（见 configuration.md），刀心禁区检查待实现。

Whether the blade's 3D swept volume touches the tool setter. For each move, the sub-segment actually below the setter top (plus margin) is intersected, as a swept disc, with the column. The stepped column (root wider than the top disc, step height unmeasured) is modelled at its bounding radius over the full height — the conservative direction.

Two nested volumes: **the column itself** — a swept intersection fires, for feed and rapid moves alike; **the avoidance square** (derived as centre ± `zone_half_size`, already carrying design margin) — feed moves entering fire, rapid moves entering warn (the height sub-segment logic filters high traverses first; only genuinely low crossings are reported). A file with no height-known segment at all → SKIP.

Column hit = FAIL; feed into the avoidance zone = FAIL; rapid into the zone = WARN. In the .mks flow there is no rapid/feed distinction, so synthesised segments are all treated as feed (conservative).

This is the accident class — there is no "probably fine" override: change the toolpath or the placement so low moves stay clear of the setter; if you suspect the registered column position/radius is wrong, re-measure the `setter` section at the machine and re-check.

The tool-setter cable exits under the plate, is clipped outside the north edge, and rises a few millimetres beyond it. An oversize board overhanging north presses the rising segment, and a surfacing disc sweeping the north strip can reach it. This check models the column only and **does not check the cable rise**; the rise band can be recorded in the unit config's `setter_cable` section (see configuration.md), and a tool-centre exclusion check for it is still to be implemented.

---

## z-floor

Z 地板（不捅穿） / Z floor (no plunge-through)

**查什么 / What it catches.** 最深进给段相对坯料底面的余量：切穿坯料会打到底板/牺牲板面，深度链（测高、TL0、坯厚）任一环错了都会在这里露馅。

**何时触发 / When it fires.** 余量 = 坯厚 + 最深 Z（Z 为负值）。 余量 < −留皮（默认 0.3 mm）→ 穿了；−留皮 ≤ 余量 < 留皮 → 薄于标准留皮。 没有坯厚（命令行、文件头、材料规格三处都没有）→ SKIP；没有进给段 → SKIP。

**严重度 / Severity.** 穿透 = FAIL；留皮不足 = WARN；余量充足 = INFO（写明最深 Z 与余量）。

**怎么办 / What to do.** 先确认坯厚来源对不对（报告头写了来源：命令行/文件头/材料规格），再查工序深度设置。 故意切穿的设计（如轮廓切断）应把留皮参数按本单调整 （`--skin`），而不是忽略 FAIL。

相关配置 / Related config: `defaults.skin_allowance` / `--skin`、`defaults.stock_thickness_tolerance`。

The margin between the deepest feed move and the bottom of the stock: cutting through hits the plate or wasteboard, and an error anywhere in the depth chain (height probing, tool length, stock thickness) shows up here.

Margin = stock thickness + deepest Z (Z is negative). Margin < −skin (default 0.3 mm) → through; −skin ≤ margin < skin → thinner than the standard skin. No stock thickness (from the command line, the file header, or the material spec) → SKIP; no feed moves → SKIP.

Through = FAIL; thin skin = WARN; comfortable margin = INFO (stating the deepest Z and the remaining margin).

First confirm the stock-thickness source (the header states it: command line / file header / material spec), then the operation's depth settings. For designs that intentionally cut through (profile cutouts), set the skin for the job (`--skin`) instead of ignoring the FAIL.

---

## tool-data

刀具数据与刀库核对 / Tool data vs library database

**查什么 / What it catches.** 文件头声明的刀号/刀名/刀径与 Studio 刀具库数据库是否一致。 刀号绑错刀、库里改了名而文件还是旧导出，都会让后续所有按刀径算的几何检查失真。

**何时触发 / When it fires.** 按 UUID（工程文件携带时）→ 刀号 → 刀名的顺序连接库记录。 名字不同 → 不一致；刀径与库内**切削径**差超过容差（默认 0.02 mm）→ 不一致。 找不到库 → 每刀 WARN「未核实」并改用表头值继续；库里查无此刀 → WARN「未核实」。

**严重度 / Severity.** 名/径不一致 = FAIL；未核实 = WARN。

**怎么办 / What to do.** 外来文件先分清是同刀异名还是真不一致（见指南「检查别人的文件」）。 自己的文件报 FAIL：多半是库改名/换刀后没重新导出，或表头是旧的—— 重新从 Studio 导出再核。 注意库的列语义陷阱：自定义刀表的 `cutterDiameter` 是**柄径**，切削径是 `cutterTipDiameter` （见 [configuration.md](configuration.md)）。

相关配置 / Related config: `--db`、 `defaults.diameter_tolerance`。

Whether the header's tool numbers, names and diameters agree with the Studio library database. A tool number bound to the wrong tool, or a stale export after a library rename, poisons every diameter-based geometric check downstream.

Records are joined by UUID (when the file carries one) → tool number → name. A different name fires; a diameter differing from the library's **cutting diameter** by more than the tolerance (default 0.02 mm) fires. No database found → per-tool WARN 'unverified', header values used; tool absent from the library → WARN 'unverified'.

Name or diameter mismatch = FAIL; unverified = WARN.

For foreign files, first separate same-tool-different-name from a real mismatch (see the guide). For your own files, a FAIL usually means the library changed after export — re-export from Studio and re-check. Mind the library column trap: in the custom-tool table `cutterDiameter` is the **shank** diameter; the cutting diameter is `cutterTipDiameter` (see [configuration.md](configuration.md)).

---

## modal

单位、F 值扫描、主轴/进给上限与转动状态 / Units, feed scan, spindle/feed caps and rotation state

**查什么 / What it catches.** 程序的模态前提与主轴状态：单位制；下刀/探针进给是否被通用快速 F 污染；转速与进给是否超过按数据层级登记的上限；以及转动是否适当—— 非旋转附件不得被命令转动、切新料时主轴必须在转、探针移动时主轴必须停、激光模式（M321/M322）内 S 是 0–1 功率分数而非转速；以及行卫生—— 压缩后行长是否超过控制器播放队列的定长行缓冲、文件里是否混入控制台专属指令（$ 命令、实时字符）。

**何时触发 / When it fires.** G20 → 触发；既无 G21、文件头也没声明 mm → 警告。 下刀切入新料的 F 远超该刀在文件内的自身下刀预设（接近/重入空走、抬刀、XY 移动不算）→ 警告；探针进给超上限 → 警告。 转速/进给超厂商公布值、超固件钳制限（执行会被静默钳制、与文件意图分叉）或超单机自声明上限 → 警告并注明层级；配置未声明某上限（无已确认公布值）时明示该上限未知（INFO），不默认通过；逐轴分量仅在配置声明 `axis_feed_max` 时查，未声明明示未查。 声明为探针/笔/拖刀（补充文件 `kind`）的刀在激光模式外转动 → 触发；激光刀未声明 M321 就转动、激光 S 超出 0–1、激光开着快速移动、模式内换刀、结束时激光未关或模式未关闭 → 警告。 探针移动时主轴在转、切新料时主轴停转、转动中换刀、结束时主轴未停 → 警告。 全文件无刀具声明（无 T/M6）却转动或切削 → 警告（预装合法但身份不可验）；纯激光文件与不转动不切削的文件只记 INFO。 压缩后（去注释与空白）行长超配置声明的 `line_length_max` → 警告（超长行会被静默截断或供数时停 job，执行与文件分叉）；未声明该上限明示未查。 文件内出现 $ 命令或实时字符（?、!、~ 等）→ 警告。 工程文件（.mks）无 M 码流：F 扫描、主轴/激光状态与行卫生明示未查，工序未声明刀具身份时才报无声明。

**严重度 / Severity.** G20、非旋转附件转动 = FAIL；其余上述触发 = WARN（超限是规格分叉，不是碰撞）；无刀具声明可由 `defaults.no_tool_declaration_severity: "info"` 降为 INFO；未查项以 INFO 明示，绝不静默。

**怎么办 / What to do.** 超限值多半来自另一台机器或另一套预设：回 Studio 按这台机器的上限改预设后重新导出，不要抬登记册上限让报告变绿。 下刀 F 污染回 CAM 查下刀预设是否被通用值覆盖。 附件转动先停：确认文件声明的刀与实装附件一致、激光作业带 M321。 无声明警告可在文件里加一条哪怕冗余的换刀指令作双重确认，或在配置里降级。 超长行在后处理或手工拆行；控制台指令从程序里删掉—— 它们属于控制台。

**码覆盖、圆弧与表头诚实（v0.5.1 起）。 ** 每个 G/M 码要么被建模、要么在显式已知无害白名单里、要么以 WARN 点名报出 （按码聚合计数+首行）—— 未知码的机器侧效应（运动/偏移/ IO）未被模拟，静默忽略会让后续结论建立在假前提上。 坐标系变更码（G55–G59 切换、G92/G10 偏移）另报一条：自此行起位置相关结论不确定。 文件显式切换的每个工件坐标系列入清单 （次数、首行、原点是否在文件中声明； G10 声明原点在可达盒外警告）。 圆弧：I/J 弧起终点半径差超 `defaults.arc_radius_tolerance_mm`（默认 0.1）警告并给出两半径； R 形式弧解圆心后按真弧扫掠；无可定圆心的弧只查弦长并警告凸出无界。 表头诚实（INFO/hint 级）：MAXFEEDRATE 声明与正文实际最大 F 实质背离时给出两数（声明仍只作 hint、不作上限）； TIME 缺失/为零、CAM 版本缺失/不可解析明示。 config 中哨兵量级（>= 1,000,000）占位数值在加载时拒绝并点名键路径（未知值以缺失声明，永不用占位数字）。

**已知但无动作/背离码（v0.5.2 起）。 ** 一类已知码的执行与文件所写不一致，在 Makera 方言下单独 WARN（其他方言仍按未建模码报）：M331.3/M332.3 与 M490.4/.5 机器侧无动作（回 ok、什么都不改）； M496 的 B 值被施加到 A 轴、A≠B 时执行偏离文件（Studio 发的 A=B 不受影响）； M220 进给倍率超出 10–200%、M223 主轴倍率超出 50–200% 被静默钳制（S0 不停机）； M801 语义存疑（CAM 标集尘的码驱动控制盒风扇，集尘输出是 M851）。 倍率/输出码的 S 词是其参数、不作转速读。

**消息行与控制台行不进词解析（v0.5.2 起）。 ** M117/M118 整行是操作员消息文本、$ 开头行是控制台指令：两者只记录事件/ 行卫生警告，文本里的坐标样词（`M117 X200 Y200 T9 F9999`、 `$J=G91 X50`）不移动模态位置、F 或待换刀号—— 后续行按真实模态判定。 G28/G30 的中间点一律按快速横移记录，与当时模态运动方式（进给/圆弧）无关。

**探针速度、同刀 M6、倍率与模态残留（v0.7.0 起）。 ** 裸 `G38.2` 不受控制器钳制：超过内置快速探针速率（`defaults.probe_feed_warn`，默认 300 mm/min）强 WARN 并明说无钳制；XY 侧向探测超过慢速速率（`defaults.probe_feed_slow_warn`，默认 90）WARN，Z 向在两速率之间不报；配置未声明速率时回退 90/300 并在文案注明来源。 同刀 `M6`（文件内可证已在用同一刀）按 `dialect.same_tool_m6` 声明判定：`skip`（静默跳过、不重新测长）WARN、`remeasure` 不报、未声明明说未知；首个 M6 只记 INFO 依赖提示（取决于机器已装刀）。 倍率 `M220`/`M223` 仅在 `dialect.override_codes` 声明时建模：有效转速/进给（指令×钳制后倍率）超上限 WARN 并给出三数，低倍率（≤ `defaults.override_low_warn_pct`，默认 50%）覆盖切削移动 WARN 摩擦风险，结束未复位 INFO；未声明仍按未建模/背离码报。 程序结束（M2/M30 或文件尾）仍在 G91 → WARN 并点名最后设置行。 绝对移动锚定机头之前的增量运动位置未知：明说起始未知、几何不按假 (0, 0) 判定，绝对移动后恢复。 G20 英寸文件模态 FAIL 保留，但坐标/F/I/J/R 按 ×25.4 归一 mm 继续判定（行级模态、不依赖词序），后续几何结论描述真实刀路。 带 Z 的 `G10` 按 `dialect.g10_z_resets_tl0` 声明：为真时 WARN 其同时重置刀长（TL0）参考、跨场次 TL0 比较失效，未声明明说未知。

相关配置 / Related config: `limits.spindle_rpm_max`、 `limits.feed_max`、`limits.*_published`、 `limits.feed_firmware_clamp`、`limits.axis_feed_max`、 `limits.line_length_max`、 `defaults.plunge_feed_ratio`、`defaults.probe_feed_warn`、`defaults.probe_feed_slow_warn`、`defaults.override_low_warn_pct`、 `defaults.no_tool_declaration_severity`、 `defaults.arc_radius_tolerance_mm`、`dialect.same_tool_m6`、`dialect.override_codes`、`dialect.g10_z_resets_tl0`、补充文件 `kind`。

The program's modal premises and spindle state: the unit system; whether plunge/probe feeds are contaminated by a generic fast F; whether spindle speed and feed exceed the caps registered for their data tier; and whether rotation is appropriate — a non-rotating attachment must never be commanded to rotate, cutting new material requires the spindle turning, probe moves require it stopped, and inside laser mode (M321/M322) S is a 0–1 power fraction, not an rpm; and line hygiene — whether compacted lines fit the controller play queue's fixed line buffer, and whether console-only directives ($-commands, realtime characters) have leaked into the file.

G20 fires; neither G21 nor an mm header warns. A plunge into new material far above the tool's own in-file plunge preset (approach/re-entry air moves, retracts and XY moves do not count) warns; probe feed above the ceiling warns. Speed/feed over the vendor-published cap, over the firmware clamp (execution is silently clamped and diverges from the file), or over a user-declared cap warns, citing the tier; a cap the config does not declare (no confirmed published figure) is stated as unknown (INFO), never silently passed; per-axis components are checked only when `axis_feed_max` is declared, otherwise the skip is stated. A tool declared probe/pen/drag_knife (supplement `kind`) rotating outside laser mode fires; a laser tool rotating without M321, laser S outside 0–1, rapid travel with the laser on, tool change inside laser mode, and ending with the laser on or the mode unclosed warn. Probe moves with the spindle turning, cutting new material with it off, tool change while turning, and ending with it turning warn. No tool declaration (no T/M6) in a file that rotates or cuts warns (pre-installing is legitimate but unverifiable); pure laser files and files that never rotate or cut are INFO only. Project files (.mks) have no M-code stream: the feed scan and spindle/laser state are stated as not checked, and no-declaration fires only when an operation declares no tool identity. A compacted line (comments/whitespace stripped) over the config-declared `line_length_max` warns (over-long lines are silently truncated, or the job stops when one is fed — execution diverges from the file); without a declared ceiling the skip is stated. $-commands or realtime characters (?, !, ~) inside the file warn.

G20 and a rotating non-rotating attachment FAIL; the other triggers above WARN (an over-cap value is a specification divergence, not a collision); no-declaration can be downgraded to INFO with `defaults.no_tool_declaration_severity: "info"`; unchecked items are stated as INFO, never silent.

Over-cap values usually come from another machine or preset set: fix the preset in Studio and re-export; do not raise registry caps to green a report. For plunge-F contamination, check whether CAM overwrote the plunge preset with a generic value. For a rotating attachment, stop and confirm the declared tool matches what is mounted, and that laser work carries M321. The no-declaration warning can be answered by adding even a redundant tool-change command as a double-check, or downgraded in config. Split over-long lines in the post-processor or by hand; remove console directives from the program — they belong on the console.

**Code coverage, arcs, header honesty (v0.5.1).** Every G/M code is modeled, explicitly whitelisted as known-harmless, or warned by name (aggregated per code with count and first line) -- an unknown code's machine-side effect (motion, offset, IO) is not simulated, and silently ignoring it would rest later verdicts on a false premise. Coordinate-system- changing codes (G55-G59 switches, G92/G10 offsets) add a statement that position-dependent verdicts from that line on are uncertain. Every work coordinate system the file explicitly switches to is inventoried (count, first line, whether its origin is declared in the file; a G10-declared origin outside the reachable box warns). Arcs: an I/J arc whose end radius differs from its start radius beyond `defaults.arc_radius_tolerance_mm` (default 0.1) warns with both radii; R-form arcs resolve their centre and sweep as real arcs; an arc with no determinable centre is chord-checked only and warns that the bulge is unbounded. Header honesty (INFO/hint level): a MAXFEEDRATE declaration materially diverging from the body's actual maximum F states both numbers (the declaration stays a hint, never a cap); missing or zero TIME and missing or unparseable CAM version are stated. Sentinel-magnitude config values (>= 1,000,000) are refused at load naming their key path (unknown values are declared by absence, never by a placeholder number).

**Known-but-divergent codes (v0.5.2).** A class of known codes whose execution disagrees with the file warns separately on the Makera dialect (elsewhere they still warn as unmodeled): M331.3/M332.3 and M490.4/.5 have no machine-side effect (ok reply, nothing changes); M496 applies its B value to the A axis, diverging whenever A≠B (Studio's A=B is unaffected); M220 feed override outside 10-200% and M223 spindle override outside 50-200% are silently clamped (S0 does not stop the machine); M801 semantics are in doubt (the code CAM labels vacuum drives the control-box fan; dust collection is M851). An S word on an override/output code is its parameter, never read as rpm.

**Message and console lines are never word-parsed (v0.5.2).** An M117/M118 line is operator message text and a $-line is a console directive: both are only recorded (event / line-hygiene warning), and coordinate-shaped words in the text (`M117 X200 Y200 T9 F9999`, `$J=G91 X50`) never move the modal position, feed, or pending tool later lines are judged against. A G28/G30 intermediate point is always recorded as the rapid traverse it is, whatever the modal motion mode (feed/arc) says.

**Probe speed, same-tool M6, overrides, residual modal state (v0.7.0).** A raw `G38.2` is not clamped by the controller: above the fast internal probe rate (`defaults.probe_feed_warn`, default 300 mm/min) it earns a strong WARN naming the missing clamp; XY side probing above the slow rate (`defaults.probe_feed_slow_warn`, default 90) warns, while Z-only probing between the rates stays unflagged; undeclared rates fall back to 90/300 with the source stated. A same-tool `M6` (provably already active in-file) judges by the `dialect.same_tool_m6` declaration: `skip` (silently skipped, no re-measurement) WARNs, `remeasure` is silent, undeclared reads unknown; the first M6 is an INFO dependency note (it depends on the loaded tool). Overrides `M220`/`M223` are modelled only when `dialect.override_codes` is declared: effective speed/feed (commanded x clamped override) over the cap WARNs with all three numbers, a low override (at or below `defaults.override_low_warn_pct`, default 50%) over cutting moves WARNs for rubbing, and an override left set at program end is INFO; undeclared machines keep the unmodeled/divergent warning. A program ending (M2/M30 or EOF) still in G91 WARNs naming the line G91 was last set. Incremental motion before any absolute move anchors the head has unknown position: stated loudly, geometry never judged against a fake (0, 0), normal checking resumes at the anchor. A G20 inch file keeps its modal FAIL, but coordinates/F/I/J/R are normalised to mm (x25.4, line-level modal state independent of word order) so later verdicts describe the real toolpath. A `G10` carrying Z judges by `dialect.g10_z_resets_tl0`: when true it WARNs that the tool-length (TL0) reference is also re-based and cross-session TL0 comparisons are invalid; undeclared reads unknown.

---

## cutting-params

下扎/斜插进给与切屑减薄 / Plunge/ramp feed and chip thinning

**查什么 / What it catches.** 三个切削参数系数判定，全部 WARN 级封顶。系数是第三方参考带（下扎/斜插降额与切屑减薄几何式，见下），不是厂商数据，永不 FAIL：

- **直下扎**：下扎进给对照参考值「声明 chipload × 转速」 （即正常进给除以刃数），超过 1.5 倍 WARN；线速度建议取开槽的 50–70% 写在警告文案里。未声明 chipload 时判定跳过并明说（INFO），原有相对 plunge 扫描不受影响。
- **斜插**：入料斜插段按角度降额对照正常进给——0–2.5° 100%、2.5–5° 75%、5–15° 50%、15–30° 25%、30–45° 5%；超过降额参考 1.25 倍 WARN，超过 5° 线速度建议减半。正常进给参考每刀只取一个：声明了 chipload 与刃数时用 chipload × 刃数 × 转速，否则用该刀文件内 XY 切削进给中位数—— 不双重降额。
- **切屑减薄**：从平行走刀步距推断径向啮合 ae，几何式 Fz' = Fz × 0.5(D/ae)/√(D/ae−1) 给补偿因子；实际切屑厚度约为名义 fz 的 1/因子。因子 ≥1.25 且材料已声明时 WARN（摩擦/发热风险 + 补偿倍数），未声明材料只报因子 INFO。ae ≥ 刀径（满啮合）或啮合推断不出时不判定并明说，绝不猜测。

**数据层 / Data tier.** 材料名可来自文件头或 `--material` 声明； chipload（`--chipload` mm/齿）与刃数（`--flutes`）文件头不携带，只能用户声明。 未声明即 loud SKIP（INFO），不发明材料或 chipload。 工程文件（.mks）无编程模态流，整项跳过并明说。

**私用数据包 / Private data pack.** 备有数据包 （`--datapack`，或登记册旁的 `datapack.private.json`）时，声明材料进一步解锁：chipload 按材料+刀径查表（命令行声明仍优先）、fz sanity 带（编程 fz 超出查表参考 0.5–2 倍 WARN）、截面预算/长伸出 WARN、功率估算（kc × MRR 明示算式，啮合推断不出明说跳过）。 全部 WARN 封顶、文案点名参考带与出处层级。 逐字段说明见 [私用数据包](datapack.md)。

相关配置 / Related config: `--material`、`--chipload`、 `--flutes`、`--datapack`（声明面，无登记册键）。

Three cutting-parameter coefficient judgements, all capped at WARN. The coefficients are third-party reference bands (plunge/ramp derating and the chip-thinning geometric formula below), never vendor data, never FAIL:

- **Straight plunge**: plunge feed against the reference "declared chipload x rpm" (normal feed divided by flute count); over 1.5x warns, with the 50-70% of slotting surface speed guidance in the message. No chipload declared = the judgement skips loudly (INFO); the existing relative plunge scan is unaffected.
- **Ramp entry**: derated by angle against normal feed -- 0-2.5 deg 100%, 2.5-5 deg 75%, 5-15 deg 50%, 15-30 deg 25%, 30-45 deg 5%; over 1.25x the derated reference warns, with half surface speed guidance over 5 deg. One normal-feed reference per tool: declared chipload x flutes x rpm when both are declared, else the tool's own median XY cutting feed -- never both, no double derating.
- **Chip thinning**: radial engagement ae inferred from parallel-pass stepover; geometric compensation factor Fz' = Fz x 0.5(D/ae)/sqrt(D/ae-1); effective chip thickness is about 1/factor of nominal fz. Factor >= 1.25 with a declared material warns (friction/heat risk plus the compensation multiple); undeclared material reports the factor as INFO only. ae >= diameter (full engagement) or uninferred engagement = no judgement, stated, never guessed.

Material may come from the file header or `--material`; chipload (`--chipload` mm/tooth) and flute count (`--flutes`) are not carried by the header and only ever come from the user. Undeclared = loud skip (INFO); no material or chipload is invented. Project files carry no modal stream, so the whole check skips loudly there.

With a data pack (`--datapack`, or `datapack.private.json` beside the registry), a declared material further unlocks: chipload lookup by material and diameter (command-line declarations still win), an fz sanity band (programmed fz outside 0.5-2x the looked-up reference warns), section-budget and long-stickout warnings, and a power estimate (kc x MRR, formula shown; uninferred engagement skips loudly). All WARN-capped, naming the reference band and source tier. Field-by-field documentation: [Private data pack](datapack.md).

---

## north-overhang

坯料边缘与机壳墙 / Blank edges vs enclosure walls

**查什么 / What it catches.** 坯料四边相对本单刀位极值的悬出是否超过各边登记的墙限：长坯悬出底板时，床面移动会把坯料带进机壳内壁（电机堵转报警），与刀路本身无关，是摆放与行程的几何问题。 桌面机一般四边都有墙；某一边只有在机器配置登记了墙限时才判定，未登记的边明示未知，绝不假设无墙。 检查 id 保留 `north-overhang` 以兼容 JSON，标题指四边。

**何时触发 / When it fires.** 需要坯料摆放（`--blank-north`/`--blank-east`/`--blank-south`/`--blank-west` 或 `--blank-polygon`；多边形给出四边）。 每边悬出 = 坯料边缘超出该方向刀位极值的距离（北：北缘 Y − 最小刀位 Y；南：最大刀位 Y − 南缘 Y；东/西同理按 X）。 北边另有电线带子限：坯料东段压到电线带（X ≥ 登记的 `x_min`）时，该段按更严的电线带 `D` 判。 悬出进入限值前 `north_warn_band`（默认 5 mm）→ 预警。

**严重度 / Severity.** 超任一已登记墙限 = FAIL；进入预警带 = WARN；充裕 = INFO（写明悬出与限值）。 任一边未登记墙限或未声明边缘时，该边明示未知，检查面记 SKIP（有 FAIL/WARN 时以更重者为准）—— 未知不假设无墙。

**怎么办 / What to do.** 挪坯（移位/换小坯/转方向）或拆单，让悬出回到限内；给任何替代路线前，先按登记的剖面与墙限把全部行程算一遍，不要凭目测。 未登记的边：实测后把墙限登记进机器配置的 `walls` 段（见 configuration.md），该边即开始判定。

相关配置 / Related config: `north_wall`（北墙 `D`、`wire_band`）、`walls`（东/南/西墙限与出处）、`defaults.north_warn_band`、`--blank-*`、`--min-tool-y`。

Whether the blank's four edges, overhanging relative to the job's extreme tool positions, exceed the registered wall limit for each side: with a long blank overhanging the plate, bed travel carries it into the housing's inner wall (a stalled-motor alarm) — a placement/travel geometry problem, independent of the toolpath itself. Desktop machines generally have walls on every side; a side is judged only when its wall limit is registered in the machine config, and an unregistered side reads explicitly unknown, never assumed clear. The check id stays `north-overhang` for JSON compatibility; the title names all four sides.

Needs a blank placement (`--blank-north` / `--blank-east` / `--blank-south` / `--blank-west`, or `--blank-polygon`, which gives all four edges). Overhang per side is how far the blank edge extends beyond the extreme tool position toward that side (north: north-edge Y − minimum tool Y; south: maximum tool Y − south-edge Y; east/west likewise on X). North keeps a wire-band sub-limit: where the blank's east part reaches the wire band (X ≥ the registered `x_min`), that part is judged by the stricter wire-band `D`. Entering `north_warn_band` (default 5 mm) before a limit → warning.

Over a registered wall limit = FAIL; inside the warning band = WARN; comfortable = INFO (stating overhang and limit). A side with no registered limit or no declared edge is explicitly unknown and the check area reads SKIP (unless a FAIL/WARN outranks it) — unknown is never assumed clear.

Move the blank (shift, smaller, rotated) or split the job so the overhang returns inside the limit; before adopting any alternative route, compute the full travel against the registered profile and wall limits — not by eye. For an unregistered side: measure it and register the limit in the machine config's `walls` section (see configuration.md); that side then starts being judged.

---

## gantry-fit

声明障碍物与龙门剖面（3D） / Declared obstacles vs gantry profile (3D)

**查什么 / What it catches.** 本单声明的障碍物（夹具、靠山，以及给了摆放的坯料本身）能否装进龙门开口：开口随高度变窄，障碍物在 [0, 顶高] 全高程内都必须装进该高程的最窄净宽。

**何时触发 / When it fires.** 障碍物 X 跨度越出"中心 ± 最窄净宽/2 ∓ 余量"即触发。 障碍物顶高越过剖面实测数据顶端 → 该高度以上部分未核（WARN）。 东侧越过登记的东侧告警线 （策略输入）→ WARN。 没有声明障碍物、也没有剖面数据 → SKIP 并注明。

**严重度 / Severity.** 装不进 = FAIL；越告警线、顶高超数据 = WARN；装得进 = INFO。

**怎么办 / What to do.** 降障碍物高度、挪位置或换低剖面夹具；剖面数据不够高时，先补测剖面再谈放行——"数据没盖到" 不是"没问题"。

相关配置 / Related config: `gantry_profile` （`points_z_width`、`axis_centre_x`、`east_warn_line_x`）、 `defaults.gantry_margin` / `--gantry-margin`、`--obstacle`。

Whether this job's declared obstacles (fixtures, fences, and the blank itself when placed) fit inside the gantry opening: the opening narrows with height, so an obstacle must fit the narrowest clear width over its whole height range [0, top].

An obstacle whose X span exceeds "centre ± narrowest width/2 ∓ margin" fires. A top above the measured profile data → the part above the data is unverified (WARN). Crossing the registered east warning line (a policy input) → WARN. No declared obstacles, or no profile data → SKIP, noted.

Does not fit = FAIL; past the warning line or above the data = WARN; fits = INFO.

Lower the obstacle, move it, or use lower-profile workholding; when the profile data does not reach the obstacle's top, extend the measured profile before calling it clear — "the data does not cover it" is not "it is fine".

---

## zone-overlap

声明障碍物与机器禁区 / Declared obstacles vs machine forbidden zones

**查什么 / What it catches.** 分层校验：本单的项目级障碍物 （夹具摆放）有没有摆进机器级禁区（当前派生的是对刀仪避让区）。 两层数据来源严格分离—— 项目障碍只来自本单声明，机器禁区只来自登记册派生，互不读取。

**何时触发 / When it fires.** 任一声明障碍物的足迹矩形与避让区矩形相交即触发。 没有声明障碍物 → SKIP。

**严重度 / Severity.** 相交 = WARN（永不 FAIL：摆位需要人裁定，它本身不是已发生的碰撞证明—— 真碰撞由 setter-zone / spindle-box 按扫掠判）。

**怎么办 / What to do.** 把夹具挪出避让区再核；如果工装设计上必须压区，逐项确认刀路与主轴盒扫掠（setter-zone、 spindle-box 两项）都明确 PASS 再人工放行。

相关配置 / Related config: `setter`（派生区）、`--obstacle` / `--obstacles-json`。

The layer-separation check: whether this job's project-level obstacles (your fixture placement) sit inside a machine-level forbidden zone (currently the derived setter avoidance zone). The two layers' data sources are kept strictly apart — job obstacles come only from the job's declarations, machine zones only from the registry's derivation; neither reads the other.

Any declared obstacle whose footprint rectangle intersects the avoidance-zone rectangle fires. No declared obstacles → SKIP.

Intersection = WARN (never FAIL: a placement needs a human decision; it is not by itself proof of a collision — actual collisions are judged by the setter-zone / spindle-box sweeps).

Move the fixture out of the avoidance zone and re-check; if the workholding design must overlap it, confirm the toolpath and spindle-box sweeps (setter-zone, spindle-box) both PASS explicitly before a human signs it off.

---

## spindle-box

主轴总成扫掠（3D 移动障碍） / Spindle assembly sweep (3D moving obstacle)

**查什么 / What it catches.** 主轴总成是一个随刀尖运动的刚性盒（足迹 × 高度），盒底 = 刀尖 + 伸出长（刀尖→筒夹下缘）。 盒底在低于对刀仪顶面时足迹压上避让区 = 盒体撞对刀仪；盒体在 Y 向够到龙门横梁带时，再按其高度带内的剖面宽度核盒体 X 跨度。 刀刃不碰不等于主轴盒不碰—— 这是本检查存在的原因。

**何时触发 / When it fires.** 按刀逐项判（每把刀的伸出长不同）。 登记的工位几何显示盒体北缘够不到横梁南面时，龙门侧判定整体不适用并以 INFO 写明（含未核区域：剖面数据以上的盒体、与机壳的侧向间隙）；够得到时按高度带判。 没有登记主轴盒尺寸 → SKIP；全文件无刀号但有运动 → WARN （扫掠未核实）；无运动 → SKIP。 对刀仪判定用低段足迹耦合：下降段只在远离禁区处低位时不假 FAIL。

**严重度 / Severity.** 取决于伸出长的数据层（见下表）：实测层判定是精确的（撞 = FAIL / 不撞 = 过）；公式层按容差带三态—— 带外撞实 = FAIL、带外不撞 = 证明无碰、带内会翻 = WARN；下界层只能证明无碰或给 WARN「未核实」，永不在下界上 FAIL（下界层在龙门重叠时另 WARN 龙门适配未核实，盒高带无从确定）；无任何数据 = WARN「未核实」。

**怎么办 / What to do.** FAIL：改刀路/摆位，或换短伸出长的装夹。 WARN「估算/未核实」：给这支刀补一个实测伸出长（录进 Studio 库的 `cutterStickoutLength`，或在 NC 表头/工程里带上），结论即升为精确判定；公式层 WARN 还可以靠单点校准把差值折进登记册的 `collar_tail_mm` 收窄容差来源。

相关配置 / Related config: `spindle_box`、`gantry_station`、 `gantry_profile`、`stickout`（`collar_tail_mm`、 `estimate_tolerance_mm`）、`--tool-oal-json`。

The spindle assembly is a rigid box (footprint × height) moving with the tool tip; its bottom face is the tip plus the stickout (tip → collet lower edge). A box bottom below the setter top with its footprint over the avoidance zone is the box hitting the setter; when the box reaches the gantry beam band in Y, its X span is also checked against the profile width over its height band. The blade clearing something does not mean the box does — that is why this check exists.

Judged per tool (each tool's stickout differs). When the registered station geometry shows the box's north edge never reaches the beam's south face, the gantry side does not apply and an INFO says so (naming the unchecked regions: the box above the profile data, the housing side clearance); when it does reach, the height band is judged. No spindle-box dimensions registered → SKIP; motion with no tool number anywhere in the file → WARN (sweep unverified); no motion at all → SKIP. Setter verdicts couple the low portion of a move to its footprint: a descent that only gets low away from the zone does not false-fail.

Severity follows the stickout data tier (table below): the recorded tier is exact (hit = FAIL / clear = pass); the formula tier is three-state over its tolerance band — collision beyond the band = FAIL, clearance beyond the band = proven, verdict flips inside the band = WARN; the lower-bound tier can only prove clearance or WARN 'unverified', never FAIL on a bound (and, when the gantry overlaps, additionally WARNs that gantry fit is unverified because the box height band is undetermined); no data at all = WARN 'unverified'.

FAIL: change the toolpath/placement, or use a shorter-stickout setup. WARN 'estimate/unverified': record a measured stickout for that tool (the library's `cutterStickoutLength`, or in the NC header / project) and the verdict becomes exact; a formula-tier WARN can also be narrowed by folding a one-tool calibration delta into the registry's `collar_tail_mm`.

### 伸出长出处层级 / Stickout source tiers

主轴盒底面 = 刀尖 + 伸出长。这个数从哪来，决定判定可信度；每份报告逐刀注明层级与出处（文本 INFO 与 JSON 的 `spindle-box.data.stickout_sources`）。

| 层级 Tier | 来源 / Source | 判定口径 / Verdict strength |
|---|---|---|
| `measured-library` | Studio 库 `cutterStickoutLength`（用户对该刀的实测值） / the library value — the user's measured value for that tool | 精确 / exact |
| `recorded-project` | .mks 工程刀具记录 `stickoutLength > 0` / a project tool record's `stickoutLength > 0` | 精确 / exact |
| `recorded-header` | NC 表头 `sticklength` / the NC header `sticklength` | 精确 / exact |
| `formula-estimate` | 公式估算：总长（OAL 补充文件）− 套环尾长（登记册，官方默认约 12 mm） / formula: overall length (OAL supplement) − collar tail (registry; vendor default ≈ 12 mm) | 容差带三态：带外才给确定结论，带内降级 WARN / three-state over the tolerance band; inside the band, WARN |
| `flute-lower-bound` | 刃长（伸出长的硬下界） / the flute length (a hard lower bound) | 只能证明无碰，或 WARN 未核实 / can only prove clearance, else WARN unverified |
| `none` | 无任何记录 / nothing recorded | WARN 未核实 / WARN unverified |

公式层细节：估算值 ≤ 刃长属数据矛盾（刃必须露出筒夹），该估算被拒绝并 WARN，不拿去判定。套环尾长的官方原文是 "约 12"，所以公式层永远不会在自己的不确定带里硬 FAIL，也不会静默放行。

The spindle-box bottom is the tip plus the stickout. Where that number comes from decides how much the verdict is worth; every report states the tier and provenance per tool (text INFO lines and the JSON `spindle-box.data .stickout_sources`).

Formula-tier details: an estimate ≤ the flute length is contradictory data (the flute must clear the collet) — the estimate is rejected with a WARN and never used. The vendor figure for the collar tail is "about 12", so the formula tier never hard-fails inside its own uncertainty band, and never silently passes either.

---

## project-data

工程数据（Makera Studio 工程） / Project data (Makera Studio project)

**查什么 / What it catches.** .mks 流程每道工序的先行条目：复述覆盖限度（工程阶段检查、导出 NC 为最终依据），并汇集该工序的格式层发现：折线 Zmin 与声明 endDepth 不符 （±0.02 外）→ WARN；几何全平（Zmin ≥ 0）→ INFO；无存储几何 → INFO；任一刀路节点按 UUID 连不上 → WARN（部分连不上同样报、无场景时全连不上也报：存的几何不完整，缺失部分未经检查，已连上的部分照常查）；二进制顶点非有限（NaN/Inf） → 连同其线段对丢弃并计数 WARN；场景 UUID 重复（本工序装夹/引用到的）→ WARN 点名，对接取首个。 未知工序类型（如实测见过的 type 4、type 11）→ 按未知处理并 WARN 降级，不猜语义。

**严重度 / Severity.** 本身以 INFO/WARN 为主，不单独产生 FAIL；工序结论由其余检查汇总。

**怎么办 / What to do.** Zmin 与 endDepth 不符：工程可能在改参后没重算刀路—— 回 Studio 重算并重新保存工程，或直接导出 NC 来查。 节点连不上同理。

The lead entry of each operation in the .mks flow: it restates the coverage limit (project-stage check; the exported NC is the ground truth) and collects the operation's format-level findings: polyline Zmin disagreeing with the declared end depth (beyond ±0.02) → WARN; entirely flat geometry (Zmin ≥ 0) → INFO; no stored geometry → INFO; any toolpath node failing to join by UUID → WARN (partial loss warns exactly like total loss with no scene: the stored geometry is incomplete, the missing part was not checked, and the resolved part still is); non-finite binary vertices (NaN/Inf) → dropped with their segment pairs and counted, WARN; a duplicated scene UUID (among the operation's setup / referenced nodes) → WARN naming it, first occurrence joined. Unknown operation types (type 4 and type 11 have been seen in real files) are handled as unknown and degrade to WARN — their semantics are never guessed.

Mostly INFO/WARN; it produces no FAIL of its own — the operation's verdict is aggregated from the other checks.

Zmin vs end-depth disagreement: the project likely changed parameters without recomputing toolpaths — recompute and re-save in Studio, or export the NC and check that. Missing nodes: same remedy.

---

## stock-bounds

刀路位于坯料轮廓内 / Toolpath inside stock outline

**查什么 / What it catches.** .mks 流程的坯料相对检查：工序的刀路点是否跑出工程坯料块的长×宽轮廓（允许刀半径的外伸）。 工程坐标以坯料顶面左下角为原点，本项不需要摆放。

**何时触发 / When it fires.** 任一点越界超过刀半径即触发，报告最严重的一点。 没有坯料块 → SKIP；工序无几何 → SKIP。

**严重度 / Severity.** 越界 = WARN（工程阶段的几何可能含有意的出坯段，如轮廓切断的外侧让刀；它提示你核对，不是事故判定）。

**怎么办 / What to do.** 对照工序意图：本应全程在坯内的工序越界，多半是坯料块尺寸与实际用料不一致（报告页眉的 note 会指出坯料块与材料规格不一致的情况），改工程坯料块或改刀路。

The stock-relative check of the .mks flow: whether an operation's toolpath points leave the project stock block's length × width outline (a tool-radius overhang is allowed). Project coordinates originate at the stock top's lower-left corner, so this check needs no placement.

Any point beyond the outline by more than the tool radius fires, reporting the worst point. No stock block → SKIP; an operation without geometry → SKIP.

Out of outline = WARN (project-stage geometry can legitimately leave the stock, e.g. the outside pass of a profile cut; it asks you to verify, it is not an accident verdict).

Judge against the operation's intent: an operation meant to stay inside the stock leaving it usually means the stock block disagrees with the material actually used (a header note flags stock-block vs material-spec disagreement) — fix the project's stock block or the toolpath.

---

## tool-consistency

跨工序刀号一致性 / Tool-number consistency across operations

**查什么 / What it catches.** .mks 流程的跨工序检查：同一刀号在全部工序里必须指同一支刀（按工程刀具记录的 UUID，缺失时按刀名）。 同号绑了两支不同的刀，意味着至少一道工序的参数（刀径、转速、深度）不是你以为的那支刀的。

**何时触发 / When it fires.** 任一刀号对应 ≥2 个不同标识即触发，逐项列出（工序名 + 标识）。

**严重度 / Severity.** 不一致 = FAIL；一致 = INFO。

**怎么办 / What to do.** 回 Studio 把重复刀号的刀具记录合并或改号，重新保存工程再查。

The cross-operation check of the .mks flow: one tool number must name one tool across all operations (by the project tool record's UUID, falling back to the name). A number bound to two different tools means at least one operation's parameters (diameter, speed, depth) are not those of the tool you think they are.

Any tool number mapping to ≥2 distinct identities fires, listed per item (operation name + identity).

Inconsistent = FAIL; consistent = INFO.

Merge or renumber the duplicated tool records in Studio, re-save the project, and re-check.

---

## 审计结论 / Audit findings

`nccheck audit` 的结论集（详解见 [runlog-audit.md](runlog-audit.md)）：

| ID | 严重度 / Severity | 触发 / Fires when |
|---|---|---|
| `tl0-drift` | WARN | 同一支刀的 TL0 跨场次变化超过登记册阈值（默认 0.05 mm）—— 装夹多半变了 / one tool's TL0 changed across sessions beyond the registry threshold (default 0.05 mm) — the seating likely changed |
| `g54-mismatch` | FAIL | 日志任一 G54 X/Y 与登记册不符（容差 0.01）—— 登记册可能已过期 / any logged G54 X/Y disagrees with the registry (0.01 tolerance) — the registry may be stale |
| `prb-outside-box` | FAIL | PRB 读数经登记册 G54 折算到板架后落在可达盒外—— 盒或 G54 被实跑证伪（单向检验） / a PRB reading converts outside the reachable box — the box or the G54 is falsified by the run (one-directional test) |
| `alarm-event` | INFO | 日志中的报警事件—— 标定数据，不是缺陷 / an alarm event in the log — calibration data, not a defect |

G54 与 PRB 全数相符时不产生 findings，只在报告里留 note 确认痕。

The audit's finding set (full treatment in [runlog-audit.md](runlog-audit.md)):

A fully-matching G54 or PRB set produces no findings — only a confirmation note in the report.
