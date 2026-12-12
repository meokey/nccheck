# Changelog / 变更记录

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
