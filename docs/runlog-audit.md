# 运行日志审计 / Runlog audit

检查器判的是开切**之前**的程序；审计判的是跑完**之后**的证据：把汇编格式的 Studio MDI 运行日志喂给 `nccheck audit`，它提取日志里的实测读数，对照登记册给出结论。审计不改检查逻辑，它是登记册与现实之间的一致性巡检。

```bash
nccheck audit runlog.md [--tl0-out stickout-evidence.json]
```

退出码与主流程一致：有 FAIL 结论 → 1；日志不可读 → 2。

The checker judges a program **before** a cut; the audit judges the evidence **after** one. Feed a compiled Studio MDI run log to `nccheck audit` and it extracts the log's measured readings and audits them against the registry. The audit does not change the checking logic — it is a consistency patrol between the registry and reality.

Exit codes match the main flow: any FAIL finding → 1; an unreadable log → 2.

## 提取什么 / What it extracts

只认汇编格式实际使用的形状（逐单分节 R0…Rn 的散文读数 + 附录测长表），四类证据：

| 证据 / Evidence | 形状 / Shape | 备注 / Notes |
|---|---|---|
| TL0（每刀） / TL0 per tool | 散文 `TL0(Tn) = v`、附录表行 / prose lines and appendix rows | 探针即 T0；setter 慢触行、探针↔坯面差值行明确排除；散文与附录的重复读数按（刀号、值、日期与 session 相容）合并—— 同值不同场次是两条读数 / the probe is T0; setter slow-touch rows and probe-to-blank delta rows are explicitly excluded; prose/appendix duplicates merge on (tool, value, compatible date and session) -- the same value in two sessions is two readings |
| G54 声明 / G54 statements | `G54 = (x, y, z)`、`G54 X/Y = a / b` | 只取 X/Y 判（容差 0.01，吸收位数差） / X/Y are judged (0.01 tolerance for decimal-place rounding) |
| PRB 触发读数 / PRB trigger readings | `[PRB:X,Y,Z:1]` 原始式与汇编粗体括号式 / the raw and the compiled bold-bracket forms | 机器坐标；散文里已折算好的板架值**不作**读数 / machine coordinates; already-converted plate values in prose are **not** readings |
| 报警事件 / Alarm events | 控制台 `ALARM:` 行、主轴报警提及 / console `ALARM:` lines, spindle-alarm mentions | 对"报警"类目的描述性提及与"零报警"否定式不算事件 / descriptive mentions of the alarm category and negated forms ("zero alarms") are not events |

日期口径：散文行内的日期**不可信**（多为引用另一单的读数作对比），散文读数取所在节标题的日期/场次；附录表的日期列为准。

Only the shapes the compiled format actually uses (per-run sections R0…Rn with prose readings, plus an appendix tool-length table) are recognised — four evidence classes:

Dating rule: inline dates inside prose are **not trusted** (they usually cite another run's reading for comparison) — a prose reading takes its date/session from its section headings; the appendix table's date column is authoritative.

## 四条结论 / The four findings

| ID | 严重度 / Severity | 含义 / Meaning |
|---|---|---|
| `tl0-drift` | WARN | 同刀 TL0 跨场次漂移超阈值 → 装夹可能已变 / same-tool TL0 drift beyond threshold → the seating likely changed |
| `g54-mismatch` | FAIL | 日志 G54 与登记册不符 → 登记册可能已过期 / logged G54 disagrees with the registry → the registry may be stale |
| `prb-outside-box` | FAIL | PRB 折算板架后出可达盒 → 盒或 G54 被证伪 / a converted PRB lands outside the box → the box or the G54 is falsified |
| `alarm-event` | INFO | 报警事件列出 → 标定数据 / alarm events listed → calibration data |
| `tl0-reference-reset` | INFO | 记录到 TL0 参考重置（带 Z 的 G10／材料零点设置）→ 其后读数换标尺、不与此前合并 / a TL0 reference reset is recorded; later readings live on a different scale and are not pooled with earlier ones |
| `tl0-anchor-stale` | WARN | 锚点与最新读数之间有参考重置 → 换算不可用，须在当前 epoch 重锚 / a reset intervenes between anchor and latest reading; conversion unavailable, re-anchor in the current epoch |

（逐条模板见 [checks.md](checks.md#审计结论--audit-findings)。）

(Per-finding template: [checks.md](checks.md#审计结论--audit-findings).)

### 漂移哨兵 / The drift sentinel

TL0 是相对长度：同一定位器、同一主轴基准下，刀尖伸出量之差。所以同一支刀在不同场次的 TL0 应当几乎不变（实测级重复性在千分之几毫米）；变化超过登记册 `runlog_audit.tl0_drift_warn_mm`（默认 0.05 mm），最可能的解释是这支刀的装夹（套环位置）变了。WARN 点名两端值与场次，供你决定是否重测这支刀的伸出长。

TL0 is a relative length — tip-extension differences under one setter and one spindle datum — so one tool's TL0 should barely move across sessions (observed repeatability is a few thousandths of a millimetre). A change beyond the registry's `runlog_audit.tl0_drift_warn_mm` (default 0.05 mm) most likely means the tool's seating (collar position) changed. The WARN names both values and both sessions, so you can decide whether to re-measure that tool's stickout.

### G54 一致性 / G54 consistency

登记册把 G54 当稳定常数用（每次检查都靠它折算坐标）。日志里任一 G54 X/Y 与登记册对不上，说明常数前提已经不成立—— 机器重设过、原点动过、或登记册记错了。这是审计最严重的输出（FAIL）：在重新实测确认之前，**一切**检查结论都建立在一个可疑的坐标绑定上。

The registry treats G54 as a stable constant (every check converts coordinates through it). Any logged G54 X/Y that disagrees with the registry means that premise no longer holds — the machine was re-set, the origin moved, or the registry is wrong. This is the audit's most serious output (FAIL): until re-measured, **every** check verdict rests on a suspect frame binding.

### 盒证伪（单向） / Box falsification (one-directional)

PRB 读数经登记册 G54 折算到板架后，若落在可达盒（加 `runlog_audit.box_margin_mm`，默认 0）之外，则盒或 G54 至少有一个是错的—— 实跑到过的地方不可能"到不了"。这是 **单向检验**：盒内运行什么也证明不了—— 没去过盒边，就没有关于盒边的数据。拿实跑极值"标定"盒边是伪命题；审计只证伪，不标定。

A PRB reading that converts, through the registry G54, outside the reachable box (plus `runlog_audit.box_margin_mm`, default 0) proves the box or the G54 wrong — a place the machine demonstrably reached cannot be unreachable. The test is **one-directional**: in-box runs prove nothing — never having visited the edges means having no data about the edges. "Calibrating" the box edges from run extremes is a category error; the audit falsifies, it does not calibrate.

### 报警是数据 / Alarms are data

报警事件只作 INFO 列出。它们不是日志的"缺陷"，而是切削参数包络的标定证据：一串带完整上下文（工序、层深、转速、进给、卡点位置）的主轴过载报警，正是将来断续切削预警所需的实跑标定集。审计把它们结构化地留在报告里，不让它们烂在聊天记录里。

Alarm events are listed as INFO only. They are not defects of the log; they are calibration evidence for the cutting-parameter envelope: a series of spindle-overload alarms with full context (operation, layer depth, speed, feed, stall position) is exactly the empirical calibration set a future interrupted-cut warning needs. The audit keeps them structured in the report instead of letting them rot in chat history.

## K 锚点模型 / The K-anchor model

TL0 的差值是精确的，但绝对伸出长（stickout，刀尖→筒夹下缘）还差一个全机常数 K：

```text
stickout(tool) = TL0(tool) + K
K = stickout(anchor tool) − TL0(anchor tool)
```

把**一支刀**的实测伸出长与它当时的 TL0 一起录进登记册：

```json
"tl0_anchor": { "tool_number": 3, "tl0": 5.10, "stickout_mm": 38.60 }
```

此后审计把每支刀的**最新** TL0（日期优先、同日按文档序；无日期读数永不压过有日期读数、补录旧读数不盖新读数，无日期读数在报告中明示）换算成伸出长，出换算表，并可写成证据文件：

```bash
nccheck audit runlog.md --tl0-out stickout-evidence.json
```

```json
{
  "source": "runlog-derived",
  "anchor": { "tool_number": 3, "tl0": 5.10, "stickout_mm": 38.60,
              "offset_mm": 33.50 },
  "entries": [
    { "tool_number": 3, "tl0": 5.10, "stickout_mm": 38.60,
      "date": "2026-12-01", "session": "R1", "source": "runlog-derived" }
  ]
}
```

（上例数值仅为格式示意。）

要点：

- **一次量测，全库生效**：锚定一支刀，日志里所有刀的 TL0 都获得绝对伸出长；以后每跑一单、日志新增一条 TL0，就多一支刀的实测伸出长进账。
- **没有锚就没有换算**：未录 `tl0_anchor` 时，TL0 只作一致性核对（漂移哨兵照常工作），报告明说；`--tl0-out` 在无锚时明确不写文件，而不是写一个空证据。
- **证据的效力范围**：TL0 反映的是那次装夹。 套环重装过，旧 TL0 即过期—— 证据条目带日期/场次，新鲜度靠日期管。 本版审计证据**不**接入主检查器的伸出长三层取数（接入与否另行决定）；它先作为独立证据存在。
- **参考 epoch（v0.7.0 起）**：带 Z 的 `G10`（向导设材料零即发出此类指令）会重置刀长参考，重置前后的 TL0 在不同标尺上。 日志里记录到的重置事件（代码式 `G10 … Z<值>` 或材料零点/工件零点设置语句）把读数分段为 epoch：漂移哨兵只在同一 epoch 内比较（恰在重置边界的阶跃报为参考重置、不是刀漂移）；锚点只换算其自身 epoch 的读数，锚点与最新读数之间有重置时换算明说不可用并提示重锚，绝不套用过期偏移。 日志未记录任何重置时，报告明说日志之外是否发生过未知、连续性是假设未经证明。

TL0 differences are exact, but absolute stickout (tip → collet lower edge) is short by one machine-wide constant K:

Record **one** tool's physically measured stickout together with its TL0 in the registry:

The audit then converts every tool's **latest** TL0 (by date, then document order; an undated reading never wins over a dated one and a backfilled old reading cannot displace a newer dated one, with undated readings stated in the report) into a stickout, prints the conversion table, and can write the evidence file:

（The values above illustrate the format only.）

Key points:

- **One measurement anchors the whole library**: anchor one tool and every logged TL0 gains an absolute stickout; each future run log adds another tool's measured stickout for free.
- **No anchor, no conversion**: without a recorded `tl0_anchor`, TL0 stays consistency-only (the drift sentinel still works) and the report says so; `--tl0-out` with no anchor writes nothing, rather than an empty evidence file.
- **Scope of the evidence**: a TL0 reflects that mounting. Re-seat a collar and the old TL0 is stale — entries carry dates/sessions and freshness is judged by them. This version does **not** wire the evidence into the main checker's stickout tiers (that integration is a separate decision); it stands as independent evidence first.
- **Reference epochs (v0.7.0)**: a `G10` carrying Z (the setup wizard's material-zero emits exactly that) re-bases the tool-length reference, so TL0 values before and after live on different scales. Reset events recorded in the log (a code-like `G10 … Z<value>`, or a material-zero / work-offset-zeroing statement) segment readings into epochs: the drift sentinel compares only within an epoch (a step at the boundary is reported as a reference reset, not tool drift), and an anchor converts only readings from its own epoch -- a reset between anchor and latest reading makes the conversion loudly unavailable with a re-anchor prompt, never a stale offset applied. When the log records no reset, the report states that whether one intervened outside the log is unknown and continuity is assumed, not proven.
