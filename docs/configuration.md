# 配置：插件式机器数据 / Configuration: plugin-style machine data

引擎里没有任何机器数值。全部参数在 JSON 里，按**插件**组织：一个文件 = 一个机型，或一个文件 = 一台实机。本文档按 "先说清哪个文件说了算，再说继承，最后给字段"的顺序写。

- [两层模型](#两层模型--the-two-layer-model)
- [选择规则](#选择规则--selection-rules)
- [继承与绑定规则](#继承与绑定规则--inheritance-and-binding-rules)
- [三个完整例子](#三个完整例子--three-worked-examples)
- [实测数据从哪来](#实测数据从哪来--where-measured-numbers-come-from)
- [刀具库与总长补充文件](#刀具库与总长补充文件--the-tool-library-and-the-oal-supplement)
- [字段速查](#字段速查--field-reference)
- [旧版单文件配置](#旧版单文件配置--legacy-single-file-configs)

The engine contains no machine numbers at all. Every parameter lives in JSON, organised as **plugins**: one file = one machine model, or one file = one physical machine. This document is ordered the way you need it: *which file wins* first, *what inheritance does* second, *the fields* last.

## 两层模型 / The two-layer model

```text
机型插件 model plugin          单机插件 unit plugin
config/models/<id>.json   ──►   config/units/<id>.json
一个机型的厂商公布值              你这一台的实测覆盖值
vendor-published values         your unit's measured overrides
（兜底层 / fallback layer）       （实机层 / measured layer）
```

- **机型插件**：一个机型一份，带该机型的身份块（品牌/型号/变体）与全套参数—— 厂商公布值与名义兜底值。 出厂四份：`makera-z1pro`、`nestworks-c500` 与 `tooldance-x1` （真实机型层）与 `example-z1`（虚构示例，数值全是占位）。 `nestworks-c500` 只带厂商公布的行程与限值；该机型未公布对刀仪位置，相应的禁区检查在这一层不启用（见插件文件内的说明）。
- **单机插件**：一台实机一份，带它自己的身份块、可选的 `extends`、以及**只有与机型层不同**的字段（实测值、 `tl0_anchor`、私有阈值）。
- **参数与身份绑定**：兜底参数是**所标机型的厂商公布值**、按该机型身份组织；单机参数是**某一台实机的实测值**、按那台机器身份组织。 用别的型号的人不得沿用他人的参数。

单机插件目录可用 `--units-dir <目录>` 或环境变量 `NCCHECK_UNITS_DIR` 指定；给定后**取代**出厂 `config/units`。

- A **model plugin** carries one model's identity block (brand / model / variant) and its full parameter set — vendor-published and nominal fallback values. Four ship: `makera-z1pro`, `nestworks-c500` and `tooldance-x1` (real model layers) and `example-z1` (a fictional example; every number is a placeholder). `nestworks-c500` carries the vendor-published envelope and limits only; the vendor does not publish the tool-setter position, so the setter-zone checks stay disabled at that layer (see the notes inside the plugin file).
- A **unit plugin** carries one physical machine: its own identity block, an optional `extends`, and **only the fields that differ** from the model layer (measured values, the `tl0_anchor`, private thresholds).
- **Parameters are bound to an identity**: fallback parameters are the **named model's vendor-published values**, organised under that model's identity; unit parameters are **one specific unit's measured values**, under that unit's identity. Never reuse another model's — or another unit's — parameters.

The units directory can be pointed elsewhere with `--units-dir <dir>` or the `NCCHECK_UNITS_DIR` environment variable; when given, it **replaces** the shipped `config/units`.

### 支持的机型 / Supported models

出厂真实机型层如下（`nccheck --list-supported` 同一份列表；由插件 metadata 生成，勿手改标记区内内容）。畸形机型插件 （JSON 坏、厂商层缺身份）让列表大声失败并点名文件，永不静默少列。

<!-- BEGIN GENERATED supported-models -->
- **Makera** — <https://www.makera.com/>
  - Makera Z1 Pro (`--machine makera-z1pro`)
- **NestWorks** — <https://shop.nestworks.ai/>
  - NestWorks C500 (`--machine nestworks-c500`)
- **ToolDance** — <https://tooldance.ai/>
  - ToolDance X1 (`--machine tooldance-x1`)

> 厂商链接是为致谢其公布数据而列；列出不等于厂商背书，也不构成合作关系。
>
> Vendor links are listed with thanks for the published data this checker relies on; listing is not an endorsement by, or a partnership with, any vendor.
<!-- END GENERATED supported-models -->

The shipped real model layers are listed below (the same list `nccheck --list-supported` prints; generated from plugin metadata -- do not hand-edit inside the markers). A malformed model plugin (bad JSON, vendor layer without identity) fails the listing loudly naming the file, never silently omitting a machine.

## 选择规则 / Selection rules

解析顺序（先命中者胜）——Selection order (first hit wins):

1. **显式选择**：`--machine <插件 id | 插件文件路径 | 普通登记册 JSON 路径>`（`--config` 是它的旧别名）。
2. **按文件自报机型自动匹配**：待检文件声明的机型（NC 表头 / .mks 机器块）与插件身份匹配者—— 单机插件优先、其次机型插件。 比较粒度与身份检查相同：品牌+型号须等；变体只在文件格式能声明变体时才比（Studio 文件分不出 Z1 与 Z1 Pro，见 [checks.md](checks.md#machine-identity)）。
3. **唯一单机插件**：发现到的单机插件恰好只有一个时用它。
4. **出厂兜底**：旧私有登记册文件 → 示例机型插件 → 旧示例文件（全新安装通常止于示例机型插件）。

**多义即错误**：任一步出现多个候选，立即报错并列出候选，绝不静默替你选：

```text
nccheck: ambiguous machine selection: the default selection matches multiple plugins: unit-a (…/units/unit-a.json), unit-b (…/units/unit-b.json); pass --machine <plugin-id or path> to choose
```

报告头永远呈现解析结果：插件链（如 `unit: <id> -> model: <id>`）、绑定结论、参数所属身份与来源。JSON 报告带 `plugins` 对象（各插件文件路径、绑定方式、声明机型、单机层覆盖的节清单）。

1. **Explicit selection**: `--machine <plugin id | plugin file path | plain registry JSON path>` (`--config` is its legacy alias).
2. **Auto-match on the checked file's declared machine** (NC header / .mks machine block): unit plugins first, then model plugins, at the identity check's granularity — brand + model must be equal; a variant compares only when the file's format can state one (Studio files cannot distinguish a Z1 from a Z1 Pro).
3. **The single unit plugin**, when exactly one is discovered.
4. **Shipped fallbacks**: the legacy private registry file → the example model plugin → the legacy example file (a fresh install normally ends at the example model plugin).

**Ambiguity is an error**: multiple candidates at any step abort with the candidates listed — a registry is never picked silently:

The report header always shows the outcome: the plugin chain (e.g. `unit: <id> -> model: <id>`), the binding result, and the identity + source the parameters belong to. JSON reports carry a `plugins` object (each plugin file's path, the binding, the declared model, and the sections the unit layer overrode).

## 继承与绑定规则 / Inheritance and binding rules

1. **机型声明强制**：单机插件的身份块**必须**写 brand + model—— 缺失即拒绝加载（报错点名单机文件）。 机型插件同样必须声明 brand + model 且自备完整参数。
2. **绑定两路**：写了 `extends: "<机型插件 id>"` 按它绑；没写按单机声明的机型身份在机型目录里自动绑（brand + model 须等；变体仅当双方都声明且不同才排除）。
3. **绑定失败即拒绝**：`extends` 指向不存在的机型插件、或其身份与单机声明的机型矛盾、或声明机型同时匹配多个机型插件（需用 `extends` 消歧）—— 一律 fail closed，报错点名文件与问题，绝不部分加载。
4. **公开基底可选**：声明的机型在公共集里没有对应机型插件，是**正常状态、不是错误**。 此时单机插件**独立 （standalone）加载**，条件是它自备齐全部必需节 （`reachable_box_plate`、`north_wall`、`setter`、 `frames`、`limits`）；缺节又无处继承 → 报错并点名文件与缺失的节。 报告会明说绑定结论是 standalone、无继承层。
5. **覆盖粒度**：加载时**递归**深合并—— 嵌套 dict 逐键合并到任意深度（单机只改 `north_wall.wire_band` 的一个子键时其余子键保留），标量与列表整块替换。 `extends` 只是解析元数据，永不成为登记册数据；插件 id 只许字母/数字/点/连字符/下划线，永不是路径（`../` 类 id 拒绝加载）。
6. **优先级总序**：命令行选项（如 `--skin`、`--margin`） > 单机插件 > 机型插件 > 引擎内默认值（仅限 `defaults` 里的策略缺省，如留皮 0.3）。

<!-- -->

1. **Model declaration is mandatory**: a unit plugin's identity block **must** state brand + model — a missing declaration is refused at load (the error names the unit file). A model plugin must likewise declare brand + model and be complete on its own.
2. **Two binding routes**: an explicit `extends: "<model plugin id>"` binds by name; without it, binding is by the unit's declared model identity (brand + model equal; a variant excludes only when both sides state one and they differ).
3. **Broken bindings fail closed**: a dangling `extends`, an extended plugin whose identity contradicts the unit's declared model, or a declared model matching several model plugins (disambiguate with `extends`) — all refuse to load, naming the file and the problem. Nothing loads partially.
4. **The public base is optional**: a declared model with no model plugin in the public set is a **normal state, not an error**. The unit then loads **standalone**, provided its own content carries every required section (`reachable_box_plate`, `north_wall`, `setter`, `frames`, `limits`); incomplete with nothing to inherit from → an error naming the file and the missing sections. The report states the standalone binding and the absence of an inherited layer.
5. **Override granularity**: loading deep-merges **recursively** — nested dicts merge key by key at every depth (overriding one sub-key of `north_wall.wire_band` keeps its siblings); scalars and lists replace whole. `extends` is resolution metadata, never registry data; a plugin id is letters/digits/dot/dash/underscore only, never a path (`../`-style ids are refused).
6. **Overall precedence**: command-line options (e.g. `--skin`, `--margin`) > unit plugin > model plugin > engine defaults (policy defaults only, e.g. the 0.3 skin).

## 三个完整例子 / Three worked examples

### 例一：直接用出厂的 Z1 Pro 机型插件 / (i) Use the shipped Z1 Pro model plugin as-is

什么都不用写。把 Studio 导出的文件拿来查，解析会按文件自报机型自动匹配到 `makera-z1pro`（或显式 `--machine makera-z1pro`）。这时你用的是**厂商公布层**：限值与家族几何是公布值，逐机实测的节是名义兜底—— 报告头写明参数来源是 vendor-published。适合先跑通流程、查别人的文件；给自己的机器下结论前，应建单机插件（例二）。

Nothing to write. Check a Studio export and resolution auto-matches the file's declared machine to `makera-z1pro` (or pin it with `--machine makera-z1pro`). You are then on the **vendor-published layer**: limits and family geometry are published values, per-unit sections are nominal fallbacks, and the report header says the source is vendor-published. Good for learning the flow and for checking other people's files; before trusting verdicts for your own machine, add a unit plugin (example ii).

### 例二：给你的机器建单机插件（三个实测覆盖） / (ii) Add your unit plugin with three measured overrides

在 units 目录新建 `my-z1pro.json`（文件名即插件 id）。只写身份、`extends` 与你实测过的三节—— 其余全部继承机型层。下面的数值是**示意值**，请换成你自己机器的实测：

```json
{
  "machine_name": "My Z1 Pro (measured unit)",
  "machine": {
    "brand": "Makera",
    "model": "Z1",
    "variant": "Pro",
    "unit": "workshop machine",
    "parameter_source": "measured"
  },
  "extends": "makera-z1pro",
  "frames": {
    "g54_offset_plate_minus_machine": [201.40, 208.90],
    "plate_top_machine_z": -80.20
  },
  "reachable_box_plate": { "x": [-1.20, 204.80], "y": [2.90, 208.10] },
  "setter": {
    "centre": [191.20, 190.85],
    "zone_half_size": 10.0,
    "column_radius": 5.0,
    "top_height": 16.40
  },
  "tl0_anchor": null
}
```

解析后报告头会出现 `unit: my-z1pro -> model: makera-z1pro` 与绑定结论；`limits`、`gantry_profile` 等未写节全部来自机型层，JSON 的 `plugins.unit_overrides` 会列出你覆盖的节清单—— 出处一目了然。

Create `my-z1pro.json` in the units directory (the file name is the plugin id). Write only the identity, `extends`, and the three sections you measured — everything else is inherited. The numbers below are **illustrative**; replace them with your own unit's measurements:

After resolution the header shows `unit: my-z1pro -> model: makera-z1pro` with the binding outcome; unwritten sections (`limits`, `gantry_profile`, …) all come from the model layer, and the JSON `plugins.unit_overrides` lists exactly the sections you overrode — provenance at a glance.

### 例三：加一个没人公布过的新机型 / (iii) Add a machine model nobody has published

机型声明照写，公共集里没有它—— 不用先建机型插件：单机插件自备齐全部必需节即可独立加载，报告会注明 standalone、无继承层：

```json
{
  "machine_name": "Acme X9 (measured unit)",
  "machine": { "brand": "Acme", "model": "X9",
               "parameter_source": "measured" },
  "reachable_box_plate": { "x": [0.0, 180.0], "y": [0.0, 180.0] },
  "north_wall": { "D": 180.0, "wire_band": { "D": 175.0, "x_min": 140.0 } },
  "setter": { "centre": [170.0, 170.0], "zone_half_size": 10.0,
              "column_radius": 5.0, "top_height": 15.0 },
  "frames": { "g54_offset_plate_minus_machine": [180.0, 180.0],
              "plate_top_machine_z": -75.0 },
  "limits": { "spindle_rpm_max": 10000, "feed_max": 1500 }
}
```

等这个机型有了公布值，再把公共部分抽成 `config/models/acme-x9.json`，单机插件加上 `"extends": "acme-x9"` 并删掉已由机型层提供的节即可—— 绑定结论会从 standalone 变为 inherited。

Declare the model as usual; the public set need not contain it. A unit plugin carrying every required section loads standalone — no model plugin needs to exist first — and the report says so:

When published values for the model appear later, factor the shared part out into `config/models/acme-x9.json`, add `"extends": "acme-x9"` to the unit plugin, and delete the sections the model layer now supplies — the binding outcome flips from standalone to inherited.

## 实测数据从哪来 / Where measured numbers come from

单机层的每个数都应该来自**你对这台机器的一次实际测量**，而不是抄公布值或抄别人的单机文件—— 个体公差正是分层的理由。逐节口径：

| 节 / Section | 量什么 / What to measure | 怎么量（口径） / How (in outline) |
|---|---|---|
| `frames` | G54 绑定与底板顶面 Z / the G54 binding and the plate-top Z | 在机器上归零后读 `$#` 报的 G54（板架 = 机器 + 偏移）；底板顶面 Z 为测高基准面在机器坐标的值 / read the G54 the machine reports after homing (plate = machine + offset); the plate-top Z is the probed datum plane in machine coordinates |
| `reachable_box_plate` | 刀心在板架里实际能到的 X/Y 极值 / the tool centre's actual reachable extremes in the plate frame | 逐轴慢送到软限位/实测止点，把机器坐标极值按 G54 折算到板架 / jog each axis to its soft limit or measured stop and convert the machine-frame extremes through the G54 |
| `setter` | 对刀仪柱心（板架）、柱半径、顶面高 / the setter column centre (plate frame), radius, top height | 探针/寻边器测柱心，卡尺测柱径，顶面高以底板顶面为基准测 / probe the column centre, caliper the column diameter, measure the top height from the plate top |
| `setter_cable` | 对刀仪电线上升段位置（板架 X 带 / Y 近似）与线径 / the tool-setter cable's rise position (plate-frame X band, approximate Y) and diameter | 电线自底板下穿出、在北缘外固定夹后向上延伸；量上升段相对底板北缘的 X 带与 Y 位置。超尺寸板北缘悬出会压上升段，让位须避开；检查器暂未读此节（已知缺口） / the cable exits under the plate, is clipped outside the north edge, then rises; measure the rise band against the plate north edge. An oversize board overhanging north presses the rising segment, so reliefs must clear it; no check reads this section yet (known gap) |
| `north_wall` | 北墙限 D 与电线带 / the north-wall limit D and the wire band | 坯料北缘悬出与行程的几何实测：北端在不撞机壳内壁/电线的前提下能送到的位置 / a geometric measurement of blank overhang vs travel: how far north the bed can go before the housing's inner wall / wiring is reached |
| `walls` | 东/南/西墙限 / the east/south/west wall limits | 与北墙同口径逐边实测：该方向坯料边缘超出刀位极值多少会碰机壳内壁；没量就别登记，该边记未知 / measure each side the same way as the north wall: how far the blank edge may extend beyond the extreme tool position before it reaches the housing wall; leave unmeasured sides unregistered (they read unknown) |
| `gantry_profile` | 龙门开口净宽随高度的剖面 / the gantry opening's clear width by height | 在若干高度上实测开口东西净宽与中心轴，逐点登记 `(z, width)` / measure the clear width and centre axis at several heights and register `(z, width)` points |
| `spindle_box` / `gantry_station` | 主轴总成足迹/高度与工位几何 / the spindle assembly's footprint/height and the station geometry | 卡尺测总成外形；工位几何（轴线相对横梁南面的距离）按装配关系实测 / caliper the assembly; measure the station geometry (axis to the beam's south face) from the assembly |
| `stickout.collar_tail_mm` | 套环尾长（公式层常数） / the collar tail (formula-tier constant) | 官方默认约 12 mm 是兜底；做一次单刀校准（装夹实测量一支刀的伸出长，与其总长对照）把差值折进本机值 / the vendor default ≈ 12 mm is the fallback; fold in a one-tool calibration (measure one mounted tool's stickout against its overall length) |
| `tl0_anchor` | TL0 锚点 / the TL0 anchor | 见 [runlog-audit.md](runlog-audit.md)：一支刀的实测伸出长 + 它当时的 TL0 / see the runlog-audit doc: one tool's measured stickout together with its TL0 |

**别人的实测值不是你的。** 两个同型号机器的 G54、可达盒极值、对刀仪位置可以差出零点几毫米—— 恰是检查要分辨的量级。单机文件可以借结构，不能借数字。

Every number in a unit plugin should come from **an actual measurement of your unit** — not copied from published values or from someone else's unit file; per-unit tolerance is the whole point of the layering. Section by section:

**Another unit's measured values are not yours.** Two units of the same model can differ by tenths of a millimetre in G54, box extremes and setter position — exactly the magnitude the checks are asked to resolve. Borrow a unit file's structure, never its numbers.

## 刀具库与总长补充文件 / The tool library and the OAL supplement

**刀具库（只读自动发现）**：刀具与材料数据来自 Studio 自己的库数据库，检查器只读打开（带 WAL 时先复制到临时目录打开副本，原文件零改动）。发现顺序：`--db` 指定路径 → Studio 标准位置（`%APPDATA%\Roaming\MakeraStudio\ makera_library.db`）→ 仓库内的日期快照（以最新为准；归档/参考目录不参与发现，同日多份基线报错而非任选）。显式 `--db` 指向不存在的文件是退出码 2 的错误，永不静默当作无库。报告永远注明所用来源，并注明重复刀具/材料行（确定性取首行）。找不到库时涉刀检查降级 WARN「未核实」，不会静默放行。

**列语义陷阱（务必知道）**：Studio 库的自定义刀表里， `cutterDiameter` 存的是**柄径**（¼″ 柄恒 6.35），**切削径是 `cutterTipDiameter`**；官方刀表才用 `cutterDiameter` 作切削径。检查器按此规则取径；你若自己写脚本读库，混淆这两列会让所有刀径核对全盘误报。

**总长补充文件（可选）**：库里不记刀具总长，公式估算层 （见 [checks.md](checks.md#伸出长出处层级--stickout-source-tiers)）的总长来自一个用户自备的小 JSON：`--tool-oal-json` 指定，或登记册/插件链同目录下的 `tool-oal.private.json`（自动发现）。文件里的条目是用户的**声明**—— 该刀装了按安装器默认设置的套环、公式适用；不在文件里的刀不进公式层：

```json
{ "tools": { "7": { "oal_mm": 45.0, "source": "vendor tool library" },
             "8": 63.5,
             "9": { "kind": "probe", "source": "my touch probe" } } }
```

条目还可声明刀具类别 `kind`（`cutter` 缺省 / `laser` / `probe` / `pen` / `drag_knife`），可只声明类别不带总长； modal 检查据此判转动是否适当（非旋转附件转动 = FAIL）。 无法识别的 kind 会明示并按未知处理，绝不冒充刀具。 没有条目的刀类别未知—— 检查会如实降级，不猜。

**The tool library (read-only, auto-discovered)**: tool and material data come from Studio's own library database, opened strictly read-only (with WAL sidecars present, a temporary copy is opened instead; the original is never modified). Discovery: an explicit `--db` path → Studio's standard location (`%APPDATA%\Roaming\MakeraStudio\ makera_library.db`) → a dated snapshot kept in the repository (newest wins; archive/reference directories are excluded from discovery, and same-date duplicate baselines are an error, not an arbitrary pick). An explicit `--db` naming a missing file is an exit-2 error, never a silently absent library. Reports always cite the source used and note duplicate tool/material rows (first by rowid, deterministic). With no database, tool-dependent checks degrade to WARN 'unverified' — never a silent pass.

**The column-semantics trap (know this)**: in the Studio library's custom-tool table, `cutterDiameter` holds the **shank diameter** (a ¼″ shank is always 6.35), and the **cutting diameter is `cutterTipDiameter`**; only the official tool table uses `cutterDiameter` as the cutting diameter. The checker reads accordingly; if you script against the library yourself, confusing the two columns makes every diameter verdict wrong.

**The OAL supplement (optional)**: the library records no overall lengths, so the formula tier's lengths come from a small user-supplied JSON: `--tool-oal-json`, or `tool-oal.private.json` beside the registry / in the plugin chain's directories (auto-discovered). An entry is the user's **declaration** that the tool carries a collar fitted at the installer's default, so the formula applies; unlisted tools never get the formula tier:

An entry may also declare the tool `kind` (`cutter` by default / `laser` / `probe` / `pen` / `drag_knife`), with or without an overall length; the modal check judges rotation appropriateness from it (a rotating non-rotating attachment FAILs). An unrecognised kind is reported and treated as unknown, never as a cutter. A tool with no entry has unknown kind — checks degrade honestly instead of guessing.

## 字段速查 / Field reference

登记册顶层节（机型插件须自备齐全；单机插件按需覆盖）： Top-level registry sections (a model plugin carries them all; a unit plugin overrides as needed):

| 节 / Section | 内容 / Contents |
|---|---|
| `machine` | 身份块：`brand` / `model` / `variant` / `unit` / `parameter_source` / `vendor_url`（厂商官网，致谢链接）/ the identity block (vendor_url: vendor website, a thanks link) |
| `machine_name` | 自由文本显示名（仅显示用，身份永不从此反推） / free-text display name (display only; identity is never derived from it) |
| `reachable_box_plate` | `x` / `y`：刀心可达盒（板架） / the tool-centre reachable box, plate frame |
| `frames` | `g54_offset_plate_minus_machine`、`plate_top_machine_z` / the G54 offset and plate-top Z |
| `setter` | `centre`、`zone_half_size`（避让区由此派生）、`column_radius`、`top_height` / centre, zone half-size (the zone is derived from these), column radius, top height |
| `setter_cable` | `diameter`、`rise_x_range`、`rise_y_approx`（私有实测，暂无检查读取） / cable diameter and rise band (private measured data, no check reads it yet) |
| `north_wall` | `D`、`wire_band{x_min, D}`：北墙限与更严的电线带 / the north wall limit and the stricter wire band |
| `walls` | 东/南/西（及北）墙限：每边 `{limit, provenance}`，limit 为坯料最大悬出 mm，provenance 写测量出处。未登记的边明示未知、绝不假设无墙—— 桌面机一般四边都有墙，量了再登记 / east/south/west (and north) wall limits: per side `{limit, provenance}`, limit = max blank overhang in mm, provenance = how it was measured. An unregistered side reads explicitly unknown, never assumed clear — desktop machines generally have walls on every side; register a side once measured |
| `modal_defaults` | 登记的开机模态默认：`plane`（G17/G18/G19）、`coolant`（air 风冷/mist/flood/none）。文件未设置时在模态码读出中标「登记默认/机器登记」显示，文件字优先；未登记记未知 / registered power-on modal defaults: `plane` (G17/G18/G19) and `coolant` (air/mist/flood/none). Shown labelled as registered defaults in the modal readout when the file never sets them; file words override; unregistered reads unknown |
| `limits` | `spindle_rpm_max`、`feed_max`（适配上限）、`*_published`（厂商公布值）、`feed_firmware_clamp`（固件钳制限，私有层）、`axis_feed_max`（逐轴上限，声明才查）、`rapid_rate_mm_min`（登记快移速率，加工单时间估计用；未登记快移时间记未知） / adapted caps, vendor-published caps, firmware clamp (private layer), per-axis caps (checked only when declared), registered rapid rate for the setup-sheet time estimate (unregistered = rapid time unknown); a cap with no confirmed published figure is omitted and reported unknown, never guessed |
| `defaults` | 策略缺省：`skin_allowance`(0.3)、`setter_margin`(0)、`diameter_tolerance`(0.02)、`north_warn_band`(5)、`stock_thickness_tolerance`(0.05)、`gantry_margin`(0)、`plunge_feed_ratio`、`probe_feed_warn`(300，快速探针速率)、`probe_feed_slow_warn`(90，XY 慢速探针速率；未声明回退 90/300 并注明)、`override_low_warn_pct`(50)、`no_tool_declaration_severity` / policy defaults: probe fast/slow rates (undeclared falls back to 90/300, stated in findings), low-override rubbing threshold |
| `dialect` | 方言行为声明（未声明 = 未知、明说不假设）：`same_tool_m6`（`skip` 同刀 M6 静默跳过不测长 / `remeasure`）、`override_codes`（M220/M223 为进给/主轴倍率）、`g10_z_resets_tl0`（带 Z 的 G10 重置 TL0 参考） / dialect behaviour declarations; undeclared reads unknown, never assumed |
| `gantry_profile` | `points_z_width`、`axis_centre_x`、`east_warn_line_x`（策略输入） / profile points, centre axis, the east warning line (a policy input) |
| `gantry_station` | `axis_south_of_beam_face`、`beam_band_depth` / station geometry for the spindle-box determination |
| `spindle_box` | `x`、`y`、`height`：主轴总成足迹与高度 / the spindle assembly footprint and height |
| `stickout` | `collar_tail_mm`、`estimate_tolerance_mm`：公式层常数与容差带 / the formula tier's tail constant and tolerance band |
| `runlog_audit` | `tl0_drift_warn_mm`(0.05)、`box_margin_mm`(0)：审计阈值 / audit thresholds |
| `tl0_anchor` | `{tool_number, tl0, stickout_mm}` 或 `null` / the TL0 anchor, or `null` |

**禁区是派生的**：`setter` 节只存原始量，避让区 = `centre ± zone_half_size`，加载时算出。旧文件若还带 `zone_rect`，加载时与派生值核对：不一致直接报错拒绝加载 （fail closed），一致以派生值为准；只有 `centre` / `zone_half_size` 缺失时才以 `zone_rect` 兜底。

**数值校验（v0.5.2 起）**：所有能左右结论的数值—— 登记册各节、总长补充文件的 `oal_mm`、CLI 浮点参数（`--stock- thickness`/`--skin`/`--margin`/`--gantry-margin`、障碍物与坯料多边形）、表头 `STOCK` 尺寸—— 过同一道有限/范围门： NaN/Infinity（含 JSON 字面量与 `1e999` 溢出）、负的余量/ 容差/上限、倒置的区间（可达盒、障碍物足迹、setter 区）、未按 z 严格递增排序的 `points_z_width`，都是点名参数的加载错误（CLI 退出码 2），绝不静默流入检查——NaN 坯厚曾让深切程序静默 PASS。 坐标类数值（框架偏移、坯料边、摆放、障碍物坐标）只要求有限，负坐标合法。 `oal_mm` 与坯厚须 > 0；上限须 > 0；余量/容差须 ≥ 0。 哨兵量级（>= 1,000,000）占位数值同样拒绝加载并点名路径。

**Zones are derived**: the `setter` section stores raw values only; the avoidance zone is `centre ± zone_half_size`, computed at load. A legacy `zone_rect` is validated against the derived zone at load — a mismatch is a load error (fail closed), a match is accepted with the derived value winning — and serves as a fallback only when `centre` or `zone_half_size` is missing.

**Numeric validation (v0.5.2)**: every value that can move a verdict -- registry sections, the supplement's `oal_mm`, CLI float arguments (`--stock-thickness` / `--skin` / `--margin` / `--gantry-margin`, obstacles, the blank polygon), header `STOCK` dimensions -- passes one finite/range gate: NaN/Infinity (JSON literals and `1e999` overflow included), negative margins/tolerances/caps, inverted intervals (reachable box, obstacle footprint, setter zone), and `points_z_width` not sorted by strictly increasing z are load errors naming the parameter (CLI exit 2), never silently fed to the checks -- a NaN stock thickness once read a deep cut as a silent PASS. Coordinate-like values (frame offsets, blank edges, placement, obstacle coordinates) need only be finite; negative coordinates are legitimate. `oal_mm` and stock thickness must be > 0; caps > 0; margins/tolerances >= 0. Sentinel-magnitude placeholder values (>= 1,000,000) are likewise refused at load naming their path.

## 旧版单文件配置 / Legacy single-file configs

插件之前的单文件登记册（`machine.example.json` 式）按路径显式引用时**照旧加载**，行为不变、没有插件链：

```bash
nccheck job.nc --machine path/to/my-registry.json
```

迁移到插件：把文件按节拆成"机型共有"与"本机实测"两份—— 共有部分进 `config/models/<机型>.json`（补身份块），实测部分进 units 文件（写身份 + `extends` + 实测节），解析结果应与旧文件逐字段一致后再切换默认解析。

Pre-plugin single-file registries (the `machine.example.json` form) still load **exactly as before** when referenced by path, with no plugin chain:

To migrate: split the file by section into "shared by the model" and "measured on this unit" — the shared part becomes `config/models/<model>.json` (add the identity block), the measured part a units file (identity + `extends` + measured sections). Switch the default resolution over only once the resolved result matches the old file field for field.
