# 使用指南 / User guide

任务式指南：每节是一个你会实际做的动作，配真实运行输出（示例
配置 `example-z1` / `machine.example.json`，数值为占位示例）。
配置细则在 [configuration.md](configuration.md)，每项检查的
判定条件在 [checks.md](checks.md)。

A task-oriented guide: each section is something you will
actually do, with real captured output (example configuration —
placeholder values). Configuration details live in
[configuration.md](configuration.md); per-check conditions in
[checks.md](checks.md).

- [概念先行：十分钟](#概念先行十分钟--concepts-in-ten-minutes)
- [第一次 NC 检查](#第一次-nc-检查--your-first-nc-check)
- [逐行读一份报告](#逐行读一份报告--reading-a-report-line-by-line)
- [检查 .mks 工程：摆放与 SKIP](#检查-mks-工程摆放与-skip--checking-an-mks-project-placement-and-skip)
- [检查别人的文件（无刀库模式）](#检查别人的文件无刀库模式--checking-someone-elses-file-no-library-mode)
- [运行日志审计走读](#运行日志审计走读--runlog-audit-walkthrough)
- [退出码与脚本化](#退出码与脚本化--exit-codes-and-scripting)

## 概念先行：十分钟 / Concepts in ten minutes

**两个坐标系。** 机器坐标是主轴在机床自身坐标里的位置；板架
坐标以底板为原点，是你摆坯、量孔位时用的坐标。两者只差一个
固定偏移——登记册里的 G54 绑定（`frames` 节）。检查器把文件
里的刀路换算到板架里再对照禁区，因为禁区（对刀仪柱、北墙、
龙门）都是按底板登记的。

**Two frames.** Machine coordinates locate the spindle in the
machine's own frame; plate coordinates are measured from the
base plate — the frame you place stock and measure holes in.
They differ by one fixed offset, the registry's G54 binding
(the `frames` section). The checker converts toolpaths into the
plate frame before testing them against the forbidden zones,
because the zones (setter column, north wall, gantry) are
registered against the plate.

**为什么需要"你的"数字。** 厂商公布的行程是名义值；你这台机
的真实可达盒、G54、对刀仪位置带个体公差。用公布值核，只能
证明"对一台名义机器安全"；用你实测的值核，才证明"对这台机
器安全"。所以 nccheck 的参数分两层：机型插件（公布值兜底）+
单机插件（你的实测覆盖）。没有单机数据也能跑——报告头会写
明参数来源是公布值还是实测值，你自己判断可信度。

**Why your numbers.** Published travels are nominal; your
unit's real reachable box, G54 and setter position carry
per-unit tolerance. Checking against published values proves
safety for a nominal machine; checking against your measured
values proves it for yours. Parameters therefore come in two
layers — a model plugin (published fallback) under a unit
plugin (your measured overrides). Running without unit data
works; the report header states whether the parameters are
published or measured, so you can judge for yourself.

**禁区是算出来的。** 配置只存原始量（如对刀仪中心 ± 避让半
边长），禁区在加载时派生。改原始量，禁区自动跟随；配置里不
存在第二份"禁区事实"可以跟原始量打架。

**Zones are derived.** Configs store raw quantities only (e.g.
the setter centre ± the avoidance half-size); zones are
computed at load time. Edit the raw value and the zone moves
with it — there is no second, stored copy of a zone that could
disagree with the raw data.

## 第一次 NC 检查 / Your first NC check

```bash
nccheck job.nc
```

缺省解析顺序：文件自报机型自动匹配 → 唯一单机插件 → 出厂
兜底。一份全部通过的真实报告（节选页眉）：

The default resolution order is: auto-match on the file's
declared machine → the single unit plugin → shipped fallbacks.
A real all-pass report (header trimmed):

```text
nccheck: clean.nc
  machine registry : EXAMPLE desktop CNC (placeholder values) (machine.example.json)
  machine identity : Example Z1 (parameters: example placeholders)
  tool/material db : NOT FOUND
  stock thickness  : 10.0 (file header stock)
  coordinate frame : plate frame (Studio CAM header)

[PASS] machine-identity: Machine identity vs registry parameters
[PASS] travel-box: Tool centre inside reachable box
[PASS] setter-zone: Tool-setter forbidden zone (3D blade sweep)
[PASS] z-floor: Z floor (no plunge-through)
       INFO: deepest cut (Z -2.00) leaves 8.00 mm under the cut (line 14)
[WARN] tool-data: Tool data vs library database
       WARN: T3: no tool database available; tool data unverified (using file header values)
[PASS] modal: Units, feed scan and spindle/feed caps
[PASS] spindle-box: Spindle assembly sweep (3D moving obstacle)

verdict: WARN
```

注意两件事：结论是 WARN（有 WARN 或 SKIP 时永不报裸
PASS，退出码仍为 0）——没有找
到 Studio 刀具库时，`tool-data` 降级为 WARN「未核实」，**永
远不会静默放行**；几项检查没有出现在节选里（north-overhang
等），是因为没给坯料摆放，它们 SKIP 并写明原因（见下节）。

Two things to notice: the verdict is WARN (a run with
warnings or skips never reports a bare PASS; the exit code
stays 0) —
with no Studio library database found, `tool-data` degrades to
WARN 'unverified'; it **never silently passes**. And several
checks are missing from this trim (north-overhang and friends)
because no blank placement was given: they SKIP, with the
reason printed (see below).

给坯料摆放后，北悬与龙门核对才会跑：

Blank placement is what enables the north-overhang and
gantry checks:

```bash
nccheck job.nc --stock-thickness 13.2 \
    --blank-north 190 --blank-east 210 \
    --obstacle clamp:150,120,175,145,25 --gantry-margin 1
```

`--obstacle [名称:]xmin,ymin,xmax,ymax,顶高`（板架坐标，可重
复）声明本单的夹具；坯料本身在给了摆放与坯厚时自动作为一
个障碍物参加龙门核对。`--blank-polygon outline.json` 可给
任意形状的坯料轮廓。

`--obstacle [name:]xmin,ymin,xmax,ymax,top` (plate frame,
repeatable) declares this job's fixtures; the blank itself
joins the gantry check automatically once placement and
thickness are given. `--blank-polygon outline.json` accepts an
arbitrary blank outline.

## 逐行读一份报告 / Reading a report line by line

以一份真实报告为例（测试文件，转速被故意设为 13000，超过
示例上限 12000——超限是规格分叉，判 WARN 不判 FAIL）：

Using a real report (a test file whose spindle was
deliberately set to 13000 rpm, over the example 12000 cap —
an over-cap value is a specification divergence, so it
WARNs rather than FAILs):

```text
nccheck: bad_modal_rpm.nc
  machine registry : EXAMPLE desktop CNC (placeholder values) (machine.example.json)
  machine identity : Example Z1 (parameters: example placeholders)
  tool/material db : NOT FOUND
  stock thickness  : 10.0 (file header stock)
  coordinate frame : plate frame (Studio CAM header)

[PASS] machine-identity: Machine identity vs registry parameters
[PASS] travel-box: Tool centre inside reachable box
[PASS] setter-zone: Tool-setter forbidden zone (3D blade sweep)
[PASS] z-floor: Z floor (no plunge-through)
       INFO: deepest cut (Z -2.00) leaves 8.00 mm under the cut (line 14)
[WARN] tool-data: Tool data vs library database
       WARN: T3: no tool database available; tool data unverified (using file header values)
[WARN] modal: Units, feed scan and spindle/feed caps
       WARN: spindle speed 13000 rpm exceeds the 12000 rpm cap (line 12)
[SKIP] north-overhang: Blank north edge vs north wall
       INFO: no blank placement given (--blank-north or --blank-polygon); north-overhang check skipped

verdict: WARN
```

- **页眉**回答"这份结论是谁的"：登记册名与文件、参数所属机
  器身份与来源（示例/厂商公布/本机实测）、刀具库来源、坯厚
  及其来源、坐标系是否经 Studio 表头证实。用插件时还多两
  行：插件链与绑定结果。
  **The header** answers "whose verdict is this": the registry
  name and file, the machine identity and parameter source
  (example / vendor-published / measured on this unit), the
  tool-database source, the stock thickness and its source, and
  whether the frame was verified by a Studio header. Plugin
  resolution adds two lines: the plugin chain and the binding
  outcome.
- **每项检查一行状态**：`[状态] 检查id: 标题`。状态取该项所
  有发现里最重的一档。
  **One status line per check**: `[status] check-id: title` —
  the status is the worst severity among its findings.
- **发现行**缩进在检查之下，带严重度与**源文件行号**（如
  `(line 12)`）——拿行号回 Studio/编辑器里定位问题段。
  **Findings** are indented under their check, with severity
  and the **source line number** (e.g. `(line 12)`) — take the
  line number back to Studio or your editor to find the move.
- **INFO 不是噪音**：它记录判定依据（用了哪层伸出长数据、
  哪部分没核），是结论可审计的一部分。
  **INFO lines are not noise**: they record the basis of a
  verdict (which stickout tier was used, what was not covered)
  — they are the audit trail of the conclusion.
- **SKIP 永远带原因**：缺摆放、缺剖面数据、没有声明障碍
  物……原因写在 INFO 行里。看到 SKIP 先读原因，再决定要不要
  补输入重跑。
  **SKIP always carries its reason** in an INFO line: no
  placement, no profile data, no declared obstacles. Read the
  reason before deciding whether to supply the input and
  re-run.

中文报告同一结构（`--lang zh`，节选）：

The same report in Chinese (`--lang zh`, trimmed):

```text
[PASS] machine-identity: 机器身份与登记册参数归属
       INFO: 文件声明的机器是「Example Machine」，与登记册参数所属机器「Example Z1」一致
[WARN] tool-data: 刀具数据与刀库核对
       WARN: T3：无可用刀具数据库；刀具数据未核实（使用文件头数值）
[WARN] modal: 单位、F 值扫描与主轴/进给上限
```

## 检查 .mks 工程：摆放与 SKIP / Checking an .mks project: placement and SKIP

`.mks` 是工程阶段检查：每个（装夹面， 工序）独立成段出报
告，坯料尺寸自动从工程读取。不给摆放时，板架系检查
（travel-box、setter-zone、north-overhang、gantry-fit、
zone-overlap、spindle-box）一律 SKIP 并注明原因——检查器绝
不臆测坯料在底板上的位置：

A `.mks` check is a project-stage check: each (setup,
operation) gets its own report section, and the stock size is
read from the project. Without a placement, every plate-frame
check SKIPs with the reason printed — a placement is never
invented:

```text
nccheck: badge.mks
  project          : 1 setup(s), 3 operation(s)

--- setup 'TOP', operation '[T2]2D Pocket' (type 0, tool T2) ---
[PASS] project-data: Project data (Makera Studio project)
       INFO: project-stage check: the stored project geometry covers cutting and
             near-surface motion only; rapid traverses at safe height are not
             stored in a project file and there is no rapid/feed distinction.
             The exported NC program remains the ground truth
[SKIP] travel-box: Tool centre inside reachable box
       INFO: stock placement on the plate was not provided (--place-x/--place-y);
             plate-frame checks cannot run for project files
[PASS] z-floor: Z floor (no plunge-through)
[PASS] stock-bounds: Toolpath inside stock outline
```

给出摆放（坯料左下角的板架坐标）后，同一文件的板架系检查
全部实跑：

Give the placement (plate-frame coordinates of the stock's
lower-left corner) and the same file's plate-frame checks all
run for real:

```bash
nccheck badge.mks --place-x 0 --place-y 0
```

```text
[PASS] travel-box: Tool centre inside reachable box
[PASS] setter-zone: Tool-setter forbidden zone (3D blade sweep)
[PASS] north-overhang: Blank north edge vs north wall
[PASS] gantry-fit: Declared obstacles vs gantry profile (3D)
[SKIP] zone-overlap: Declared obstacles vs machine forbidden zones
[PASS] spindle-box: Spindle assembly sweep (3D moving obstacle)
```

（此例 zone-overlap 仍 SKIP：本单没有声明任何障碍物。）

(In this run zone-overlap still SKIPs: no per-job obstacles
were declared.)

**翻面装夹**（非首个装夹面）只跑参数与坯料相对检查：翻面后
工件在板架里的位置取决于你的翻面工装，工程文件本身给不
出，检查器不猜。

**Flipped setups** (any setup after the first) get parameter
and stock-relative checks only: where a flipped workpiece sits
on the plate depends on your flip fixture, which the project
file cannot know, so the checker does not guess.

**只有 `makera.prj` 的容器**（刀路从未计算过的工程）按参数
-only 处理：有声明深度的工序仍会合成一根声明深度下刀段过
z-floor，其余几何检查 SKIP 注明。

A container holding **only `makera.prj`** (toolpaths never
computed) is treated as parameters-only: an operation with a
declared end depth still gets a declared-depth plunge segment
through z-floor; the other geometry checks SKIP with reasons.

报告末尾还有一条跨工序检查：同一刀号在不同工序绑了不同的
刀 → `tool-consistency` FAIL。

The report ends with a cross-operation check: one tool number
bound to different tools in different operations is a
`tool-consistency` FAIL.

## 检查别人的文件（无刀库模式） / Checking someone else's file (no-library mode)

从 Makerables 或论坛下载的文件，用你的 Studio 刀具库核对
时要有预期管理：

Set expectations before checking a downloaded file against
your Studio library:

- **没有库也能查**：找不到刀具库数据库时（发现顺序：`--db`
  → Studio 标准位置 → 仓库内快照），`tool-data` 给 WARN
  「未核实」并改用文件头数值继续其余检查。这就是"无库模
  式"，不是错误。
  **No library is fine**: when no database is found
  (discovery: `--db` → Studio's standard location → an
  in-repo snapshot), `tool-data` WARNs 'unverified' and the
  remaining checks proceed on header values. That is the
  no-library mode, not an error.
- **有库时，外来文件的 tool-data FAIL 多半是同刀异名**：对
  方表头写英文刀名、你的库里是另一语言/另一命名的同一支
  刀——检查器按名核对，必然报不一致。这类 FAIL 要逐条看：
  名字不同但刀径、刀号对得上，多半是命名差异；刀径也对不
  上，才是真问题。
  **With a library, foreign files often FAIL tool-data on
  names alone**: the author's header names a tool in another
  language or naming scheme than your library's entry for the
  same physical tool, and the check compares names. Judge each
  finding: name differs but number and diameter agree → most
  likely naming; diameter disagrees too → a real problem.
- **但别把真抓的一起放过**：同一份外来工程里可能同时藏着
  真超限。一份真实下载的夹具工程里出现过：
  **But do not wave the real catches through with the noise**:
  the same foreign project can hide a genuine exceedance. A
  real downloaded fixture project produced:

```text
[WARN] modal: Units, feed scan and spindle/feed caps
       WARN: spindle speed 12500 rpm exceeds the 12000 rpm cap (line 1)
[WARN] stock-bounds: Toolpath inside stock outline
       WARN: toolpath reaches (205.49, 2.05) mm, outside the stock outline
             202.60 x 102.00 mm by more than the tool radius (1.59 mm)
```

对方按他自己的机器/习惯设的 12500 rpm，超过你登记的上限就
是超限——这正是检查器存在的意义。外来文件的正确姿势是逐
项定期望，而不是套用"自己文件应零 FAIL"的标准。

The author's 12500 rpm, set for their machine and habits,
exceeds your registered cap — that is exactly what the
checker is for. The right posture for foreign files is
per-check expectations, not the zero-FAIL standard you hold
your own files to.

## 运行日志审计走读 / Runlog audit walkthrough

跑完一单，把汇编运行日志喂回去（格式见
[runlog-audit.md](runlog-audit.md)）：

After a run, feed the compiled run log back (format:
[runlog-audit.md](runlog-audit.md)):

```bash
nccheck audit runlog.md
```

一份真实审计输出（最小示例日志：T3 在两场之间重装过）：

A real audit report (a minimal example log in which T3 was
re-seated between sessions):

```text
nccheck audit: runlog-example.md
  machine registry : EXAMPLE desktop CNC (placeholder values) (machine.example.json)
  machine identity : Example Z1 (parameters: example placeholders)
  extracted        : 2 TL0 reading(s) / 1 tool(s), 1 G54 statement(s), 1 PRB reading(s), 1 alarm event(s)
  note: all 1 logged G54 X/Y statement(s) match the registry G54
  note: all 1 PRB reading(s) fall inside the reachable box in plate frame
  note: no tl0_anchor recorded in the registry: TL0 values are consistency-only until a one-tool anchor (tool number, its TL0, its physically measured stickout) is recorded

[WARN] tl0-drift: T3: TL0 changed by 0.12 mm across sessions (5.1 mm at 2026-12-01 R1 -> 5.22 mm at 2026-12-03 R2), beyond the 0.05 mm threshold; the tool seating has likely changed (line 12)
[INFO] alarm-event: alarm event (R2): ALARM: Spindle alarm triggered - power off/on required (line 13)

TL0 series:
  T3: 5.1 mm (2026-12-01 R1)
  T3: 5.22 mm (2026-12-03 R2)

verdict: WARN
```

读法：提取计数先行（抽到几条 TL0/G54/PRB/报警）；G54 与
PRB 全符时是 note 留痕、不占 findings；漂移 WARN 点名两端
值与场次；报警是 INFO——标定数据，不是缺陷。登记册里录了
`tl0_anchor` 后，报告还会多一张 TL0→stickout 换算表，并可
`--tl0-out evidence.json` 写出证据文件。

How to read it: extraction counts first (how many TL0 / G54 /
PRB / alarm records were found); a fully-matching G54 or PRB
set leaves a note, not findings; a drift WARN names both
values and both sessions; alarms are INFO — calibration data,
not defects. Once a `tl0_anchor` is recorded in the registry,
the report adds a TL0→stickout conversion table, and
`--tl0-out evidence.json` writes the evidence file.

## 退出码与脚本化 / Exit codes and scripting

| 退出码 / Exit | 何时 / When |
|---|---|
| 0 | 无 FAIL / no FAIL |
| 1 | 任一检查或审计结论 FAIL / any FAIL |
| 2 | 输入/配置错误：文件不可读、插件校验失败、`.mks` 场景版本不支持、参数成对缺失（如只给 `--place-x`）、安全数值非法（NaN/负余量/区间倒置等，消息点名参数） / input or config error, including an invalid safety value (NaN, negative margin, inverted interval -- the message names the parameter) |

开切前例行脚本可以只认退出码：

A pre-run routine can key on the exit code alone:

```bash
nccheck job.nc --format json > report.json || echo "STOP: nccheck verdict FAIL"
```

`--format json` 的结构与字段名与语言无关、恒定：顶层有
`machine_identity`、`plugins`、`checks[]`（每项 `id` /
`status` / `findings[]`，发现带 `severity` / `line` /
`message`），工程流程另有 `operations[]` 与
`tool_consistency`，审计流程有 `extracted` 与 `findings`。
`spindle-box` 的 `data.stickout_sources` 逐刀记录伸出长出处
层级——脚本要判断"这份结论用了哪层数据"时读它。

The `--format json` structure and field names are
locale-independent and stable: top-level `machine_identity`,
`plugins`, and `checks[]` (each with `id` / `status` /
`findings[]`; findings carry `severity` / `line` /
`message`); the project flow adds `operations[]` and
`tool_consistency`; the audit flow has `extracted` and
`findings`. The `spindle-box` check's `data.stickout_sources`
records, per tool, which stickout tier each verdict rests on
— read it when a script needs to know how much to trust a
clearance.
