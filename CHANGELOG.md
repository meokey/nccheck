# Changelog / 变更记录

## Unreleased

- **判定诚实化批次**：主轴盒对刀仪判定改用低段足迹耦合
  （下降段不在禁区上方低位时不再假 FAIL）；刃长下界层
  （tier 3）在龙门重叠时明示龙门适配未核实 WARN；坐标系
  核实须首个移动前有实质文件头（孤行/尾部块不再升级
  严重度，迟到 TOOL/MACHINE/STOCK 块不回溯生效）；刀径
  未知在行程盒/对刀仪检查内 WARN、全文件无刀号时主轴盒
  检查 WARN 而非 SKIP；sentinel 量级占位 config 值拒绝
  加载并点名路径；CLI 路由按已知选项表跳值（`--machine
  audit` 不再误判子命令）、verdict 区分 FAIL/WARN/SKIP/
  PASS（退出码不变）、输入文件不可读退出 2；.mks 容器
  条目/场景深度与节点数设上限、索引块与绘制模式不符
  WARN 降级；刀库显式 `--db` 不存在退出 2、快照基线限
  定目录且同日多份报错、重复行 WARN 并确定性取行；插件
  id 白名单防路径穿越、unit 层递归深合并；runlog 同值
  读数合并须 session 兼容、无日期读数明示；支持机型列
  表遇畸形插件大声失败而非静默少列。
  **Verdict-honesty batch**: spindle-box setter verdicts now
  couple the low portion of a move to its footprint (a
  descent that only gets low away from the zone no longer
  false-fails); the flute-bound tier (tier 3) states
  gantry-fit unverified as WARN when the gantry overlaps;
  frame verification requires a substantive header before
  the first move (a lone or trailing block no longer
  upgrades severity, and late TOOL/MACHINE/STOCK blocks do
  not apply retroactively); unknown tool diameter WARNs
  inside the travel-box and setter-zone checks, and a file
  with no tool number at all WARNs in the spindle-box check
  instead of SKIP; sentinel-magnitude placeholder config
  values are refused at load naming their path; CLI routing
  skips known option values (`--machine audit` is no longer
  read as the subcommand), the verdict distinguishes
  FAIL/WARN/SKIP/PASS (exit code unchanged), and unreadable
  input files exit 2; .mks containers gain entry/scene
  depth/node caps, and index-blob or draw-mode mismatches
  degrade with WARN; an explicit `--db` that does not exist
  exits 2, snapshot-baseline discovery is directory-scoped
  with same-date ambiguity an error, and duplicate library
  rows WARN with a deterministic pick; plugin ids are
  whitelist-checked against path traversal and the unit
  layer deep-merges recursively; runlog same-value merging
  requires session compatibility and undated readings are
  stated; the supported-model listing fails loudly on a
  malformed plugin instead of silently omitting a machine.

## v0.5.2 — 2026-12-19

- **消息/控制台行与安全输入校验（安全面）**：M117/M118 消
  息行与 $ 控制台指令行整行跳过词解析（仅记录事件/行卫生
  警告），坐标样文本不再污染模态位置/F/待换刀号；G28/G30
  中间点固定按快速横移记录。CLI 浮点参数、登记册数值、
  OAL 补充文件、表头 STOCK 尺寸过单一有限/范围校验入口：
  NaN/Infinity（含 JSON 字面量）、负余量、区间倒置、profile
  未排序即点名参数退出 2；坐标类负值合法。.mks：节点缺失
  （部分/无场景）即 WARN、二进制非有限顶点成对丢弃并计数
  报告、重复 UUID 点名报告。
  **Message/console lines and safety-input validation**:
  M117/M118 message lines and $ console-directive lines skip
  word parsing entirely (recorded as event / line-hygiene
  warning only), so coordinate-shaped text no longer pollutes
  modal position, feed, or the pending tool; a G28/G30
  intermediate point is always the rapid traverse it is. CLI
  float arguments, registry values, the OAL supplement, and
  header STOCK dimensions pass one finite/range gate:
  NaN/Infinity (JSON literals included), negative margins,
  inverted intervals, and unsorted profile points exit 2
  naming the parameter; negative coordinates stay legitimate.
  .mks: missing nodes (partial, or no scene) WARN, non-finite
  binary vertices are dropped with their segment pairs and
  counted, duplicated UUIDs are reported by name.

- **已知但无动作/背离码 WARN**：一类已知码的执行与文件所写
  不一致，在 Makera 方言下单独点名（其他方言仍按未建模码
  报）：M331.3/M332.3、M490.4/.5 机器侧无动作；M496 A≠B 时
  B 值施加到 A 轴（Studio 的 A=B 不受影响）；M220 超出
  10–200%、M223 超出 50–200% 静默钳制（S0 不停机）；M801
  集尘语义存疑（实际驱动控制盒风扇，集尘是 M851）。倍率/
  输出码的 S 词不再误读为转速。JSON 报告带
  `divergent_codes` 事实。
  **Known-but-divergent code warnings**: known codes whose
  execution disagrees with the file are named separately on
  the Makera dialect (elsewhere still plain unmodeled):
  M331.3/M332.3 and M490.4/.5 have no machine-side effect;
  M496 with A≠B applies B to the A axis (Studio's A=B is
  unaffected); M220 outside 10-200% and M223 outside 50-200%
  are silently clamped (S0 does not stop the machine); M801
  vacuum semantics are in doubt (it drives the control-box
  fan; dust collection is M851). S words on override/output
  codes are no longer misread as rpm. JSON reports carry
  `divergent_codes` facts.

## v0.5.1 — 2026-12-14

- **未知 G/M 码不再静默忽略**（#15，安全面）：每个码要么
  被建模、要么在显式已知无害白名单里、要么以 WARN 点名
  报出（按码聚合计数+首行），含纯 IO 类 M 码。坐标系变更
  码（G55–G59、G92/G10）另明示自此行起位置相关结论不
  确定；G28/G30 回零后下一段起点按未知处理；首个坐标移动
  无运动词时 INFO 明示按快移读。白名单由金标+社区样本全
  码扫描定表，真实 Studio 输出保持安静。
  **Unknown G/M codes are no longer silently ignored**
  (#15, safety): every code is modeled, explicitly
  whitelisted as known-harmless, or warned by name
  (aggregated per code with count and first line),
  including pure IO-class M codes. Coordinate-system-
  changing codes (G55-G59, G92/G10) additionally state that
  later position-dependent verdicts are uncertain; after a
  G28/G30 return home the next segment's start is unknown;
  a first coordinate move with no motion word is stated as
  read-as-rapid. The whitelist was seeded from a scan of
  every code in the golden and staged community corpora, so
  real Studio output stays quiet.
- **工件坐标系清单**（#2）：文件显式切换的每个 WCS 列出
  次数、首行与原点是否在文件中声明（G10 声明原点记录
  并查可达盒）；JSON 报告带结构化 `wcs` 数据。
  **Work-coordinate-system inventory** (#2): every WCS the
  file explicitly switches to is listed with count, first
  line, and whether its origin is declared in the file
  (G10-declared origins are recorded and checked against
  the reachable box); JSON reports carry structured `wcs`
  data.
- **圆弧几何校验**（#20）：I/J 弧起终点半径差超容差
  （`defaults.arc_radius_tolerance_mm`，默认 0.1 mm）WARN
  并给出两半径；R 形式弧解圆心按真弧扫掠（正 R 小弧、
  负 R 大弧）；无可定圆心的弧由静默 note 升 WARN（只查
  弦长、凸出无界）。
  **Arc geometry validation** (#20): I/J arcs whose end
  radius differs from the start radius beyond tolerance
  (`defaults.arc_radius_tolerance_mm`, default 0.1 mm)
  warn with both radii; R-form arcs resolve their centre
  and sweep as real arcs (positive R minor, negative R
  major); centre-less arcs rise from a quiet note to a
  WARN (chord-only, bulge unbounded).
- **表头诚实 + 输入健壮性**（#21 余项）：MAXFEEDRATE
  声明与正文实际最大 F 实质背离时 INFO 给出两数（声明
  仍只作 hint）；TIME 缺失/为零、CAM 版本缺失/不可解析
  INFO 明示；全部文本/JSON 输入 BOM 容忍（utf-8-sig）；
  config 哨兵量级（>= 1,000,000）占位数值 WARN 点名键
  路径。
  **Header honesty + input robustness** (#21 remainder):
  a MAXFEEDRATE declaration materially diverging from the
  body's actual maximum F states both numbers at INFO (the
  declaration stays a hint); missing/zero TIME and missing
  or unparseable CAM version are stated; all text/JSON
  inputs tolerate a UTF-8 BOM; sentinel-magnitude config
  values (>= 1,000,000) warn by key path.

## v0.5.0 — 2026-12-14

- **ToolDance X1 机型插件**（`--machine tooldance-x1`）：只带
  厂商公布值——带 ATC 可用包络 400×265×180 mm、主轴上限
  24,000 RPM（官网，2026-12-14 抓取）。无 ATC 包络与轴行程
  只作元数据记录、不扩包络；无已确认的厂商公布进给上限，
  故不声明进给上限，modal 检查明示「未知」而非默认通过；
  对刀仪位置/主轴箱/龙门几何未公布，相关检查 SKIP、禁区
  停放不触发。
  **ToolDance X1 model plugin** (`--machine tooldance-x1`):
  vendor-published values only -- usable envelope with ATC
  400 x 265 x 180 mm and a 24,000 RPM spindle cap (official
  product page, fetched 2026-12-14). The without-ATC envelope
  and axis travel are recorded as metadata only and do not
  widen the box; no confirmed vendor-published feed cap
  exists, so none is declared and the modal check reports the
  feed cap as unknown instead of passing silently; setter
  position / spindle-box / gantry geometry are unpublished,
  so the dependent checks SKIP and the parked zone cannot
  fire.

- **厂商网址致谢 + `--list-supported`**：真实机型插件身份块
  新增结构化 `vendor_url`（Makera / NestWorks / ToolDance
  官网）；`nccheck --list-supported` 按厂商列出机型与网址，
  固定带「致谢不等于背书/合作」免责行；README 与
  docs/configuration.md 的支持列表由插件 metadata 生成并
  有漂移门测试。虚构示例插件不入列。
  **Vendor website thanks + `--list-supported`**: real model
  plugins gain a structured `vendor_url` in the identity
  block (Makera / NestWorks / ToolDance official sites);
  `nccheck --list-supported` lists models by vendor with
  websites, always carrying the thanks-not-endorsement
  disclaimer; the README and docs/configuration.md supported
  lists are generated from plugin metadata behind a drift
  test. The fictional example plugin is never listed.

- **未声明上限不再崩加载**：登记册未声明主轴/进给上限时
  正常加载，modal 检查逐项明示上限未知（INFO）；声明了
  非数值上限则给出指明键名的清晰加载错误，不再抛裸
  KeyError。
  **Undeclared caps no longer crash loading**: a registry
  declaring no spindle/feed cap loads cleanly and the modal
  check states each cap as unknown (INFO); a declared
  non-numeric cap is a clear load error naming the key, never
  a bare KeyError.


- **表头覆盖补齐**：`MAXFEEDRATE` 记录为文件自声明进给
  上限 hint（不参与判定，语义未证）；缩略图块
  `;(thumbnail_image_begin/end)` 显式跳过不解析；检查器不
  解释的表头块原样记录、不赋语义；无分号前缀的表头行容
  忍为同一表头。
  **Header coverage**: `MAXFEEDRATE` is recorded as the file's
  declared feed-ceiling hint (not judged; meaning unproven);
  the thumbnail block `;(thumbnail_image_begin/end)` is
  explicitly skipped unparsed; header blocks the checker does
  not interpret are recorded verbatim with no semantics
  attached; a header line without the comment marker is
  tolerated as the same header.

- **行卫生检查（modal 扩展）**：压缩后（去注释与空白）行长
  超配置声明的 `limits.line_length_max` 时警告——控制器播放
  队列是定长行缓冲，超长行会被静默截断、或主板供数时停
  job，执行与文件分叉；未声明上限时明示未查，不猜数。
  文件内混入控制台专属指令（$ 命令、?/!/~ 等实时字符）亦
  警告：播放行经控制台路径执行，其在 job 中途的行为未定
  义。M117/M118 消息行不计行长。顺带修 parser 注释剥离：
  嵌套括号注释的尾段不再被误读为代码。
  **Line-hygiene checks (modal extension)**: a compacted line
  (comments/whitespace stripped) over the config-declared
  `limits.line_length_max` warns — the controller's play queue
  is a fixed-size line buffer, so over-long lines are silently
  truncated or stop the job when fed, and execution diverges
  from the file; with no ceiling declared the skip is stated,
  never guessed. Console-only directives inside the file
  ($-commands, ?/!/~ realtime characters) also warn: played
  lines run through the console path, so their mid-job
  behaviour is undefined. M117/M118 message lines are exempt
  from the length measure. Also fixed: nested parentheses in a
  comment no longer leak the comment's tail into code parsing.

- **发版第六道门：公开链接验证（投影工具）**：v0.4.0 发版后
  社区指出 DOCS 链接 404——`docs/` 缺 `index.md`，GitHub
  Pages 根目录 404 而子页正常，推广帖发出前无人逐链接点击
  验证。投影门由五道扩为六道：投影树必须含 `docs/index.md`，
  且 `README.md` 与 `docs/*.md` 的相对链接必须全部解析到
  投影树内文件（离线、每次投影必跑）；发版后以
  `--verify-public` 显式触发实测 Pages 根目录、各 docs 子页
  与 release 页返回 200（唯一联网步骤，不显式调用不联网）。
  任一失败非零退出并逐条报告，不静默通过。
  **Sixth release gate: public link verification (projection
  tooling)**: after the v0.4.0 release the community reported
  the DOCS link 404ing — `docs/` had no `index.md`, so the
  GitHub Pages root 404'd while subpages worked, and nobody
  click-verified the promo post's links before publishing.
  The projection gates go from five to six: the projected
  tree must contain `docs/index.md`, and every relative link
  in `README.md` and `docs/*.md` must resolve inside the
  projected tree (offline, runs on every projection);
  post-release, `--verify-public` explicitly fetches the
  Pages root, each docs subpage, and the release page and
  requires HTTP 200 (the only network step; no fetch without
  explicit invocation). Any failure exits non-zero with each
  broken link named — never a silent pass.

## v0.4.0 — 2026-12-12

- **主轴转动适当性检查（modal 检查扩展）**：刀具补充文件条目
  新增可选 `kind`（`cutter` 缺省 / `laser` / `probe` / `pen` /
  `drag_knife`，可只声明类别不带总长；无法识别的 kind 明示并
  按未知处理）。声明为非旋转附件的刀在激光模式外被命令/处于
  转动状态 = FAIL；激光刀未声明激光模式（M321）就转动 = WARN。
  激光模式按固件语义建模（M321 进入、M322 退出，模式内
  M3 S 为 0–1 功率分数、M5 为关光）：S 超出功率分数、激光
  开着快速移动、模式内换刀、结束时激光未关或模式未关闭均
  WARN；激光段不再被主轴/进给上限与 F 扫描误判。另增：探针
  移动时主轴在转、切新料时主轴停转（非旋转/激光类别豁免）、
  转动中换刀、结束时主轴未停，均 WARN；全文件无刀具声明
  （无 T/M6）却转动或切削 = WARN（预装合法但身份不可验，
  `defaults.no_tool_declaration_severity: "info"` 可降级），
  纯激光文件与不转动不切削的文件只记 INFO。工程文件（.mks）
  无 M 码流，主轴/激光状态明示未查，工序未声明刀具身份时
  才报无声明。设计取舍：同块内 M 字顺序取良性读法（停转先于
  换刀、换刀先于启动）；M2/M30 与文件尾状态只判一处，不重复
  报告同一状态。
  **Spindle-rotation appropriateness (modal check extended)**:
  supplement entries gain an optional `kind` (`cutter` default /
  `laser` / `probe` / `pen` / `drag_knife`; kind-only entries
  without an overall length are allowed; an unrecognised kind
  is reported and treated as unknown). A declared non-rotating
  attachment commanded to rotate, or left rotating, outside
  laser mode FAILs; a laser tool rotated without laser mode
  (M321) declared WARNs. Laser mode follows the firmware
  semantics (M321 enters, M322 exits; inside, M3 S is a 0–1
  power fraction and M5 is laser off): S outside the fraction
  range, rapid travel with the laser on, tool change inside
  laser mode, and ending with the laser on or the mode
  unclosed all WARN; laser segments are no longer judged by
  the router spindle/feed caps or the feed scan. Also WARN:
  probe moves with the spindle turning, cutting new material
  with the spindle off (non-rotating/laser kinds exempt), tool
  change while turning, ending with the spindle turning. A
  file with no tool declaration (no T/M6) that rotates or
  cuts WARNs (pre-installing is legitimate but the loaded
  tool is unverifiable;
  `defaults.no_tool_declaration_severity: "info"` downgrades);
  pure laser files and files that never rotate or cut are INFO
  only. Project files (.mks) have no M-code stream: spindle/
  laser state is stated as not checked, and the
  no-declaration finding fires only when an operation declares
  no tool identity at all. Design forks: M words combined in
  one block take the benign ordering (stop before change,
  change before start); program-end state is judged at M2/M30
  or at end of file, not both.
- **F 值扫描与速度上限分级（modal 检查扩展）**：新增下刀模态 F
  污染扫描（下刀进料速度远超该刀在文件内的自身下刀预设 →
  WARN；接近/重入移动、抬刀、XY 移动不报，换刀段只记录）、
  探针进给上限 WARN；主轴/进给上限改为按数据层级判定——超
  厂商公布值 WARN（进给注明厂商未声明逐轴还是向量）、超固件
  钳制限（`feed_firmware_clamp`，私有层）强 WARN、超单机自
  声明上限 WARN；逐轴分量仅在配置声明 `axis_feed_max` 时查，
  未声明明示未查。原先超上限的 FAIL 降为 WARN（规格分叉，
  不是碰撞）。Z1 Pro 机型层公布值订正为进给 2,000 mm/min、
  主轴 13,000 rpm。
  **Feed scan and tiered speed caps (modal check extended)**:
  plunge modal-F contamination scan (a material plunge far
  above the tool's own in-file plunge preset warns; approach /
  re-entry moves, retracts and XY moves are never reported,
  tool-change segments are recorded only), probe-feed ceiling
  warning; spindle/feed caps judged by data tier — over the
  vendor-published cap WARN (feed wording notes the vendor does
  not state per-axis vs vector), over the firmware clamp
  (`feed_firmware_clamp`, private layer) a strong WARN, over a
  user-declared cap WARN; per-axis components checked only when
  `axis_feed_max` is declared, otherwise the skip is stated.
  Over-cap findings are WARN where they previously FAILed (a
  specification divergence, not a collision). Z1 Pro model-layer
  published caps corrected to feed 2,000 mm/min, spindle
  13,000 rpm.

## v0.3.4

- NestWorks C500 机型插件（厂商公布值；未公布项停放/SKIP）。
  NestWorks C500 model plugin (vendor-published values;
  unpublished data parked / SKIP).
