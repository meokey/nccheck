# nccheck — 开切前检查器 / Pre-flight checker for Makera Z1 / Z1 Pro

在按下运行键之前，把 Makera Studio 导出的 `.nc` 程序（或 Studio 工程
文件 `.mks`）对照**你自己这台机器的实测几何**核一遍：刀心可达盒、
对刀仪禁区、龙门剖面、北墙、主轴总成扫掠、Z 地板、刀具库数据、
转速/进给上限。输出带行号的 PASS / WARN / FAIL 报告与退出码。
它垫在人工预检之前，不替代人工确认，更不替代 Studio 自带的模拟——
Studio 按它自己的机型模型核，nccheck 按**你登记的这台实机**核。

Before you press run, nccheck verifies a Makera Studio export
(`.nc`, or a Studio project file `.mks`) against **your own
machine's measured geometry**: the tool-centre reachable box, the
tool-setter forbidden zone, the gantry profile, the north wall,
the spindle-assembly sweep, the Z floor, tool-library data, and
spindle/feed caps. It prints a PASS / WARN / FAIL report with line
numbers and a scriptable exit code. It sits in front of — never
instead of — the human pre-flight check, and it does not replace
Studio's own simulation: Studio checks against its model of the
machine; nccheck checks against the machine you registered.

> **与 Makera 官方无关 / Not an official Makera product.**
> 本项目是独立的社区工具，与 Makera 公司无隶属、背书或合作关系。
> "Makera"、"Z1"、"Z1 Pro"、"Makera Studio" 是其权利方的商标，
> 此处仅用于说明兼容对象。
> This is an independent community tool. It is not affiliated
> with, endorsed by, or sponsored by Makera. "Makera", "Z1",
> "Z1 Pro" and "Makera Studio" are trademarks of their
> respective owners, used here only to describe compatibility.

**许可 / Licence**：PolyForm Noncommercial 1.0.0（全文见仓库根目录
`LICENSE`）。个人与非商业使用免费；**商业使用须事先取得作者的书面
许可**。商用授权联系：appcarecentral@gmail.com。
Licensed under the PolyForm Noncommercial License 1.0.0 (see
`LICENSE` in the repository root). Personal and other
noncommercial use is free; **commercial use requires the
author's prior written permission**. Commercial licensing
contact: appcarecentral@gmail.com.

## 文档 / Documentation

| 文档 / Document | 内容 / What it covers |
|---|---|
| [使用指南 docs/guide.md](docs/guide.md) | 任务式 walkthrough：第一次检查、逐行读报告、.mks 与摆放、查别人的文件、脚本化 / Task-oriented walkthroughs |
| [覆盖范围 docs/coverage.md](docs/coverage.md) | 每个 G/M 码 modeled / known-skip / unknown-WARN 三态、每机型 unknown 数据、PASS 的含义边界 / Every G/M code in three states, per-machine unknown data, what PASS does and does not mean |
| [检查与结论参考 docs/checks.md](docs/checks.md) | 每项检查的触发条件、严重度与处置；伸出长出处层级表 / Every check: what fires it, severity, what to do; the stickout tier table |
| [配置（插件） docs/configuration.md](docs/configuration.md) | 机型/单机插件、选择规则、继承与绑定、实测数据从哪来 / Plugin configs: selection, inheritance, where measured numbers come from |
| [运行日志审计 docs/runlog-audit.md](docs/runlog-audit.md) | `nccheck audit`：TL0 提取、漂移哨兵、K 锚点、盒证伪 / The runlog audit in depth |
| [文件格式 docs/formats.md](docs/formats.md) | `;@MKR|` 表头、.mks 容器与覆盖限度 / The NC header, the .mks container, coverage limits |
| [常见问题 docs/faq.md](docs/faq.md) | 常见问题 / Frequently asked questions |
| [故障排查 docs/troubleshooting.md](docs/troubleshooting.md) | 按症状查：全 SKIP、插件报错、身份 WARN…… / Symptom-first troubleshooting |
| [更新日志 CHANGELOG.md](CHANGELOG.md) | 各版本的用户可见变化 / User-visible changes per release |

## 检查项 / What it checks

.nc 流程跑下列检查（每项链接到参考条目）；.mks 流程另加
`project-data`、`stock-bounds` 与跨工序的 `tool-consistency`，
审计流程有自己的结论集（见 runlog-audit 文档）。

The NC flow runs these checks (each links to its reference
entry); the project flow adds `project-data`, `stock-bounds` and
the cross-operation `tool-consistency`; the audit has its own
finding set (see the runlog-audit doc).

| 检查 / Check | 一句话 / In one line |
|---|---|
| [machine-identity](docs/checks.md#machine-identity) | 文件自报的机型与参数所属机器是否一致 / The file's declared machine vs the machine the parameters belong to |
| [travel-box](docs/checks.md#travel-box) | 刀心不得出可达盒；刀盘外伸只警告 / Tool centre inside the reachable box; disc overhang only warns |
| [setter-zone](docs/checks.md#setter-zone) | 刀刃三维扫掠不得碰对刀仪柱体与避让区 / The blade's 3D sweep vs the tool-setter column and avoidance zone |
| [z-floor](docs/checks.md#z-floor) | 最深切削不得捅穿坯料（留皮） / The deepest cut must not plunge through the stock |
| [tool-data](docs/checks.md#tool-data) | 表头刀号/刀名/刀径与刀具库交叉核对 / Header tool data cross-checked against the tool library |
| [modal](docs/checks.md#modal) | 单位须为 mm；下刀/探针 F 扫描；转速/进给按数据层级核上限；非旋转附件转动 FAIL、无刀具声明 WARN、激光模式状态 / Millimetre units; plunge/probe feed scan; tiered spindle/feed caps; rotating non-rotating attachment FAILs, no tool declaration WARNs, laser-mode state |
| [north-overhang](docs/checks.md#north-overhang) | 坯料北缘悬出不得超过北墙限 / Blank north overhang vs the north-wall limit |
| [gantry-fit](docs/checks.md#gantry-fit) | 声明障碍物须装进龙门剖面 / Declared obstacles must fit the gantry profile |
| [zone-overlap](docs/checks.md#zone-overlap) | 本单障碍物不得摆进机器级禁区 / Per-job obstacles must not sit inside machine forbidden zones |
| [spindle-box](docs/checks.md#spindle-box) | 主轴总成扫掠盒不得碰对刀仪区与龙门 / The spindle assembly's swept box vs the setter zone and gantry |

## 快速开始 / Quick start

需要 Python ≥ 3.10；运行时只用标准库，无第三方依赖。

Requires Python ≥ 3.10; runtime dependencies: none (standard
library only).

```bash
git clone <this repository> && cd nccheck
pip install .

# 检查一个 NC 程序 / check an NC program
nccheck job.nc

# 检查一个 Studio 工程（给出坯料在底板上的摆放才跑板架系检查）
# check a Studio project (plate-frame checks need the placement)
nccheck project.mks --place-x 0 --place-y 0

# 审计一份汇编运行日志 / audit a compiled run log
nccheck audit runlog.md

# 按厂商列出支持的机型与厂商网址 / list supported models by vendor
nccheck --list-supported
```

缺省机器按「文件自报机型 → 唯一单机插件 → 出厂兜底」解析；
`--machine <插件 id 或路径>` 可显式指定。仓库自带的
`example-z1` 机型插件是**虚构示例、数值为占位**——真实检查前
必须换成你自己机器的数据（见配置文档）。

With no selection, the machine resolves as: the file's declared
machine → the single unit plugin → shipped fallbacks.
`--machine <plugin id or path>` pins one explicitly. The shipped
`example-z1` model plugin is a **fictional example with
placeholder values** — real checks need your own machine's data
(see the configuration doc).

一份真实报告（示例配置、节选；完整逐行讲解见使用指南）——
转速超限被 `modal` 判 WARN（规格分叉，不是碰撞）：

A real report (example config, trimmed; the guide walks through
a full report line by line) — an over-cap spindle is a `modal`
WARN (a specification divergence, not a collision):

```text
nccheck: bad_modal_rpm.nc
  machine registry : EXAMPLE desktop CNC (placeholder values) (machine.example.json)
  machine identity : Example Z1 (parameters: example placeholders)
  tool/material db : NOT FOUND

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

verdict: PASS
```

## 结论与退出码 / Verdicts and exit codes

| 状态 / Status | 含义 / Meaning |
|---|---|
| PASS | 该项核过且无问题 / Checked, nothing found |
| WARN | 估算级数据、部分覆盖或需人裁定的出入；不单独构成 FAIL / Estimate-grade data, partial coverage, or a discrepancy a human must judge |
| FAIL | 刀刃/主轴盒进入禁区几何，或身份/数据硬矛盾 / Blade or spindle box in forbidden geometry, or a hard identity/data contradiction |
| SKIP | 输入不足、本项未跑；报告里永远写明原因，绝不静默 / Inputs missing; the check did not run, and the report always says why |

| 退出码 / Exit | 含义 / Meaning |
|---|---|
| 0 | 无 FAIL（WARN/SKIP 不影响退出码） / No FAIL (WARN/SKIP do not affect it) |
| 1 | 至少一项 FAIL / At least one FAIL |
| 2 | 输入或配置错误（文件读不了、插件校验失败、场景版本不支持等） / Input or configuration error |

## 配置速览 / Configuration in five sentences

1. 引擎里没有任何机器数值；全部参数在 JSON 配置（插件）里。
   No machine numbers live in the engine; all parameters are in
   JSON plugin configs.
2. **机型插件**（`config/models/`）装一个机型的厂商公布值；
   **单机插件**（`config/units/`）装你这一台的实测覆盖值。
   A **model plugin** carries one model's published values; a
   **unit plugin** carries your one machine's measured overrides.
3. 单机插件必须声明机型（品牌+型号）；公共集里没有该机型也
   可以——自带完整参数即独立加载。
   A unit plugin must declare its model (brand + model); if no
   public plugin for that model exists, a complete unit plugin
   simply loads standalone.
4. 报告头永远打印参数所属的机器身份与所用插件链。
   The report header always prints the machine identity the
   parameters belong to and the plugin chain used.
5. 细则、选择顺序与三个完整例子见
   [配置文档](docs/configuration.md)。
   Details, selection order and three worked examples:
   [configuration doc](docs/configuration.md).

## 支持的机型 / Supported models

出厂真实机型层如下（`nccheck --list-supported` 同一份列表；
由插件 metadata 生成，勿手改标记区内内容）。

The shipped real model layers are listed below (the same list
`nccheck --list-supported` prints; generated from plugin
metadata -- do not hand-edit inside the markers).

<!-- BEGIN GENERATED supported-models -->
- **Makera** — <https://www.makera.com/>
  - Makera Z1 Pro (`--machine makera-z1pro`)
- **NestWorks** — <https://shop.nestworks.ai/>
  - NestWorks C500 (`--machine nestworks-c500`)
- **ToolDance** — <https://tooldance.ai/>
  - ToolDance X1 (`--machine tooldance-x1`)

> Vendor links are listed with thanks for the published data this checker relies on; listing is not an endorsement by, or a partnership with, any vendor. 厂商链接是为致谢其公布数据而列；列出不等于厂商背书，也不构成合作关系。
<!-- END GENERATED supported-models -->

## 查不了什么 / What nccheck cannot check

- **切削动力学**：抓刀、过载、颤振算不出来。这一类是
  **原理上永不可查**：切削力取决于材料、刀刃状态与机床刚
  性等文件之外的实时因素，不是「还没做」，是任何版本都
  做不了（分类口径见 [FAQ 的能力边界一节](docs/faq.md)）。
  Cutting dynamics — grabs, overloads, chatter — are not
  computable from a file. This class is **impossible in
  principle**: cutting forces depend on live factors outside
  the file (material, edge condition, machine rigidity), so
  it is not "not yet" — no version can do it (see the
  boundary section of the [FAQ](docs/faq.md)).
- **未登记的异物**：立在板上的销、忘在工件旁的工具，程序看
  不见；龙门核对只认你 `--obstacle` 声明过的障碍物与坯料。
  Unregistered objects on the plate are invisible to it;
  obstacles count only when declared with `--obstacle`.
- **`.mks` 的覆盖限度**：工程里只存切削与近表面运动，没有
  安全高度快移、也没有快移/进给之分——`.mks` 检查是工程
  阶段检查，**导出的 NC 才是开切前的最终依据**。
  A `.mks` stores cutting and near-surface motion only — no
  safe-height rapids, no rapid/feed distinction — so a project
  check is a project-stage check; **the exported NC remains the
  final truth before a cut**.
- **寄存器与实装刀是否一致**：文件里写哪把刀、主轴上实际装
  哪把，程序核不了。
  Whether the tool named in the file is the tool actually in
  the spindle is a human check.
- **主轴盒的未核区域**：龙门剖面数据以上的盒体部分、盒体与
  机壳的侧向间隙不在核对范围（报告会 INFO 注明）。这一类
  是**数据覆盖问题（尚未）**，与上面的原理性限制不同：
  原理上可查——把剖面数据测全、登记进机器配置即可覆盖，
  不需要改检查原理。
  The spindle box above the measured profile, and its side
  clearance to the housing, are not checked (the report says so
  in an INFO line). This class is a **data-coverage gap (not
  yet)**, unlike the principled limits above: it is checkable
  in principle — measure the full profile and register it in
  the machine configuration, and the region is covered; no
  change to the checking principle is needed.
- 完整清单见使用指南与检查参考。
  The full list is in the guide and the checks reference.

## 语言 / Language

用户可见输出可切换英文/简体中文：`--lang en|zh`，或环境变量
`NCCHECK_LANG`（优先级：`--lang` > 环境变量 > 英文）。JSON
报告的结构与字段名不随语言变，只有消息字符串本地化。

User-facing output is available in English and Simplified
Chinese: `--lang en|zh`, or the `NCCHECK_LANG` environment
variable (precedence: `--lang` > env > English). JSON report
structure and field names never change with locale; only the
message strings are localised.

## 报告误判 / Reporting a wrong verdict

如果一份报告与你在机器上的实测不符，请开 issue 并附上：触发
问题的输入文件、完整报告（文本或 `--format json`）、以及你的
实测依据。检查器是确定性的——同一文件 + 同一配置永远给出同
一结论，所以一份可复现的反例就是最好的 bug 报告。注意：本项
目的本地测试语料从不对外分发；你提交的文件如何处理以 issue
里的约定为准。

If a report disagrees with what you measured at your machine,
open an issue with the input file, the full report (text or
`--format json`), and your measurement. The checker is
deterministic — same file + same config, same verdict, every
time — so a reproducible counterexample is the best possible
bug report.
