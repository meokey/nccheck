# 故障排查 / Troubleshooting

按症状标题组织：先找到你屏幕上那句话，再看原因与处置。
报错原文均来自真实运行输出（路径已缩写）。

Organised by symptom: find the line on your screen first,
then read the cause and the fix. Quoted error texts are from
real runs (paths trimmed).

- [我的报告全是 SKIP](#我的报告全是-skip--my-report-is-all-skip)
- [我得到 machine-identity WARN](#我得到-machine-identity-warn--i-get-a-machine-identity-warn)
- [下载的文件每个都 tool-data FAIL](#下载的文件每个都-tool-data-fail--tool-data-fails-on-every-downloaded-file)
- [tool-data 一直 WARN「未核实」](#tool-data-一直-warn未核实--tool-data-keeps-warning-unverified)
- [插件加载失败（fail closed 系列）](#插件加载失败fail-closed-系列--plugin-fails-to-load-the-fail-closed-family)
- [ambiguous machine selection](#ambiguous-machine-selection)
- [找不到具名插件](#找不到具名插件--no-machine-plugin-or-config-file-named)
- [unsupported scene version](#unsupported-scene-version)
- [退出码 2 是什么意思](#退出码-2-是什么意思--what-exit-code-2-means)
- [审计说我的 G54 动了](#审计说我的-g54-动了--the-audit-says-my-g54-moved)
- [spindle-box 总是 WARN「未核实/估算」](#spindle-box-总是-warn未核实估算--spindle-box-keeps-warning-unverified--estimate)
- [zone_rect 不一致被拒](#zone_rect-不一致被拒--setter-zone_rect-is-inconsistent)

## 我的报告全是 SKIP / My report is all SKIP

**症状 / Symptom.** 几乎每项都是 `[SKIP]`，INFO 写着
`stock placement on the plate was not provided
(--place-x/--place-y); plate-frame checks cannot run for
project files`，或 NC 报告里写 `no blank placement given` /
`no declared obstacles`。

Almost every check is `[SKIP]`, with INFO lines like the
above, or `no blank placement given` / `no declared
obstacles` in an NC report.

**原因 / Cause.** SKIP 永远意味着缺输入，不是出错：.mks
没给摆放（`--place-x/--place-y`）时板架系检查无法跑；NC
没给坯料摆放（`--blank-north` 等）时北悬/龙门无从判；没
声明障碍物时 gantry-fit 与 zone-overlap 无对象可判。

SKIP always means a missing input, never an error: without
a placement (`--place-x/--place-y`) a project's plate-frame
checks cannot run; without a blank placement (`--blank-north`
etc.) an NC file's north/gantry checks have nothing to
judge; without declared obstacles, gantry-fit and
zone-overlap have no objects.

**处置 / Fix.** 按 INFO 里点名的参数补上输入重跑。注意摆
放必须成对给（只给 `--place-x` 是退出码 2 的参数错误）；
翻面装夹（非首个装夹面）的板架系检查永远 SKIP，这是设
计：翻面后位置取决于你的工装，检查器不猜。

Supply the inputs the INFO lines name and re-run. Placement
must be given as a pair (only `--place-x` is an exit-2
argument error). Plate-frame checks for flipped (non-first)
setups SKIP by design: post-flip position depends on your
fixture, and the checker does not guess.

## 我得到 machine-identity WARN / I get a machine-identity WARN

**症状 / Symptom.**

```text
[WARN] machine-identity: Machine identity vs registry parameters
       WARN: file declares machine 'Makera Z1', but the registry parameters belong to 'Example Z1' (mismatch: brand); these parameters may not describe the machine this file was made for
```

**原因 / Cause.** 文件自报的机型与当前登记册参数所属的机
器在品牌/型号上对不上——最常见的是你拿示例/别人的登记册
在核，或选错了 `--machine`。

The file's declared machine and the machine the current
registry's parameters belong to differ in brand or model —
most often you are checking against the example or someone
else's registry, or `--machine` selected the wrong one.

**处置 / Fix.** 选你这台机器的插件（`--machine <id>`），
或修正登记册的身份块。若 WARN 提的是变体未比（INFO：
`the registry parameters are for the 'Pro' variant, but this
file's format does not distinguish variants … so the variant
was not compared`），那不是不一致，是留痕：Studio 文件本
就分不出 Z1 与 Z1 Pro，忽略即可。

Select your machine's plugin (`--machine <id>`), or fix the
registry's identity block. If instead you see the INFO that a
variant 'was not compared', that is not a mismatch — it is a
trace: Studio files cannot distinguish a Z1 from a Z1 Pro,
so there is nothing to act on.

## 下载的文件每个都 tool-data FAIL / tool-data FAILs on every downloaded file

**症状 / Symptom.** 别人的文件在本机查，`tool-data` 逐刀
FAIL（名字不一致）；自己的文件则正常。

Other people's files FAIL `tool-data` tool after tool (name
mismatches) against your library, while your own files pass.

**原因 / Cause.** 检查器把文件头刀名与你的 Studio 库条目
按名核对。对方的命名（语言、习惯）与你的库不同，同刀异
名必然报不一致。这与一份真实下载文件里同时出现真超限并
不矛盾——例如：

The checker compares header tool names against your Studio
library entries by name. The author's naming (language,
habits) differs from your library's, so the same tool under
a different name always reports a mismatch. That can coexist
with a genuine exceedance in the same real downloaded file —
for example:

```text
[WARN] modal: Units, feed scan and spindle/feed caps
       WARN: spindle speed 12500 rpm exceeds the 12000 rpm cap (line 1)
```

**处置 / Fix.** 逐条分诊：刀号与刀径都对得上、只有名字
不同 → 命名差异，记录后放行该条；刀径也对不上 → 真问
题，别放行。其余检查（modal、z-floor、几何）照常逐项看，
不要因为 tool-data 吵就整份报告都不信，也不要整份放行。
详见 [faq.md](faq.md) 与指南「检查别人的文件」。

Triage per finding: number and diameter agree, only the
name differs → naming, note it and move on; the diameter
disagrees too → a real problem, do not wave it through. Keep
judging the other checks (modal, z-floor, geometry) on their
own merits — neither dismiss the whole report because
tool-data is noisy, nor pass the whole file. See
[faq.md](faq.md) and the guide's "checking someone else's
file".

## tool-data 一直 WARN「未核实」 / tool-data keeps warning 'unverified'

**症状 / Symptom.**

```text
[WARN] tool-data: Tool data vs library database
       WARN: T3: no tool database available; tool data unverified (using file header values)
```

或库找到了、但某支刀 `not found in the library database`
式的未核实 WARN。
Or, with a database found, a per-tool 'unverified' WARN for
tools absent from the library.

**原因 / Cause.** 找不到库数据库（发现顺序：`--db` →
Studio 标准位置 → 仓库内快照），或该刀不在库里。未核实
是降级，不是放行：其余检查改用文件头数值继续。

No database was found (discovery: `--db` → Studio's
standard location → an in-repo snapshot), or that tool is
not in the library. 'Unverified' is a degradation, not a
pass: the remaining checks proceed on header values.

**处置 / Fix.** 想让核对生效：用 `--db` 指向你的
`makera_library.db`，或把日期快照放进仓库。报告头
`tool/material db` 一行会写明实际用了哪个来源（或
`NOT FOUND`）。

To make the cross-check real, point `--db` at your
`makera_library.db`, or keep a dated snapshot in the
repository. The report header's `tool/material db` line
states which source was actually used (or `NOT FOUND`).

## 插件加载失败（fail closed 系列） / Plugin fails to load (the fail-closed family)

插件校验失败一律拒绝加载、退出码 2，报错点名文件与问题。
逐条对照：

Plugin validation failures always refuse to load (exit 2),
naming the file and the problem. Match yours:

**① 单机插件没写机型声明 / unit plugin missing its model declaration**

```text
nccheck: …/units/noidentity.json: unit plugin must declare brand and model in its 'machine' identity block (both are mandatory for a unit plugin)
```

处置：给单机插件的 `machine` 块补上 `brand` 与 `model`。
机型声明是强制项——没有它，这台机器的参数不知道属于哪
个机型。
Fix: add `brand` and `model` to the unit plugin's `machine`
block. The declaration is mandatory — without it, the unit's
parameters do not say which model they belong to.

**② extends 悬空 / dangling extends**

```text
nccheck: …/units/dangling.json: unit plugin extends model plugin 'no-such-model', which was not found in the models directories (…)
```

处置：把 `extends` 改成机型目录里真实存在的插件 id，或
删掉 `extends` 改走身份自动绑定（前提是机型插件存在且身
份一致）。
Fix: point `extends` at a model plugin id that exists in the
models directories, or remove `extends` to bind by declared
identity instead (which needs a matching model plugin to
exist).

**③ 独立加载但参数不全 / standalone but incomplete**

```text
nccheck: …/units/incomplete.json: unit plugin is incomplete and no model plugin base supplies the rest; missing required section(s): north_wall, setter, frames, limits
```

处置：两条路——补齐报错点名的节（单机独立加载要求
`reachable_box_plate`、`north_wall`、`setter`、`frames`、
`limits` 五节齐全），或让它继承一个机型插件（写对
`extends` / 声明一个有公开插件的机型）。
Fix: either supply the named sections (standalone loading
requires `reachable_box_plate`, `north_wall`, `setter`,
`frames`, `limits`), or give it a model plugin to inherit
from (a correct `extends`, or a declared model that has a
public plugin).

**④ 身份矛盾 / identity contradiction**

`extends` 指向的机型插件身份与单机声明的机型矛盾时同样
拒绝加载（报错会同时给出两边的机型名）。处置：让单机声
明与所继承的机型插件身份一致——多半是复制文件后忘了改身
份块。

An `extends` target whose identity contradicts the unit's
declared model is likewise refused (the error names both
models). Fix: make the unit's declaration agree with the
model plugin it extends — usually a copied file whose
identity block was never updated.

## ambiguous machine selection

**症状 / Symptom.**

```text
nccheck: ambiguous machine selection: the default selection matches multiple plugins: unit-a (…/units/unit-a.json), unit-b (…/units/unit-b.json); pass --machine <plugin-id or path> to choose
```

**原因 / Cause.** 缺省解析在某一步命中多个候选（最常见：
units 目录里有两台单机插件、又没给 `--machine`、文件也没
声明机型可供匹配）。检查器绝不静默替你选机器。

Default resolution hit several candidates at one step (most
often: two unit plugins in the units directory, no
`--machine`, and no declared machine in the file to match
against). The checker never picks a machine silently.

**处置 / Fix.** `--machine <插件 id 或路径>` 显式指定；
或把不用的单机插件移出 units 目录（`--units-dir` 指到只
含目标机器的目录）。

Pin one explicitly with `--machine <plugin id or path>`, or
move the unused unit plugin out of the units directory (or
point `--units-dir` at a directory holding only the target
machine).

## 找不到具名插件 / No machine plugin or config file named …

**症状 / Symptom.**

```text
nccheck: no machine plugin or config file named 'machine.example.json' (searched unit directories: …; models directory: …)
```

**原因 / Cause.** `--machine` 的参数既不是已存在的文件路
径，也不是任何搜索目录里的插件 id。最常见的是文件名写对
了但路径不对（裸文件名只在它恰好是插件 id 或当前目录文件
时才成立）。

The `--machine` value was neither an existing file path nor
a plugin id in any searched directory. Most often the file
name is right but the path is wrong (a bare file name works
only when it is a plugin id or a file in the current
directory).

**处置 / Fix.** 给完整路径（如
`--machine config/machine.example.json`），或用插件 id
（如 `--machine example-z1`）。

Give the full path (e.g. `--machine
config/machine.example.json`), or use a plugin id (e.g.
`--machine example-z1`).

## unsupported scene version

**症状 / Symptom.**

```text
nccheck: unsupported scene version 'scene_v2' (expected 'scene_v3'); refusing to guess at the format
```

退出码 2。同样形状的还有场景数据中途断裂
（`unexpected end of scene data at offset …`）与尾部多字
节（`the file does not match the scene_v3 grammar`）。
Exit 2. Same family: a scene that ends mid-structure
(`unexpected end of scene data at offset …`) and trailing
bytes (`the file does not match the scene_v3 grammar`).

**原因 / Cause.** 这份 `.mks` 的二进制场景不是检查器认识
的 `scene_v3` 文法——多半是 Studio 版本代差（更新或更旧
的导出格式），或文件本身已损坏。检查器对不认识的格式干
净报错、绝不猜——猜错几何比不查更危险。

The `.mks`'s binary scene is not the `scene_v3` grammar the
checker knows — usually a Studio version gap (a newer or
older export format), or a corrupted file. The checker
errors cleanly on an unknown format and never guesses:
guessed geometry is more dangerous than no check.

**处置 / Fix.** 从该工程**导出 NC 程序**，改查 `.nc`（导
出 NC 永远是最终依据）；并在 issue 里注明 Studio 版本与
这份 `.mks`，供格式跟进。文件损坏的怀疑成立时，先在
Studio 里重新保存工程再试。

**Export the NC program** from the project and check the
`.nc` instead (the exported NC is the final truth anyway);
note your Studio version and the `.mks` in an issue so the
format can be followed up. If corruption is plausible,
re-save the project in Studio first and retry.

## 退出码 2 是什么意思 / What exit code 2 means

退出码 2 = 输入或配置错误，还没开始判就停了。与 FAIL
（退出码 1，已经判完、结论有问题）严格区分。常见来源：
输入文件不可读；`.mks` 场景版本不支持（见上条）；插件
校验失败（见 fail closed 系列）；选择多义；`--place-x` 与
`--place-y` 只给了一个；对 `.nc` 文件误用 `--place-*`
（摆放参数只属于工程流程）。报错文本都会点名具体原因，
照着改即可。

Exit 2 = an input or configuration error; the run stopped
before judging anything — strictly different from FAIL
(exit 1: the run completed and the verdict found problems).
Common sources: an unreadable input file; an unsupported
`.mks` scene version (above); a plugin validation failure
(the fail-closed family); an ambiguous selection;
`--place-x` without `--place-y`; or `--place-*` used on an
`.nc` file (placement belongs to the project flow). The
error text names the specific cause — fix what it names.

## 审计说我的 G54 动了 / The audit says my G54 moved

**症状 / Symptom.**

```text
[FAIL] g54-mismatch: logged G54 X/Y (-200.5, -200) differs from the registry G54 (-200, -200); the registry may be stale - re-measure before trusting any check result (line 6)
```

**原因 / Cause.** 日志里记录的 G54 与登记册的 G54 绑定对
不上（容差 0.01 之外）。可能：机器重设过原点、G54 在某次
会话里被改过而登记册没跟上，或日志汇编时抄错。

A G54 recorded in the log disagrees with the registry's G54
binding (beyond the 0.01 tolerance). Either the machine's
origin was re-set, a session changed the G54 without the
registry following, or the log was compiled with a copying
error.

**处置 / Fix.** 在机器上重新读一次当前 G54（归零后 `$#`），
与日志、登记册三方对：机器现状为准——现状与日志符、与登
记册不符 → 更新登记册 `frames`；现状与登记册符 → 是日志
那一单的 G54 被动过（或汇编抄错），该单的其余审计证据按
此打折。在查清之前，所有依赖 G54 折算的检查结论都应视
为待定。

Re-read the current G54 at the machine (home, then `$#`)
and compare all three: the machine's present state governs.
Present state matches the log but not the registry → update
the registry's `frames`. Present state matches the registry
→ that session's G54 was changed (or the log mis-copied it),
and that session's other audit evidence is discounted
accordingly. Until resolved, treat every G54-dependent
verdict as provisional.

## spindle-box 总是 WARN「未核实/估算」 / spindle-box keeps warning 'unverified' / 'estimate'

**症状 / Symptom.** `spindle-box` 对某些刀总给 WARN：没
有伸出长记录（未核实），或只有公式估算且结论落在容差带
内。

`spindle-box` keeps WARNing for some tools: no stickout
recorded (unverified), or only a formula estimate whose
verdict lands inside the tolerance band.

**原因 / Cause.** 主轴盒底面 = 刀尖 + 伸出长；这支刀的伸
出长没有实测记录（库 `cutterStickoutLength`、NC 表头
`sticklength`、工程 `stickoutLength` 三处皆无），只能走
公式估算层（总长 − 套环尾长）或刃长下界层——两层都给不
了带外的确定结论时就 WARN。这是数据缺口，不是检查器故
障；它永远不会在估算层静默放行或硬 FAIL。

The box bottom is the tip plus the stickout; this tool has
no recorded stickout in any of the three recorded sources
(library `cutterStickoutLength`, NC header `sticklength`,
project `stickoutLength`), so only the formula-estimate tier
(overall length − collar tail) or the flute lower-bound tier
applies — and neither can give a beyond-the-band verdict, so
it WARNs. This is a data gap, not a checker fault; the
estimate tier never silently passes and never hard-fails.

**处置 / Fix.** 给这支刀补一个实测伸出长：量装夹状态下
的刀尖→筒夹下缘，录进 Studio 库（或让导出表头/工程带
上），判定立即升为精确层。公式层长期可用但想收窄容差来
源时，做一次单点校准把差值折进登记册的
`collar_tail_mm`。层级口径见
[checks.md](checks.md#伸出长出处层级--stickout-source-tiers)。

Record a measured stickout for the tool — caliper the
mounted tool's tip → collet lower edge and store it in the
Studio library (or have the export header / project carry
it) — and the verdict becomes exact-tier. To narrow the
formula tier's uncertainty source instead, do the one-tool
calibration and fold the delta into the registry's
`collar_tail_mm`. Tier rules:
[checks.md](checks.md#伸出长出处层级--stickout-source-tiers).

## zone_rect 不一致被拒 / Setter zone_rect is inconsistent

**症状 / Symptom.** 旧登记册加载时报错，形如
`setter zone_rect (…) is inconsistent with the zone derived
from centre (…) ± zone_half_size …: remove zone_rect or
correct it`，退出码 2。

Loading a legacy registry errors with a message of that
shape; exit 2.

**原因 / Cause.** 禁区是派生的、不是存的：文件里同时存了
原始量（`centre`、`zone_half_size`）与一份旧的
`zone_rect`，而两者对不上（超出 0.1 mm 取整容差）——两份
"事实"打架时加载器拒绝猜哪份对。

Zones are derived, never stored: the file carries both the
raw inputs (`centre`, `zone_half_size`) and a legacy
`zone_rect`, and they disagree (beyond the 0.1 mm rounding
tolerance) — when two "facts" fight, the loader refuses to
guess which is right.

**处置 / Fix.** 删掉 `zone_rect`（派生值自动生效）；只有
在你确信原始量错了时，才改 `centre` / `zone_half_size`
去迁就矩形——顺序别反：原始量是事实，矩形只是旧账。

Delete `zone_rect` (the derived zone takes effect
automatically). Only if you are sure the raw inputs are
wrong should you edit `centre` / `zone_half_size` to match
the rectangle — keep the order straight: the raw values are
the facts; the rectangle is an old ledger entry.
