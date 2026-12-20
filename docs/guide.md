# 使用指南 / User guide

任务式指南：每节是一个你会实际做的动作，配真实运行输出（示例配置 `example-z1` / `machine.example.json`，数值为占位示例）。配置细则在 [configuration.md](configuration.md)，每项检查的判定条件在 [checks.md](checks.md)。

- [概念先行：十分钟](#概念先行十分钟--concepts-in-ten-minutes)
- [第一次 NC 检查](#第一次-nc-检查--your-first-nc-check)
- [逐行读一份报告](#逐行读一份报告--reading-a-report-line-by-line)
- [检查 .mks 工程：摆放与 SKIP](#检查-mks-工程摆放与-skip--checking-an-mks-project-placement-and-skip)
- [检查别人的文件（无刀库模式）](#检查别人的文件无刀库模式--checking-someone-elses-file-no-library-mode)
- [运行日志审计走读](#运行日志审计走读--runlog-audit-walkthrough)
- [退出码与脚本化](#退出码与脚本化--exit-codes-and-scripting)

A task-oriented guide: each section is something you will actually do, with real captured output (example configuration — placeholder values). Configuration details live in [configuration.md](configuration.md); per-check conditions in [checks.md](checks.md).

## 概念先行：十分钟 / Concepts in ten minutes

**两个坐标系。** 机器坐标是主轴在机床自身坐标里的位置；板架坐标以底板为原点，是你摆坯、量孔位时用的坐标。两者只差一个固定偏移—— 登记册里的 G54 绑定（`frames` 节）。检查器把文件里的刀路换算到板架里再对照禁区，因为禁区（对刀仪柱、北墙、龙门）都是按底板登记的。

**为什么需要"你的"数字。** 厂商公布的行程是名义值；你这台机的真实可达盒、G54、对刀仪位置带个体公差。用公布值核，只能证明"对一台名义机器安全"；用你实测的值核，才证明"对这台机器安全"。所以 nccheck 的参数分两层：机型插件（公布值兜底）+ 单机插件（你的实测覆盖）。没有单机数据也能跑—— 报告头会写明参数来源是公布值还是实测值，你自己判断可信度。

**禁区是算出来的。** 配置只存原始量（如对刀仪中心 ± 避让半边长），禁区在加载时派生。改原始量，禁区自动跟随；配置里不存在第二份"禁区事实"可以跟原始量打架。

**Two frames.** Machine coordinates locate the spindle in the machine's own frame; plate coordinates are measured from the base plate — the frame you place stock and measure holes in. They differ by one fixed offset, the registry's G54 binding (the `frames` section). The checker converts toolpaths into the plate frame before testing them against the forbidden zones, because the zones (setter column, north wall, gantry) are registered against the plate.

**Why your numbers.** Published travels are nominal; your unit's real reachable box, G54 and setter position carry per-unit tolerance. Checking against published values proves safety for a nominal machine; checking against your measured values proves it for yours. Parameters therefore come in two layers — a model plugin (published fallback) under a unit plugin (your measured overrides). Running without unit data works; the report header states whether the parameters are published or measured, so you can judge for yourself.

**Zones are derived.** Configs store raw quantities only (e.g. the setter centre ± the avoidance half-size); zones are computed at load time. Edit the raw value and the zone moves with it — there is no second, stored copy of a zone that could disagree with the raw data.

## 第一次 NC 检查 / Your first NC check

```bash
nccheck job.nc
```

缺省解析顺序：文件自报机型自动匹配 → 唯一单机插件 → 出厂兜底。一份全部通过的真实报告（节选页眉）：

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

注意两件事：结论是 WARN（有 WARN 或 SKIP 时永不报裸 PASS，退出码仍为 0）—— 没有找到 Studio 刀具库时，`tool-data` 降级为 WARN「未核实」，**永远不会静默放行**；几项检查没有出现在节选里（north-overhang 等），是因为没给坯料摆放，它们 SKIP 并写明原因（见下节）。

给坯料摆放后，北悬与龙门核对才会跑：

```bash
nccheck job.nc --stock-thickness 13.2 \
    --blank-north 190 --blank-east 210 \
    --obstacle clamp:150,120,175,145,25 --gantry-margin 1
```

`--obstacle [名称:]xmin,ymin,xmax,ymax,顶高`（板架坐标，可重复）声明本单的夹具；坯料本身在给了摆放与坯厚时自动作为一个障碍物参加龙门核对。`--blank-polygon outline.json` 可给任意形状的坯料轮廓。

The default resolution order is: auto-match on the file's declared machine → the single unit plugin → shipped fallbacks. A real all-pass report (header trimmed):

Two things to notice: the verdict is WARN (a run with warnings or skips never reports a bare PASS; the exit code stays 0) — with no Studio library database found, `tool-data` degrades to WARN 'unverified'; it **never silently passes**. And several checks are missing from this trim (north-overhang and friends) because no blank placement was given: they SKIP, with the reason printed (see below).

Blank placement is what enables the north-overhang and gantry checks:

`--obstacle [name:]xmin,ymin,xmax,ymax,top` (plate frame, repeatable) declares this job's fixtures; the blank itself joins the gantry check automatically once placement and thickness are given. `--blank-polygon outline.json` accepts an arbitrary blank outline.

## 逐行读一份报告 / Reading a report line by line

以一份真实报告为例（测试文件，转速被故意设为 13000，超过示例上限 12000—— 超限是规格分叉，判 WARN 不判 FAIL）：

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
[SKIP] north-overhang: Blank edges vs enclosure walls
       INFO: no blank placement given (--blank-north/east/south/west or --blank-polygon); blank-vs-walls check skipped

verdict: WARN
```

- **页眉**回答"这份结论是谁的"：登记册名与文件、参数所属机器身份与来源（示例/厂商公布/本机实测）、刀具库来源、坯厚及其来源、坐标系是否经 Studio 表头证实。 用插件时还多两行：插件链与绑定结果。
- **每项检查一行状态**：`[状态] 检查id: 标题`。 状态取该项所有发现里最重的一档。
- **发现行**缩进在检查之下，带严重度与**源文件行号**（如 `(line 12)`）—— 拿行号回 Studio/编辑器里定位问题段。
- **INFO 不是噪音**：它记录判定依据（用了哪层伸出长数据、哪部分没核），是结论可审计的一部分。
- **SKIP 永远带原因**：缺摆放、缺剖面数据、没有声明障碍物……原因写在 INFO 行里。 看到 SKIP 先读原因，再决定要不要补输入重跑。

中文报告同一结构（`--lang zh`，节选）：

```text
[PASS] machine-identity: 机器身份与登记册参数归属
       INFO: 文件声明的机器是「Example Machine」，与登记册参数所属机器「Example Z1」一致
[WARN] tool-data: 刀具数据与刀库核对
       WARN: T3：无可用刀具数据库；刀具数据未核实（使用文件头数值）
[WARN] modal: 单位、F 值扫描与主轴/进给上限
```

Using a real report (a test file whose spindle was deliberately set to 13000 rpm, over the example 12000 cap — an over-cap value is a specification divergence, so it WARNs rather than FAILs):

- **The header** answers "whose verdict is this": the registry name and file, the machine identity and parameter source (example / vendor-published / measured on this unit), the tool-database source, the stock thickness and its source, and whether the frame was verified by a Studio header. Plugin resolution adds two lines: the plugin chain and the binding outcome.
- **One status line per check**: `[status] check-id: title` — the status is the worst severity among its findings.
- **Findings** are indented under their check, with severity and the **source line number** (e.g. `(line 12)`) — take the line number back to Studio or your editor to find the move.
- **INFO lines are not noise**: they record the basis of a verdict (which stickout tier was used, what was not covered) — they are the audit trail of the conclusion.
- **SKIP always carries its reason** in an INFO line: no placement, no profile data, no declared obstacles. Read the reason before deciding whether to supply the input and re-run.

The same report in Chinese (`--lang zh`, trimmed):

### 专家数据：加工单与当前模态码 / Expert data: setup sheet and active modal codes

报告顺序是**结论先行**：页眉之后先是结论块—— 判定与计数、需复核的风险面、未检查/未知面、未发现问题的面，一眼看清哪里可能有风险、哪里没查；然后是逐项详细说明；最后是专家数据。判定干净只表示已运行的检查未发现问题，不保证可以安全开切。JSON 同带 `conclusion` 字段。

NC 报告在详细说明之后、最终判定行之前有两节专家数据 （新手可跳过，不影响结论）：

- **加工单（setup sheet）**：文件、机器、坯料尺寸与材料、用到的工件坐标系、单位、文件声明的原点、行程范围 （X/Y 与程序 Z 的最小..最大），以及每支刀一行—— 刀号、名称、类型与直径（取自文件头，缺失时由刀库按刀号补，逐值标来源；都没有记未知）、最大深度与最低 Z、进给/快移距离、进给时间估计。进给时间只是距离除以编程进给；机器登记了快移速率 （`limits.rapid_rate_mm_min`）时估计含快移距离除以该速率，未登记则快移时间记未知、不估算。估计不含加减速与换刀时间；有进给移动无法计量时标「部分」。
- **当前模态码（active modal codes）**：每次换刀与文件末尾各一行，列出当时生效的距离模式（G90/G91）、运动模式、工件坐标系、单位、平面、进给 F、主轴状态/转速/ 方向与冷却液状态。文件从未设置的状态：有实质文件头时工件坐标系记文件头/板架坐标系，平面与冷却液用机器配置登记的默认值并标明出处（如风冷·机器登记），其余记未知，绝不猜测。主轴已关但 S 值保留时明说保留值。

JSON 报告同带 `setup_sheet` 与 `modal_readout` 字段，未知值为 `null`。

Reports are **conclusion-first**: after the header comes the conclusion block -- verdict and counts, risk areas to review, not-checked/unknown areas, and no-issue areas, so where risk may exist and what was not checked is visible at a glance; then per-check details; then the expert data. A clean verdict means no problem was found by the checks that ran -- not a guarantee the job is safe to run. JSON carries the same summary as `conclusion`.

After the details and before the final verdict line, an NC report carries two expert-data sections (novices can skip them; they never change the verdict):

- **Setup sheet**: file, machine, stock dimensions and material, work offsets used, units, the file-declared origin, travel extents (X/Y and program-Z min..max), and one row per tool — number, name, type and diameter (from the file header, gaps filled from the tool library by tool number, source stated per value; unknown when neither states it), maximum depth and lowest Z, feed/rapid distances, and a feed-time estimate. Feed time is distance over programmed feed; when the machine config registers a rapid rate (`limits.rapid_rate_mm_min`) the estimate adds rapid distance over that rate, otherwise rapid time is unknown, not estimated. No acceleration or tool-change time either way; an estimate with unmeasurable feed moves is partial.
- **Active modal codes**: one line at each tool change and at end of file, listing the distance mode (G90/G91), motion mode, work offset, units, plane, feed F, spindle state/speed/direction, and coolant state in effect. A state the file never set falls back only to labelled registered data — the header/plate frame when a substantive header proves it, the config's registered default plane and coolant system (e.g. air, registered) — and otherwise reads unknown, never guessed. A retained S value with the spindle off is stated as retained.

The JSON report carries the same data as `setup_sheet` and `modal_readout`, with `null` for unknown values.

## 检查 .mks 工程：摆放与 SKIP / Checking an .mks project: placement and SKIP

`.mks` 是工程阶段检查：每个（装夹面， 工序）独立成段出报告，坯料尺寸自动从工程读取。不给摆放时，板架系检查 （travel-box、setter-zone、north-overhang、gantry-fit、 zone-overlap、spindle-box）一律 SKIP 并注明原因—— 检查器绝不臆测坯料在底板上的位置：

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

给出摆放（坯料左下角的板架坐标）后，同一文件的板架系检查全部实跑：

```bash
nccheck badge.mks --place-x 0 --place-y 0
```

```text
[PASS] travel-box: Tool centre inside reachable box
[PASS] setter-zone: Tool-setter forbidden zone (3D blade sweep)
[PASS] north-overhang: Blank edges vs enclosure walls
[PASS] gantry-fit: Declared obstacles vs gantry profile (3D)
[SKIP] zone-overlap: Declared obstacles vs machine forbidden zones
[PASS] spindle-box: Spindle assembly sweep (3D moving obstacle)
```

（此例 zone-overlap 仍 SKIP：本单没有声明任何障碍物。）

**翻面装夹**（非首个装夹面）只跑参数与坯料相对检查：翻面后工件在板架里的位置取决于你的翻面工装，工程文件本身给不出，检查器不猜。

**只有 `makera.prj` 的容器**（刀路从未计算过的工程）按参数 -only 处理：有声明深度的工序仍会合成一根声明深度下刀段过 z-floor，其余几何检查 SKIP 注明。

报告末尾还有一条跨工序检查：同一刀号在不同工序绑了不同的刀 → `tool-consistency` FAIL。

A `.mks` check is a project-stage check: each (setup, operation) gets its own report section, and the stock size is read from the project. Without a placement, every plate-frame check SKIPs with the reason printed — a placement is never invented:

Give the placement (plate-frame coordinates of the stock's lower-left corner) and the same file's plate-frame checks all run for real:

(In this run zone-overlap still SKIPs: no per-job obstacles were declared.)

**Flipped setups** (any setup after the first) get parameter and stock-relative checks only: where a flipped workpiece sits on the plate depends on your flip fixture, which the project file cannot know, so the checker does not guess.

A container holding **only `makera.prj`** (toolpaths never computed) is treated as parameters-only: an operation with a declared end depth still gets a declared-depth plunge segment through z-floor; the other geometry checks SKIP with reasons.

The report ends with a cross-operation check: one tool number bound to different tools in different operations is a `tool-consistency` FAIL.

## 检查别人的文件（无刀库模式） / Checking someone else's file (no-library mode)

从 Makerables 或论坛下载的文件，用你的 Studio 刀具库核对时要有预期管理：

- **没有库也能查**：找不到刀具库数据库时（发现顺序：`--db` → Studio 标准位置 → 仓库内快照），`tool-data` 给 WARN 「未核实」并改用文件头数值继续其余检查。 这就是"无库模式"，不是错误。
- **有库时，外来文件的 tool-data FAIL 多半是同刀异名**：对方表头写英文刀名、你的库里是另一语言/另一命名的同一支刀—— 检查器按名核对，必然报不一致。 这类 FAIL 要逐条看：名字不同但刀径、刀号对得上，多半是命名差异；刀径也对不上，才是真问题。
- **但别把真抓的一起放过**：同一份外来工程里可能同时藏着真超限。 一份真实下载的夹具工程里出现过：

```text
[WARN] modal: Units, feed scan and spindle/feed caps
       WARN: spindle speed 12500 rpm exceeds the 12000 rpm cap (line 1)
[WARN] stock-bounds: Toolpath inside stock outline
       WARN: toolpath reaches (205.49, 2.05) mm, outside the stock outline
             202.60 x 102.00 mm by more than the tool radius (1.59 mm)
```

对方按他自己的机器/习惯设的 12500 rpm，超过你登记的上限就是超限—— 这正是检查器存在的意义。外来文件的正确姿势是逐项定期望，而不是套用"自己文件应零 FAIL"的标准。

Set expectations before checking a downloaded file against your Studio library:

- **No library is fine**: when no database is found (discovery: `--db` → Studio's standard location → an in-repo snapshot), `tool-data` WARNs 'unverified' and the remaining checks proceed on header values. That is the no-library mode, not an error.
- **With a library, foreign files often FAIL tool-data on names alone**: the author's header names a tool in another language or naming scheme than your library's entry for the same physical tool, and the check compares names. Judge each finding: name differs but number and diameter agree → most likely naming; diameter disagrees too → a real problem.
- **But do not wave the real catches through with the noise**: the same foreign project can hide a genuine exceedance. A real downloaded fixture project produced:

The author's 12500 rpm, set for their machine and habits, exceeds your registered cap — that is exactly what the checker is for. The right posture for foreign files is per-check expectations, not the zero-FAIL standard you hold your own files to.

## 运行日志审计走读 / Runlog audit walkthrough

跑完一单，把汇编运行日志喂回去（格式见 [runlog-audit.md](runlog-audit.md)）：

```bash
nccheck audit runlog.md
```

一份真实审计输出（最小示例日志：T3 在两场之间重装过）：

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

读法：提取计数先行（抽到几条 TL0/G54/PRB/报警）；G54 与 PRB 全符时是 note 留痕、不占 findings；漂移 WARN 点名两端值与场次；报警是 INFO—— 标定数据，不是缺陷。登记册里录了 `tl0_anchor` 后，报告还会多一张 TL0→stickout 换算表，并可 `--tl0-out evidence.json` 写出证据文件。

After a run, feed the compiled run log back (format: [runlog-audit.md](runlog-audit.md)):

A real audit report (a minimal example log in which T3 was re-seated between sessions):

How to read it: extraction counts first (how many TL0 / G54 / PRB / alarm records were found); a fully-matching G54 or PRB set leaves a note, not findings; a drift WARN names both values and both sessions; alarms are INFO — calibration data, not defects. Once a `tl0_anchor` is recorded in the registry, the report adds a TL0→stickout conversion table, and `--tl0-out evidence.json` writes the evidence file.

## 退出码与脚本化 / Exit codes and scripting

| 退出码 / Exit | 何时 / When |
|---|---|
| 0 | 无 FAIL / no FAIL |
| 1 | 任一检查或审计结论 FAIL / any FAIL |
| 2 | 输入/配置错误：文件不可读、插件校验失败、`.mks` 场景版本不支持、参数成对缺失（如只给 `--place-x`）、安全数值非法（NaN/负余量/区间倒置等，消息点名参数） / input or config error, including an invalid safety value (NaN, negative margin, inverted interval -- the message names the parameter) |

开切前例行脚本可以只认退出码：

```bash
nccheck job.nc --format json > report.json || echo "STOP: nccheck verdict FAIL"
```

`--format json` 的结构与字段名与语言无关、恒定：顶层有 `machine_identity`、`plugins`、`checks[]`（每项 `id` / `status` / `findings[]`，发现带 `severity` / `line` / `message`），工程流程另有 `operations[]` 与 `tool_consistency`，审计流程有 `extracted` 与 `findings`。 `spindle-box` 的 `data.stickout_sources` 逐刀记录伸出长出处层级—— 脚本要判断"这份结论用了哪层数据"时读它。

A pre-run routine can key on the exit code alone:

The `--format json` structure and field names are locale-independent and stable: top-level `machine_identity`, `plugins`, and `checks[]` (each with `id` / `status` / `findings[]`; findings carry `severity` / `line` / `message`); the project flow adds `operations[]` and `tool_consistency`; the audit flow has `extracted` and `findings`. The `spindle-box` check's `data.stickout_sources` records, per tool, which stickout tier each verdict rests on — read it when a script needs to know how much to trust a clearance.
