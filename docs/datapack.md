# 私用数据包 / Private data pack

数据包是你自己的切削数据层：一个 JSON 文件，装你自己的材料常数、降额系数、机器声明与 presets，切削参数检查拿它当判定参考带。它只存在你的机器上，检查器不会上传它；没有数据包时检查行为与以前完全一致（未声明即明说跳过）。

A data pack is your own cutting-data layer: one JSON file holding your material constants, derating coefficients, machine declarations and presets, which the cutting-parameter checks judge against as a reference band. It stays on your machine; the checker never uploads it. With no pack, behaviour is exactly as before (undeclared inputs skip loudly).

## 怎么用 / How to use it

1. 复制模板 `config/datapack.template.json` 为 `config/datapack.private.json`（或任意路径，用 `--datapack PATH` 指定；`--datapack none` 关闭自动加载）。
2. 把模板里的示例值换成你自己的：实测值、CAM preset、或你信任的参考值，并在 `provenance` 里记出处、`source_tier` 里标层级。不用的 section 直接删—— 缺数据只会让对应判定明说跳过，绝不猜测。
3. 检查时声明材料（`--material` 或文件头材料名）与刃数 （`--flutes`）。`--chipload` 等命令行声明永远优先于数据包值。
4. 数据包写错（JSON 损坏、未知字段、非有限或明显越界的数）会大声报错并指出文件与字段、退出码 2—— 打错的常数静默关掉一项检查，比没有数据包更糟。

隐私说明：数据包是你的私有数据。默认文件名带 `.private.` 后缀；分享检查器或报告时不要附带它。判定文案只引用材料名、层级与算式，不回显整表常数（功率估算会写出所用 kc 与 MRR，以便你验算）。

1. Copy the template `config/datapack.template.json` to `config/datapack.private.json` (or any path, passed with `--datapack PATH`; `--datapack none` disables discovery).
2. Replace the illustrative values with your own: measurements, CAM presets, or references you trust, recording the source in `provenance` and its tier in `source_tier`. Delete sections you do not use -- missing data only makes that judgement skip loudly, never guess.
3. Declare the material (`--material` or the file header) and flute count (`--flutes`) when checking. Command-line declarations such as `--chipload` always override pack values.
4. A malformed pack (broken JSON, unknown field, non-finite or implausible number) fails loudly naming file and field, exit code 2 -- a typo'd constant silently disabling a check is worse than no pack.

Privacy: the pack is your private data. The default filename carries a `.private.` suffix; do not attach it when sharing the checker or a report. Findings cite the material name, tier and formula, not your whole table (the power estimate states the kc and MRR used, so you can verify the arithmetic).

## 每个 section 与参数 / Sections and parameters

### machine（机器声明）

- `spindle_power_w`：主轴额定功率，单位 W。 启用功率估算的上限判定：估算切削功率超过它时 WARN。 典型量级：桌面机约 100–500 W（示例值仅示意）。 从机器铭牌/厂商公布规格填。
- `source_tier` / `provenance`：出处层级与来源注记（见下）。

- Rated spindle power in watts. Enables the power-estimate ceiling: estimated cutting power over it warns. Desktop machines are typically a few hundred watts (example is illustrative). Fill from the nameplate or published spec.
- Source tier and provenance note (below).

### materials（材料表）

每个条目一种你实际切的材料，键名自取。`aliases` 是别名表： `--material` 或文件头材料名按别名匹配（大小写/标点不敏感，最长别名胜出，所以「Aluminum 6061-T6」会命中 6061 条目而不是泛铝条目）；匹配不到就明说跳过，不近似替代。

- `kc_j_mm3`：比切削能，单位 J/mm³—— 切掉每立方毫米材料需要的能量。 功率估算 = kc × 材料去除率 MRR。 量级参考 （通用常识量级，非任何数据库数值）：木材约 0.01–0.1、塑料约 0.1、铝约 0.5–1、钢约 1.5–3。 影响：功率估算 WARN/INFO。
- `kp_hp_per_in3_min`：kc 的英制孪生值（hp per in³/min）， kc ≈ 2.73 × kp。 只作记录，判定用 kc。
- `hardness_hb`：布氏硬度 HB。 只作记录，当前无判定使用。
- `sfm_hss_baseline`：HSS 口径基准线速度（SFM）。 只作记录—— 桌面机通常转速上限先到，线速度层不作判定。
- `ipt_ref_mm`：参考 chipload fz，单位 mm/齿，在 `chipload_curve.ref_diameter_mm` 刀径处的值；其他刀径按曲线形状缩放。 影响：下扎/斜插参考、fz sanity 带。 量级：小刀 fz 常在 0.01–0.05 mm/齿。
- `fz_pct_diameter`：另一锚点形式：fz 占刀径的百分比 （小刀常约 0.5%）。 无曲线/ipt 时用它算参考 fz。
- `source_tier`：出处层级，判定文案会点名，参考带不冒充厂商数据。 取值建议：`user-measured`（自测）、 `user-declared`（自声明）、`vendor-published`（厂商公布）、`third-party-reference`（第三方参考）。
- `provenance`：自由文本出处注记—— 从哪来、何时、什么口径。 将来你质疑一个数时，这是唯一的线索。

One entry per material you actually cut; the key is your name for it. `aliases` are the spellings matched against `--material` or the header material name (case/punctuation insensitive, longest alias wins, so "Aluminum 6061-T6" finds the 6061 entry, not a generic aluminium one); no match skips loudly, never approximated.

- Specific cutting energy, J/mm3 -- energy to remove one cubic millimetre. Power estimate = kc x MRR. Order of magnitude (general knowledge, not any database): wood ~0.01-0.1, plastics ~0.1, aluminium ~0.5-1, steel ~1.5-3. Affects the power estimate.
- The imperial twin of kc (kc is about 2.73 x kp); recorded, judgements use kc.
- Brinell hardness; recorded only, no judgement uses it yet.
- Baseline surface speed on the HSS scale; recorded only -- on desktop machines the rpm cap binds first.
- Reference chipload fz in mm/tooth at the curve's reference diameter; scaled to other diameters by the curve shape. Drives the plunge/ramp reference and the fz sanity band. Small tools are often 0.01-0.05 mm/tooth.
- Alternative anchor: fz as a percentage of tool diameter (small tools often near 0.5%). Used when no curve/ipt pair exists.
- Source tier, named in findings so a reference band never masquerades as vendor data. Suggested values: `user-measured`, `user-declared`, `vendor-published`, `third-party-reference`.
- Free-text source note: where from, when, under what conditions. When you later doubt a number, this is the only trail.

### chipload_curve（chipload 随刀径曲线）

- `ref_diameter_mm`：各材料 `ipt_ref_mm` 的标定刀径。
- `points_mm`：`[刀径 mm, chipload mm]` 锚点，升序，线性插值，端点外钳制。 形状通常是小刀 fz ≈ 刀径的 0.5%、大刀渐饱和。 只决定缩放形状，绝对值由材料 ipt 定。

- The diameter at which each material's `ipt_ref_mm` is stated.
- `[diameter_mm, chipload_mm]` anchors, ascending, linearly interpolated, clamped at the ends. The usual shape is fz about 0.5% of diameter for small tools, saturating for large ones. Shape only; the material ipt sets the level.

### derating（降额系数）

- `ramp_bands_deg_factor`：斜插降额带 `[最大角度°, 进给因子]`。 斜插进给超过降额参考 1.25 倍 WARN。 模板值是常见参考带，可按你的机器调。
- `slot_factor`：满宽开槽相对侧铣的 chipload/线速度因子。 只作记录。
- `section_budget.side_doc_x_d` / `side_woc_x_d` / `slot_doc_x_d`：理想切削截面，刀径倍数（侧铣深 × 宽、开槽深）。 实际每层深度 ap × 啮合 ae 超过理想截面 1.5 倍 WARN，建议保 chipload、降 DOC—— 截面超预算以扭矩偿还。
- `stickout_warn_ratio`：伸出/刀径比阈值。 文件头声明的伸出超过它 WARN：长伸出易挠曲，保 chipload 先降 DOC。
- `plunge_surface_speed_pct`：下扎线速度建议带（%），只作记录；下扎判定用 chipload × 转速参考，超过 1.5 倍 WARN。

- Ramp-entry derating bands `[max angle deg, feed factor]`; ramp feed over 1.25x the derated reference warns. Template values are a common reference band; tune to your machine.
- Full-width slotting factor vs side milling; recorded only.
- Ideal cutting section as multiples of tool diameter (side depth x width, slot depth). Actual per-pass depth ap x engagement ae over 1.5x the ideal section warns, advising keep chipload and reduce DOC -- over-budget section is repaid in torque.
- Stickout/diameter threshold; header-declared stickout over it warns: long stickout flexes, keep chipload and reduce DOC first.
- Plunge surface-speed guidance band, recorded only; the plunge judgement uses chipload x rpm, warning over 1.5x.

### presets（预设记录）

自由格式的命名值：你的 CAM preset chipload、常用找平进给等。 当前无判定读取 presets—— 它是数据包里的笔记本页，将来判定要引用时先有出处。

Free-form named values: your CAM preset chiploads, a favourite surfacing feed, and so on. No judgement reads presets yet; it is the notebook page inside the pack, so values have provenance before any check uses them.

## 判定一览 / What it unlocks

声明材料（且需要时刃数）后，数据包启用以下判定，全部 WARN 封顶、文案点名参考带与层级：

- 下扎/斜插参考 chipload 按材料+刀径查表（`--chipload` 声明仍优先）。
- fz sanity 带：编程 fz（进给中位数 / 转速 / 刃数）对照查表参考，超出 0.5–2 倍 WARN—— 过高易过载，过低摩擦发热。注意：参考值本身若已含降额，不要与 CAM 侧降额叠加判读。
- 截面预算与长伸出 WARN（见 derating）。
- 功率估算：啮合由平行走刀步距推断、每层深度由 Z 层间距推断，功率 = kc × MRR 明示算式；啮合推断不出时明说跳过，绝不按满槽假设放大。

With a declared material (and flutes where needed), the pack enables these judgements, all WARN-capped and naming the reference band and tier:

- Plunge/ramp reference chipload looked up by material and diameter (a `--chipload` declaration still wins).
- fz sanity band: programmed fz (median feed / rpm / flutes) against the looked-up reference, warning outside 0.5-2x -- too high overloads, too low rubs and heats. Note: if your reference already includes derating, do not read it stacked with CAM-side derating.
- Section-budget and long-stickout warnings (see derating).
- Power estimate: engagement inferred from parallel-pass stepover, per-pass depth from Z-level spacing, power = kc x MRR with the formula shown; uninferred engagement skips loudly, never inflated by a full-slot assumption.
