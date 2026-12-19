# 文件格式 / File formats

参考文档（不是教程）：nccheck 读的三种输入的格式事实与覆
盖限度。解析逻辑对 .mks 二进制文法的移植出处在文末注明。

Reference (not a tutorial): the format facts and coverage
limits of nccheck's three inputs. Provenance of the .mks
binary-grammar port is credited at the end.

## NC 程序与 `;@MKR|` 表头 / NC programs and the `;@MKR|` header

`.nc` 本体是纯文本 G-code，不是 Makera 专有格式；任何 CAM
都能产出。Makera 特定的是 Studio 在文件头写的机器可读注
释块 `;@MKR|…|`——检查器从中读取：

The `.nc` body is plain-text G-code — not a Makera
proprietary format; any CAM can produce it. The
Makera-specific layer is the machine-readable comment block
Studio writes at the top, `;@MKR|…|`, from which the checker
reads:

| 块 / Block | 字段（节选） / Fields (selection) | 用途 / Used for |
|---|---|---|
| `TOOL` | `number`、`name`、`diameter`（切削径）、`tipdiameter`、`handlediameter`（柄径）、`flutelength`、`sticklength`（>0 才是记录值）、`id`（库 UUID） | tool-data 核对、伸出长记录层 / tool-data checks, the recorded stickout tier |
| `MACHINE` | `id`、`name` | machine-identity 的文件侧声明 / the file side of machine-identity |
| `STOCK` | `length`、`width`、`height` | 坯厚来源之一 / one stock-thickness source |
| `MATERIAL` | `name1` / `name3` | 按名查库材料规格（坯厚兜底） / material-spec lookup for stock thickness |
| `UNIT` | `value` | modal 的单位声明 / the modal unit declaration |
| `MAXFEEDRATE` | `value` | 文件自声明进给上限，记录为 hint、不参与判定（语义未证：可能只是 CAM 库机型值的回声）/ the file's declared feed ceiling, recorded as a hint only and not judged (meaning unproven: it may merely echo the CAM library's per-model value) |
| `CAM` | `id`、`name`、`v` | 写入方身份；版本缺失/不可解析时 modal 明示写入方未知 / writer identity; a missing or unparseable version is stated as unknown writer |
| `TIME` | `seconds` | 估计加工时长；缺失或为零时 modal 明示（出处信号）/ estimated machining time; missing or zero is stated as a provenance signal |
| `ORIGIN` | `id`、`type_name`、`x`、`y`、`z` | CAM 作业原点声明，原样记录、不平移坐标 / declared job origin, recorded verbatim, never used to shift coordinates |

表头里检查器不解释的块（新版本 Studio 新增的块、或本表
未列的块）原样记录、不赋语义、不报错——未知字段永远容
忍，绝不因表头变宽而误判正文。文件尾的缩略图块
`;(thumbnail_image_begin/end)` 内容跳过不解析。

Header blocks the checker does not interpret (blocks added by
newer Studio versions, or any block not listed above) are
recorded verbatim, given no semantics, and never error:
unknown header content is always tolerated and can never
distort judgement of the program body. The trailing thumbnail
block `;(thumbnail_image_begin/end)` is skipped unparsed.

`STOCK` 尺寸若声明了却不可用（不可解析、非有限或 ≤ 0，
如 `height=nan`），检查器点名该参数拒绝该文件（退出码
2）——NaN 坯厚会让一切高度比较静默为假、深切读成 PASS。
尺寸缺失则只是缺失，坯厚改走其他来源。`TOOL` 块的非有限
或非正尺寸按未记录读。
A declared-but-unusable `STOCK` dimension (unparseable,
non-finite, or <= 0, e.g. `height=nan`) refuses the file
(exit 2) naming the parameter -- a NaN stock thickness would
silently falsify every height comparison and read a deep cut
as PASS. An absent dimension is merely absent; stock
thickness then comes from another source. Non-finite or
non-positive `TOOL` dimensions read as unrecorded.

没有表头的手写文件（探测、激光等）照样能查，但坐标系无法
确认：几何结论按未证实坐标系降级（如 travel-box 的出盒由
FAIL 降为 WARN 并注明）。坐标系核实须首个移动前有实质表
头（至少两个实质块、其一为 MACHINE/TOOL/STOCK）；孤行或
尾部表头块不核实任何东西，迟到的 TOOL/MACHINE/STOCK 块
不回溯生效。

All text inputs (NC programs, JSON config/plugins, CLI JSON
arguments) are decoded as UTF-8 with optional BOM
(`utf-8-sig`), so files saved from Windows editors load
identically with or without a byte-order mark.

所有文本输入（NC 程序、JSON 配置/插件、CLI JSON 参数）均以
可带 BOM 的 UTF-8（`utf-8-sig`）解码，Windows 编辑器保存的
文件带不带 BOM 都同样加载。

Headerless hand-written files (probing, laser, …) are still
checked, but their frame is unconfirmed: geometric verdicts
degrade accordingly (e.g. travel-box out-of-box drops from
FAIL to WARN, noted). Frame verification requires a
substantive header before the first move (at least two
substantive blocks, one of them MACHINE, TOOL, or STOCK); a
lone or trailing header block verifies nothing, and late
TOOL/MACHINE/STOCK blocks never apply retroactively.

**Z1 与 Z1 Pro 在文件里不可区分**：真实 Studio 导出的
`MACHINE` 块对两台机器都写同一个 `id` 与机器名。任何按文
件区分这两台机器的逻辑都是错的——变体只在声明里出现显式
变体标记时才可比（见
[checks.md](checks.md#machine-identity)）。

**The Z1 and the Z1 Pro are indistinguishable in the file**:
real Studio exports write the same `id` and machine name in
the `MACHINE` block for both. Any logic that tells them apart
from the file is wrong — a variant is comparable only when
the declaration carries an explicit variant marker (see
[checks.md](checks.md#machine-identity)).

## .mks 工程容器 / The .mks container

`.mks` 是 ZIP 容器，**里面没有 NC 文本**：

A `.mks` is a ZIP container; **there is no NC text inside**:

| 条目 / Entry | 内容 / Contents |
|---|---|
| `makera` | 空标记条目 / an empty marker entry |
| `makera.prj` | 工程 JSON：机器块、坯料块、装夹面列表（`project.lstCoordinate`），每面带工序（`path[]`）、刀具记录与已算刀路节点的 UUID / the project JSON: machine block, stock block, the setup list, each setup's operations with tool records and computed-node UUIDs |
| `makera.bin` | 二进制场景图 `scene_v3`：已计算的刀路折线 / the binary scene graph (`scene_v3`): the computed toolpath polylines |
| `prjImg.png` | 预览图（检查器忽略） / a preview image (ignored) |

检查器是**几何适配器**：prj 工序与 bin 刀路节点**只按
UUID 连接**（bin 根节点跨方案页累积，实测有 10 根对 1 个装
夹面，禁止按序号对接）；装夹根节点自身的视图居中矩阵不施
加，其余节点矩阵累乘；折线顶点在工件系（原点 = 坯料顶面
左下角，Z ≤ 0 为切削），逐工序合成线段流，喂给与 `.nc`
相同的检查。一致性断言：折线 Zmin ≈ −endDepth（±0.02），
不符 WARN。

The checker is a **geometry adapter**: prj operations join to
bin toolpath nodes **by UUID only** (bin roots accumulate
across project pages — 10 roots for 1 setup have been
observed; joining by index is forbidden); a setup root's own
view-centring matrix is not applied, other node matrices
accumulate; polyline vertices live in the workpiece frame
(origin at the stock top's lower-left corner, Z ≤ 0 cutting)
and are synthesised per operation into the segment stream
that feeds the same checks as `.nc`. Consistency assertion:
polyline Zmin ≈ −end depth (±0.02); a disagreement WARNs.

只有 `makera.prj`、没有 `makera.bin` 的容器是合法变体（刀
路从未计算过的工程）：按参数-only 处理。单独的 `.prj` 文
件同理。

A container holding only `makera.prj` and no `makera.bin` is
a legitimate variant (a project whose toolpaths were never
computed): it is treated as parameters-only. A standalone
`.prj` file likewise.

**格式门**：场景版本不是 `scene_v3` → 干净报错、退出码
2，绝不猜格式；解析器必须恰好吃完整份场景数据，尾部多字
节同样报错。

**Format gates**: a scene version other than `scene_v3` is a
clean error (exit 2) — the format is never guessed; the
parser must consume the scene exactly, and trailing bytes
are likewise an error.

### 工程 JSON 的信任规则 / Trust rules for the project JSON

- **机器块不可信**：真文件里出现过机器块声称最大进给
  1200、而它自己的刀跑 2000。限值永远以机器登记册为准；
  机器块只用于身份比对与出入说明（INFO），永不作限值来
  源。
  **The machine block is untrusted**: a real file's machine
  block claims a 1200 mm/min feed cap while its own tool runs
  at 2000. Limits always come from the machine registry; the
  machine block serves identity comparison and discrepancy
  notes (INFO) only, never as a source of limits.
- **数值一律清洗**：个别字段是未初始化内存的垃圾值（实测
  见过步距 4.54e-312 mm、深度 −9.26e61）。非有限或量级
  >1e6 的数值一律视为缺失；步距毫米数由步距百分比 × 刀
  径重算，不直接采用文件里的毫米值。
  **Every number is sanitised**: some fields hold
  uninitialised-memory garbage (a 4.54e-312 mm step-over and
  a −9.26e61 depth have been observed). Non-finite values or
  magnitudes >1e6 are treated as absent; the step-over in mm
  is recomputed from the percentage × the tool diameter,
  never taken from the file's mm field.
- **刀径语义与库相反**：工程刀具记录的 `diameter` 是**切削
  径**，柄径是 `handleDiameter`——与 Studio 库自定义刀表
  里 `cutterDiameter` = 柄径的语义正好相反，两处不得混
  淆。`id` 是库 cutter UUID（带花括号），是首选连接键。
  **Diameter semantics are opposite to the library's**: a
  project tool record's `diameter` is the **cutting
  diameter** and `handleDiameter` is the shank — the reverse
  of the Studio library's custom-tool table, where
  `cutterDiameter` is the shank. The two must never be
  confused. The record's `id` is the library cutter UUID
  (brace-wrapped) and is the preferred join key.
- **几何完整性明示**：刀路节点按 UUID 连不上（部分或全
  部、无场景亦然）、二进制顶点非有限、场景 UUID 重复、
  索引块与存的顶点对不上、绘制模式非 GL_LINES，都在
  project-data 里 WARN 并计数——残缺或可能错位的几何不
  得静默 PASS。非有限顶点连同其线段对丢弃（只丢单点会
  让后续配对错位、凭空造段）；索引/模式不符时顶点按存
  储序降级读取。容器条目数、条目解压大小、场景深度与
  节点数设上限，超限干净拒绝（退出码 2），不耗尽内存或
  递归。
  **Geometry completeness is stated**: toolpath nodes that
  fail to join by UUID (partially or wholly, with or without
  a scene), non-finite binary vertices, and duplicated scene
  UUIDs, index blobs that do not describe the stored
  vertices, and non-GL_LINES draw modes all WARN with counts
  in project-data -- incomplete or possibly-misaligned
  geometry never passes silently. A non-finite vertex is
  dropped with its segment pair (dropping one vertex alone
  would shift later pairs and invent segments); index/mode
  mismatches degrade to stored-order reading. Container
  entry count, uncompressed entry size, scene depth, and
  node count are capped; over-cap files are refused cleanly
  (exit 2), never by exhausting memory or recursion.
- **坯料块与材料规格**：CAM 实际用的是工程坯料块
  （`stStockInfo`）；它与材料规格（`materialspec`）不一致
  时以坯料块为准并出 INFO 说明。
  **Stock block vs material spec**: CAM actually uses the
  project's stock block (`stStockInfo`); when it disagrees
  with the material spec (`materialspec`), the stock block
  governs and an INFO note says so.

### .mks 检查的覆盖限度 / Coverage limits of .mks checking

工程里存的几何只有**切削与近表面运动**：

The geometry stored in a project covers **cutting and
near-surface motion only**:

- 安全高度的快速空移**没有存储**——主轴盒/刀刃在高空的轨
  迹无从核起；
  rapid traverses at safe height are **not stored** — the
  spindle box's and blade's high-altitude paths cannot be
  checked;
- **没有快移/进给之分**——合成段一律按进给对待（对
  setter-zone 的避让区口径是保守方向）；
  there is **no rapid/feed distinction** — synthesised
  segments are all treated as feed (the conservative
  direction for the setter-zone avoidance rule);
- 所以 `.mks` 检查是**工程阶段检查**：它能在出 NC 之前拦
  下参数与坯料相对的问题，但**导出的 NC 程序仍是机器运动
  的最终真相**，开切前照常查 `.nc`。
  so a `.mks` check is a **project-stage check**: it catches
  parameter and stock-relative problems before export, but
  **the exported NC program remains the final truth of
  machine motion** — check the `.nc` before a cut, as usual.

## 汇编运行日志 / The compiled run log

审计的输入是一种汇编 Markdown 格式：逐单分节（`### R1 …`
形式的场次标题，带日期）、散文读数行、以及附录测长表。
审计只认它实际使用的形状（见
[runlog-audit.md](runlog-audit.md) 的提取表）；原始控制台
转储不是这种格式，需要先汇编成逐单分节 + 附录表的形状再
喂。散文行内日期不被当作该读数的日期（多为引用他单读数
作对比），读数日期取节标题上下文，附录表日期列为准。

The audit's input is a compiled Markdown format: per-run
sections (`### R1 …` session headings carrying dates), prose
reading lines, and an appendix tool-length table. The audit
recognises only the shapes that format actually uses (see
the extraction table in
[runlog-audit.md](runlog-audit.md)); a raw console dump is
not in this format — compile it into per-run sections plus
an appendix table first. Inline prose dates are not taken as
a reading's date (they usually cite another run's reading);
a reading's date comes from its section headings, and the
appendix table's date column is authoritative.

## 出处 / Provenance

`.mks` 二进制文法与工程 JSON 字段映射的解析逻辑移植自两
份 MIT 许可的参考实现：id3vi5er/makera-mks（`scripts/mks.py`
与 `reference/FORMAT.md`）与 peterb154/makera-studio-tools
（`project.py`）。检查逻辑本身（检查项、严重度与派生禁区模
型）是本项目原创。

The parsing logic for the .mks binary grammar and the
project-JSON field map was ported from two MIT-licensed
reference implementations: id3vi5er/makera-mks
(`scripts/mks.py` and `reference/FORMAT.md`) and
peterb154/makera-studio-tools (`project.py`). The checking
logic itself (the checks, severities and the derived-zone
model) is original to this project.
