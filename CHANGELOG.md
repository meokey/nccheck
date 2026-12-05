# 更新日志 / Changelog

各版本的用户可见变化（新版本在前）。版本号与程序
`--version` 无关的历史以本文件为准。

User-visible changes per release, newest first.

## 0.3.4 — 新增机型 / New machine model

- 新增机型插件 **NestWorks C500**（厂商公布值：工作区
  240 × 210 mm、主轴上限 18,000 RPM、运动速度上限
  5,000 mm/min）。官方未公布的数据（对刀仪位置、Z 工
  作高度等）不建模，对应检查如实跳过；装 ATC 的机器工
  作区更小，插件内注明、可用单机插件收窄。
  New model plugin: **NestWorks C500** (vendor-published
  values: 240 × 210 mm working area, 18,000 RPM spindle
  cap, 5,000 mm/min motion-speed cap). Data the vendor
  does not publish (tool-setter position, Z work height)
  is not modelled and the dependent checks skip honestly;
  ATC-fitted machines have a smaller working area — noted
  in the plugin and narrowable via a unit plugin.

## 0.3.3 — 插件式配置 / Plugin-style configs

- 机型与单机改为**插件**：`config/models/<id>.json` 一个机
  型一份、`config/units/<id>.json` 一台实机一份；新增机器
  = 往目录放一个 JSON，不改引擎、不动已有配置。
  Machine models and units are now **plugins**:
  `config/models/<id>.json` per model, `config/units/<id>.json`
  per physical machine; adding a machine is dropping in one
  JSON file.
- 单机插件的机型声明（brand + model）**必填**；绑定两路
  （`extends` / 按声明身份自动绑）；声明的机型没有公开插
  件时，参数齐全的单机**独立加载**并在报告中注明；参数不
  全又无处继承则报错点名缺失节。
  A unit plugin's model declaration (brand + model) is
  **mandatory**; binding is by `extends` or by declared
  identity; a unit whose declared model has no public plugin
  loads **standalone** when complete (the report says so),
  and fails closed naming the missing sections when not.
- 选择顺序成文：显式 `--machine` → 文件自报机型自动匹配
  → 唯一单机插件 → 出厂兜底；多义一律报错列候选。报告
  （NC / 工程 / 审计三流）呈现插件链与绑定结论，JSON 带
  `plugins` 对象。`--units-dir` / `NCCHECK_UNITS_DIR` 可指
  定用户单机目录。
  Selection order documented: explicit `--machine` → the
  file's declared-machine auto-match → the single unit plugin
  → shipped fallbacks; ambiguity is an error listing the
  candidates. All three report flows (NC / project / audit)
  show the plugin chain and binding outcome; JSON carries a
  `plugins` object. `--units-dir` / `NCCHECK_UNITS_DIR` point
  at a user units directory.
- 旧单文件登记册保留为兼容垫片：按路径显式引用照旧加载。
  Legacy single-file registries remain as compatibility
  shims: explicit paths load exactly as before.

## 0.3.2 — 运行日志审计 / Runlog audit

- 新增子命令 `nccheck audit <runlog.md>`：审计汇编格式的
  Studio MDI 运行日志，提取 TL0（每刀，带日期/场次）、
  G54 声明、PRB 读数与报警事件。
  New subcommand `nccheck audit <runlog.md>`: audits a
  compiled Studio MDI run log, extracting TL0 per tool (with
  dates/sessions), G54 statements, PRB readings and alarm
  events.
- 结论：同刀 TL0 跨场次漂移 > 阈值（默认 0.05 mm）WARN；
  日志 G54 与登记册不符 FAIL；PRB 折算出可达盒 FAIL（单
  向证伪）；报警事件 INFO 列出（标定数据）。
  Findings: same-tool TL0 drift beyond the threshold
  (default 0.05 mm) WARNs; a logged G54 disagreeing with the
  registry FAILs; a PRB reading converting outside the
  reachable box FAILs (one-directional falsification); alarm
  events are listed as INFO (calibration data).
- **K 锚点**：登记册录入一支刀的实测伸出长与其 TL0
  （`tl0_anchor`）后，审计把每支刀的最新 TL0 换算为伸出
  长，并可 `--tl0-out` 写出带日期与 `runlog-derived` 出处
  的证据 JSON；未录锚点时 TL0 只作一致性核对，报告明说。
  **The K anchor**: record one tool's measured stickout with
  its TL0 (`tl0_anchor`) and the audit converts every tool's
  latest TL0 into a stickout, optionally written with
  `--tl0-out` as evidence JSON carrying dates and the
  `runlog-derived` provenance; without an anchor, TL0 stays
  consistency-only and the report says so.

## 0.3.1 — 机器身份绑定 / Machine identity binding

- 每份配置新增 `machine` 身份块（品牌/型号/变体；私有配
  置另有 unit 槽位与参数来源）：兜底参数是所标机型的厂商
  公布值，私有参数是某一台实机的实测值，换型号不得沿
  用。无身份块的旧配置照常加载、身份报 unknown。
  Every config gained a `machine` identity block (brand /
  model / variant; private configs add a unit slot and a
  parameter source): fallback parameters are the named
  model's vendor-published values, private parameters are
  one unit's measured values — never reuse across models.
  Legacy configs without a block load as before, identity
  reported as unknown.
- 新增检查 `machine-identity`：文件自报机型与登记册身份
  在品牌/型号上对不上 → WARN 点名两边（只 WARN 不
  FAIL）；变体只在文件格式能声明时才比（Studio 文件分不
  出 Z1 与 Z1 Pro，声明不了时 INFO 注明未比）。
  New `machine-identity` check: a file whose declared brand
  or model disagrees with the registry identity WARNs,
  naming both sides (WARN only, never FAIL); a variant
  compares only when the file's format can state one (Studio
  files cannot distinguish a Z1 from a Z1 Pro — when they
  cannot, an INFO records the variant as not compared).
- 报告头打印参数所属身份与来源；JSON 报告新增
  `machine_identity` 对象。
  Report headers print the identity and source the parameters
  belong to; JSON reports gained a `machine_identity` object.

## 0.3.0 — 工程文件输入 / Project-file input (.mks / .prj)

- 检查器可直接吃 Makera Studio 工程文件：`.mks`（ZIP：
  `makera.prj` + `makera.bin` `scene_v3`）与只有参数的
  `.prj`。逐工序合成刀路段流，喂同一套检查；每个（装夹
  面， 工序）独立出报告段，坯料自动从工程读取。
  The checker now reads Makera Studio project files
  directly: `.mks` (a ZIP: `makera.prj` + `makera.bin`
  `scene_v3`) and parameters-only `.prj`. Toolpath segments
  are synthesised per operation and fed to the same checks;
  each (setup, operation) gets its own report section, and
  the stock loads from the project automatically.
- 板架系检查需 `--place-x/--place-y` 给摆放才跑，否则
  SKIP 注明，绝不臆测；翻面装夹只跑参数与坯料相对检查。
  新增检查 `stock-bounds` 与跨工序 `tool-consistency`
  （同刀号绑不同刀 = FAIL）。
  Plate-frame checks run only with a user-supplied placement
  (`--place-x/--place-y`), else SKIP with the reason — a
  placement is never invented; flipped setups get parameter
  and stock-relative checks only. New checks: `stock-bounds`
  and the cross-operation `tool-consistency` (one tool
  number bound to different tools = FAIL).
- 信任规则：工程机器块不可信（限值永远以登记册为准，机
  器块只产生出入说明）；工程数值一律清洗（未初始化垃圾
  值视为缺失）；场景非 `scene_v3` 干净报错。覆盖限度明
  示：工程几何无快移/进给之分、安全高度空移未存储——工
  程检查是工程阶段检查，导出 NC 仍是最终依据。
  Trust rules: the project's machine block is untrusted
  (limits always come from the registry; the block can only
  produce discrepancy notes); every project number is
  sanitised (uninitialised garbage reads as absent); a
  non-`scene_v3` scene is a clean error. Coverage limit
  stated: project geometry has no rapid/feed distinction and
  stores no safe-height traverses — a project check is a
  project-stage check, and the exported NC remains the
  ground truth.

## 0.2.3 — 双语输出 / Bilingual output

- 全部用户可见输出走消息目录：`--lang en|zh` 与环境变量
  `NCCHECK_LANG` 切换（优先级：参数 > 环境变量 > 英文），
  英文与简体中文两套目录完整对齐、缺条目回退英文。JSON
  报告结构与字段名不随语言变。
  All user-facing output goes through a message catalogue:
  `--lang en|zh` and the `NCCHECK_LANG` environment variable
  (precedence: flag > env > English), with complete aligned
  English and Simplified Chinese catalogues and English
  fallback for missing keys. JSON structure and field names
  never change with locale.
- 文档政策成文：对外文档一份双语、代码内说明全英文。
  Documentation policy recorded: one bilingual document for
  external docs; English only inside the code.

## 0.2.2 — 伸出长三层取数 / Three stickout tiers

- 主轴盒检查的伸出长按三层取数：① 库内实测值（缺省时表
  头记录值）；② 公式估算（总长 − 套环尾长；尾长官方默
  认约 12 mm 入配置、私有可覆盖；总长来自可选的 OAL 补
  充文件）；③ 刃长下界。每份报告逐刀注明层级与出处，
  JSON 带 `stickout_sources`。
  The spindle-box check now resolves stickout in three
  tiers: (1) the recorded library value (the header value as
  fallback); (2) a formula estimate (overall length − collar
  tail; the tail's vendor default of about 12 mm lives in
  the config and can be overridden per machine; overall
  lengths come from an optional OAL supplement); (3) the
  flute-length lower bound. Every report states the tier and
  provenance per tool; JSON carries `stickout_sources`.
- 估算层容差规则：结论按容差带两端判——带外才给确定结
  论，带内会翻一律降级 WARN；估算值 ≤ 刃长的数据矛盾直
  接拒绝使用。估算永不静默放行、永不在自身不确定带内硬
  FAIL。
  Tolerance rule for estimates: verdicts are made at both
  ends of the tolerance band — certainty only outside the
  band, WARN whenever the band would flip the verdict; an
  estimate not greater than the flute length is contradictory
  data and is rejected. An estimate never silently passes
  and never hard-fails inside its own uncertainty.

## 0.2.1 — 禁区改为派生 / Zones are derived, not stored

- 对刀仪避让区改由原始量派生（`centre ± zone_half_size`），
  配置不再存第二份禁区事实；仍带旧 `zone_rect` 的配置在
  加载时与派生值核对，不一致直接报错拒绝加载（fail
  closed），一致以派生值为准。
  The setter avoidance zone is now derived from raw inputs
  (`centre ± zone_half_size`); configs no longer store a
  second copy of the zone. A legacy `zone_rect` is validated
  against the derived zone at load — a mismatch is a load
  error (fail closed), a match is accepted with the derived
  value winning.
- 新增检查 `zone-overlap`：本单声明障碍物（项目级）足迹
  与机器级禁区相交 → WARN；两层数据来源严格分离。
  New `zone-overlap` check: a declared per-job obstacle
  (project level) whose footprint intersects a machine-level
  forbidden zone WARNs; the two layers' data sources are
  kept strictly apart.

## 0.2.0 — 三维禁区 / 3D forbidden zones

- `setter-zone` 升级为全三维刀刃扫掠：按每段自身高度区间
  求交，碰柱体（进给/快速一律）FAIL，进给入避让区 FAIL、
  快速入区 WARN。
  `setter-zone` became a full 3D blade sweep: per-segment
  height ranges are intersected; hitting the column (feed or
  rapid) FAILs, feed into the avoidance zone FAILs, rapid
  into the zone WARNs.
- 新增 `gantry-fit`（声明障碍物对照龙门剖面）与
  `spindle-box`（主轴总成扫掠盒；伸出长暂以刃长下界取
  数）两项三维检查。
  New 3D checks: `gantry-fit` (declared obstacles against the
  gantry profile) and `spindle-box` (the spindle assembly's
  swept box; stickout initially taken as the flute-length
  lower bound).

## 0.1.0 — 首个版本 / First release

- 对 Studio 导出的 `.nc` 程序做确定性几何与规则检查：
  `travel-box`（刀心出盒 FAIL、刀盘外伸 WARN 的口径由真
  实找平文件定版）、`setter-zone`（2.5D 版）、`z-floor`、
  `tool-data`（与 Studio 刀具库交叉核对，含库列语义：自
  定义刀表 `cutterDiameter` 是柄径、切削径看
  `cutterTipDiameter`)、`modal`、`north-overhang`。
  Deterministic geometric and rule checks for
  Studio-exported `.nc` programs: `travel-box` (centre
  outside = FAIL, disc overhang = WARN — the rule settled by
  a real surfacing file), `setter-zone` (the 2.5D version),
  `z-floor`, `tool-data` (cross-checked against the Studio
  library, including its column semantics: in the custom-tool
  table `cutterDiameter` is the shank and the cutting
  diameter is `cutterTipDiameter`), `modal`,
  `north-overhang`.
- 机床数据只在 JSON 配置里（引擎零机床数值）；示例配置
  为占位数值并明确标注不可用于真实检查；报告带行号与退
  出码（0/1/2）。
  Machine data lives only in the JSON config (the engine
  holds no machine numbers); the example config carries
  clearly-marked placeholder values that must not be used for
  real checks; reports carry line numbers and exit codes
  (0/1/2).
