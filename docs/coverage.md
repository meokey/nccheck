# 覆盖范围：查什么、不查什么

这页回答一个问题：nccheck 的结论到底覆盖了什么。每个 G/M 码只有三态——**modeled**（解析并判定）、**known-skip**（认识、故意不判定，理由写明）、**unknown-WARN**（不认识或不应用，报告点名警告，绝不静默放过）。清单与源码的码表机械核对（测试守着，改码表不改这页会红），只含公开基线。逐项检查的触发与处置见[检查与结论参考](checks.md)，原理上永远查不了的见 [FAQ 能力边界](faq.md)。

**PASS 的含义**：在已建模的表面上、按你声明的机器数据，没发现问题。它不承诺安全，不替代人工预检；有 WARN 或 SKIP 的运行永不报裸 PASS，报告会写明哪部分没查、为什么。

## G 码

| 码 | 状态 | 说明 |
|---|---|---|
| G0 | modeled | 快速移动，几何判定 |
| G1 | modeled | 直线切削，几何与进给判定 |
| G2 / G3 | modeled | 圆弧（采样成短弦；I/J 半径差、R 形弧另行核对） |
| G17 | modeled | XY 平面（圆弧采样假设的平面） |
| G20 | modeled | 英寸单位：模态 FAIL，坐标/F/I/J/R 按 ×25.4 归一后继续判定 |
| G21 | modeled | 毫米单位 |
| G28 / G30 | modeled | 回原点（中间点按快速横移记录，之后位置未知） |
| G38.2 | modeled | 探针循环（含探针速度判定） |
| G53 | modeled | 单行机器坐标，按登记册坐标架换算 |
| G54 | modeled | Studio 输出使用的板架工件坐标系 |
| G90 / G91 | modeled | 绝对/增量距离模式（结束仍在 G91 警告；未锚定增量位置未知） |
| G94 | modeled | 每分钟进给 |
| G4 | known-skip | 暂停：无运动、无副作用，不判定 |
| G40 | known-skip | 刀补取消：启用它的 G41/G42 本身 unknown-WARN，取消无可判定 |
| G49 | known-skip | 刀长偏置取消：启用它的 G43/G44 本身 unknown-WARN |
| G80 | known-skip | 固定循环取消：启用它的 G81–G89 本身 unknown-WARN |
| G55–G59 | unknown-WARN | 切换工件坐标系：认识但不应用原点；警告且此后位置结论标不确定 |
| G10 | unknown-WARN | 设定偏置/原点：认识但不应用（原点声明入清单、带 Z 时按方言声明判定刀长参考重置）；警告且此后位置结论标不确定 |
| G92 / G92.1 / G92.2 / G92.3 | unknown-WARN | 坐标偏置：认识但不应用；警告且此后位置结论标不确定 |
| 其余一切 G 码 | unknown-WARN | 例如 G18/G19（非 XY 平面）、G41/G42（刀补）、G43/G44（刀长偏置）、G81–G89（固定循环）、G95（每转进给，F 语义不同）：报告按码聚合点名（次数+首行），机器侧效应未模拟 |

## M 码

| 码 | 状态 | 说明 |
|---|---|---|
| M2 / M30 | modeled | 程序结束（结束时主轴未停、仍在 G91、倍率未复位等在此判定） |
| M3 / M4 | modeled | 主轴启动（激光模式内 S 是 0–1 功率分数） |
| M5 | modeled | 主轴/激光停止 |
| M6 | modeled | 换刀（同刀 M6 按方言声明判定：静默跳过/重新测长/未知） |
| M117 / M118 | modeled | 操作员消息：整行文本不进词解析，只记事件 |
| M321 / M322 | modeled | 激光模式进/出 |
| M0 / M1 | known-skip | 程序/可选停止：操作员暂停，无运动，不判定 |
| M7 / M8 / M9 | known-skip | 冷却液开/关：标准附件输出，不判定 |
| M331.4 / M332.4 | known-skip | 抗静电离子风机开/关：附件输出切换，不判定 |
| M220 / M223 | divergent | 进给/主轴倍率：方言声明时建模（有效值超限、低倍率切削、未复位判定；超出 10–200% / 50–200% 被固件静默钳制警告）；未声明的机器按 unknown-WARN |
| M331.3 / M332.3 / M490.4 / M490.5 | divergent | Makera 方言下机器侧无动作（回 ok、什么都不改），单独警告；其他方言 unknown-WARN |
| M496 | divergent | Makera 方言下 B 值被施加到 A 轴，A≠B 时警告（Studio 发的 A=B 不受影响）；其他方言 unknown-WARN |
| M801 | divergent | Makera 方言下语义存疑（CAM 标集尘的码驱动控制盒风扇），警告；其他方言 unknown-WARN |
| 其余一切 M 码 | unknown-WARN | 报告按码聚合点名，机器侧效应未模拟 |

控制台指令（`$` 开头行、`?`/`!`/`~` 等实时字符）混进程序文件会警告；它们属于控制台，不属于程序。

## 每机型：数据层与 unknown

出厂机型层只含厂商公布值与族级名义值；逐台实测值（坐标架、对刀仪位置、墙限等）由单机插件覆盖。未公布的数据不借、不猜：相关上限报 unknown、相关检查 SKIP 或明示未查。检查项清单见 [checks.md](checks.md)；下表只列每机型的数据边界。

| 机型 | 已登记（公开基线） | unknown / 未建模（明示，不静默） |
|---|---|---|
| Makera Z1 Pro (`--machine makera-z1pro`) | 可达盒 200×200 名义值；进给上限 2,000 mm/min、主轴上限 13,000 rpm（厂商公布）；方言声明（同刀 M6 静默跳过、M220/M223 倍率、带 Z 的 G10 重置刀长参考）；开机模态默认 G17/风冷 | 逐轴进给上限未公布（逐轴检查关）；行长上限未声明（明示未查）；坐标架/对刀仪/北墙/龙门剖面为名义占位，须单机实测覆盖；东/南/西墙存在但限值未测未登记，该侧读 unknown，永不假设无墙 |
| NestWorks C500 (`--machine nestworks-c500`) | 可达盒 240×210（无 ATC 的公布工作区，是上限）；主轴上限 18,000 rpm；运动速度上限 5,000 mm/min（厂商公布的最高移动速度，是运动天花板、不是切削进给保证） | ATC 缩减区（X-ATC 190×210、Y-ATC 240×160）未建模，ATC 机型须在单机插件收窄可达盒；Z 包络未登记（公布的 Z 行程不是已核实工作高度）；主轴最低转速 9,000 不判定；对刀仪位置未公布（setter-zone 实际不查）；龙门/主轴盒几何未公布（gantry-fit/spindle-box SKIP）；方言未声明（同刀 M6、倍率、G10 刀长语义读 unknown） |
| ToolDance X1 (`--machine tooldance-x1`) | 可达盒 400×265（带 ATC 的公布可用包络 X/Y）；主轴上限 24,000 rpm（厂商公布） | 进给上限未登记（无已确认公布值，报告明示 unknown，不猜）；Z 轴限值未登记未建模；无 ATC 包络与轴行程只作元数据、不放宽可达盒；对刀仪位置未公布（setter-zone 实际不查）；龙门/主轴盒几何未公布（gantry-fit/spindle-box SKIP）；方言未声明（同刀 M6、倍率、G10 刀长语义读 unknown） |

`example-z1` 是虚构示例插件（占位值），不是支持机型，不要拿它的数字做真活。给自己的机器建单机插件见[配置](configuration.md)。

## PASS 不覆盖什么

- **未建模的码与轴**：unknown-WARN 的码只被点名，其机器侧效应（运动/偏置/IO）没有模拟，后续结论建立在它不改变前提的假设上——报告把这点写在明处。A 轴/旋转轴运动目前不建模：四轴（indexed 或连续旋转）文件的旋转几何不在判定内，不要拿三轴结论套四轴活。
- **未声明的数据**：上限、墙限、对刀仪、龙门等数据缺失时，相关判定 SKIP 或报 unknown；SKIP 不是通过，是没查。
- **.mks 工程文件**：只存切削与近表面运动，没有安全高度空移与模态流，结论弱于导出的 .nc；开切前以导出文件为准（见 [formats.md](formats.md)）。
- **文件之外的事实**：实际装的刀、板上未登记的销与夹具、坯料是不是假设的那一块、机器侧探得的原点与 Z0——不在任何文件里，归人工预检（见 [FAQ 能力边界](faq.md)）。

---

# Coverage: what is checked, and what is not

This page answers one question: what does an nccheck verdict actually cover? Every G/M code is in exactly one of three states — **modeled** (parsed and judged), **known-skip** (recognised, deliberately not judged, reason stated), or **unknown-WARN** (not recognised or not applied; the report names it, never silently passes it). The lists are mechanically checked against the parser's code tables (a test fails when a code changes state without this page changing) and contain the public baseline only. Per-check triggers and remedies are in the [checks reference](checks.md); what is impossible in principle is in the [FAQ boundary section](faq.md).

**What PASS means**: on the modelled surface, against the machine data you declared, nothing was found. It is not a promise of safety and never replaces the human pre-flight check; a run with warnings or skipped checks never reports a bare PASS, and the report states what was not checked and why.

## G codes

| Code | State | Notes |
|---|---|---|
| G0 | modeled | Rapid move, geometry judged |
| G1 | modeled | Linear cutting move, geometry and feed judged |
| G2 / G3 | modeled | Arcs (sampled to short chords; I/J radius mismatch and R-form arcs checked separately) |
| G17 | modeled | XY plane (the plane arc sampling assumes) |
| G20 | modeled | Inch units: modal FAIL, coordinates/F/I/J/R normalised x25.4 and judging continues |
| G21 | modeled | Millimetre units |
| G28 / G30 | modeled | Return home (intermediate point recorded as a rapid traverse; position unknown afterwards) |
| G38.2 | modeled | Probe cycle (including probe-feed judging) |
| G53 | modeled | One-line machine coordinates, converted via the registry frame |
| G54 | modeled | The plate-frame work coordinate system Studio output uses |
| G90 / G91 | modeled | Absolute/incremental distance mode (ending in G91 warns; unanchored incremental position is unknown) |
| G94 | modeled | Feed per minute |
| G4 | known-skip | Dwell: no motion, no side effect, not judged |
| G40 | known-skip | Cutter-compensation cancel: the enabling G41/G42 are themselves unknown-WARN |
| G49 | known-skip | Tool-length-offset cancel: the enabling G43/G44 are themselves unknown-WARN |
| G80 | known-skip | Canned-cycle cancel: the enabling G81-G89 are themselves unknown-WARN |
| G55-G59 | unknown-WARN | Work-coordinate switches: recognised, origin not applied; warns, and later position verdicts are marked uncertain |
| G10 | unknown-WARN | Offset/origin setting: recognised, not applied (declared origins are inventoried; a Z-carrying G10 judges the tool-length-reference reset by dialect declaration); warns, later position verdicts uncertain |
| G92 / G92.1 / G92.2 / G92.3 | unknown-WARN | Coordinate offsets: recognised, not applied; warns, later position verdicts uncertain |
| Every other G code | unknown-WARN | E.g. G18/G19 (non-XY planes), G41/G42 (cutter compensation), G43/G44 (tool-length offset), G81-G89 (canned cycles), G95 (feed per revolution, different F semantics): named in the report aggregated by code (count + first line); machine-side effects are not simulated |

## M codes

| Code | State | Notes |
|---|---|---|
| M2 / M30 | modeled | Program end (spindle left on, residual G91, unreset overrides judged here) |
| M3 / M4 | modeled | Spindle start (inside laser mode S is a 0-1 power fraction) |
| M5 | modeled | Spindle/laser stop |
| M6 | modeled | Tool change (same-tool M6 judged by dialect declaration: silent skip / re-measure / unknown) |
| M117 / M118 | modeled | Operator message: the whole line is text, never word-parsed, recorded as an event |
| M321 / M322 | modeled | Laser mode enter/exit |
| M0 / M1 | known-skip | Program/optional stop: operator pause, no motion, not judged |
| M7 / M8 / M9 | known-skip | Coolant on/off: standard accessory outputs, not judged |
| M331.4 / M332.4 | known-skip | Antistatic ionizer on/off: accessory output toggle, not judged |
| M220 / M223 | divergent | Feed/spindle overrides: modelled when the dialect declares them (effective-value over-cap, low-override cutting, unreset-at-end judged; values outside 10-200% / 50-200% silently clamped by firmware warn); undeclared machines read unknown-WARN |
| M331.3 / M332.3 / M490.4 / M490.5 | divergent | On the Makera dialect these are machine-side no-ops (ok reply, nothing changes) and warn as such; elsewhere unknown-WARN |
| M496 | divergent | On the Makera dialect the B value is applied to the A axis; A!=B warns (Studio's A=B is unaffected); elsewhere unknown-WARN |
| M801 | divergent | On the Makera dialect the semantics are in doubt (the code CAM labels vacuum drives the control-box fan) and it warns; elsewhere unknown-WARN |
| Every other M code | unknown-WARN | Named in the report aggregated by code; machine-side effects are not simulated |

Console directives (`$`-lines, `?`/`!`/`~` realtime characters) inside a program file warn; they belong to the console, not the program.

## Per machine: data layer and unknowns

Shipped model layers carry vendor-published values and family-nominal data only; per-unit measurements (frames, setter position, wall limits) are overridden by a unit plugin. Unpublished data is never borrowed or guessed: the cap reads unknown, the dependent check SKIPs or states the skip. The check list itself is in [checks.md](checks.md); this table is each model's data boundary.

| Machine | Registered (public baseline) | Unknown / not modelled (stated, never silent) |
|---|---|---|
| Makera Z1 Pro (`--machine makera-z1pro`) | Reachable box 200x200 nominal; feed cap 2,000 mm/min, spindle cap 13,000 rpm (vendor-published); dialect declared (same-tool M6 silent skip, M220/M223 overrides, Z-carrying G10 resets the tool-length reference); power-on modal defaults G17/air cooling | No published per-axis feed cap (per-axis check off); no declared line-length cap (stated unchecked); frames/setter/north wall/gantry profile are nominal placeholders a unit plugin must override with measurements; east/south/west walls exist but their limits are unmeasured and unregistered, so those sides read unknown — never assumed clear |
| NestWorks C500 (`--machine nestworks-c500`) | Reachable box 240x210 (published no-ATC working area, an upper bound); spindle cap 18,000 rpm; motion-speed ceiling 5,000 mm/min (the vendor's published max travel speed — a motion ceiling, not a guaranteed cutting feed) | ATC area reductions (X-ATC 190x210, Y-ATC 240x160) not modelled — ATC units must narrow the box in a unit plugin; no Z envelope registered (the published Z travel is not a verified work height); the 9,000 rpm spindle minimum is not judged; setter position unpublished (setter-zone effectively unchecked); gantry/spindle-box geometry unpublished (gantry-fit/spindle-box SKIP); dialect undeclared (same-tool M6, overrides, G10 tool-length semantics read unknown) |
| ToolDance X1 (`--machine tooldance-x1`) | Reachable box 400x265 (published usable envelope X/Y with the ATC fitted); spindle cap 24,000 rpm (vendor-published) | Feed cap unregistered (no confirmed published figure; the report states it unknown, never guessed); Z-axis limit unregistered and not modelled; the without-ATC envelope and axis travel are metadata only and do not widen the box; setter position unpublished (setter-zone effectively unchecked); gantry/spindle-box geometry unpublished (gantry-fit/spindle-box SKIP); dialect undeclared (same-tool M6, overrides, G10 tool-length semantics read unknown) |

`example-z1` is a fictional example plugin with placeholder values, not a supported machine; do not run real work against its numbers. Building a unit plugin for your own machine is covered in [configuration.md](configuration.md).

## What PASS does not cover

- **Unmodelled codes and axes**: an unknown-WARN code is named, but its machine-side effect (motion, offset, IO) is not simulated; later verdicts rest on it not moving the premises, and the report says so. A-axis / rotary motion is not modelled today: the rotary geometry of a 4th-axis job (indexed or continuous) is outside the verdict — do not apply a 3-axis conclusion to rotary work.
- **Undeclared data**: where a cap, wall limit, setter or gantry figure is missing, the dependent judgement SKIPs or reads unknown. SKIP is not a pass; it is "not checked".
- **.mks project files**: they store cutting and near-surface motion only, with no safe-height rapids and no modal stream, so the verdict is weaker than the exported .nc's; check the export before cutting (see [formats.md](formats.md)).
- **Facts outside the file**: the tool actually mounted, unregistered pins and clamps on the plate, whether the blank is the assumed one, the origin and Z0 probed on the machine — none of that is in any file; it belongs to the human pre-flight check (see the [FAQ boundary section](faq.md)).
