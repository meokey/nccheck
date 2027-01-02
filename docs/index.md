# nccheck 文档 / Documentation

nccheck 是 Makera Studio NC 程序的开切前检查器：把刀路对照机床包络、障碍物与刀具数据核一遍，输出带行号的 PASS / WARN / FAIL 报告。它垫在人工预检之前，不替代人工确认。

nccheck is a pre-flight checker for NC programs from Makera Studio: it verifies the toolpath against the machine envelope, registered obstacles and tool data, and prints a line-numbered PASS / WARN / FAIL report. It sits in front of — never instead of — the human pre-flight checklist.

## 从这里开始 / Start here

- [使用指南 / User guide](guide.md) — 任务式指南：第一次检查、检查别人的文件、.mks 工程、退出码与脚本化。
- [常见问题 / FAQ](faq.md) — 是不是官方工具、支持哪些机型、报告怎么读。
- [故障排查 / Troubleshooting](troubleshooting.md) — 按症状找原因与处置。

## 参考 / Reference

- [覆盖范围 / Coverage](coverage.md) — 每个 G/M 码 modeled / known-skip / unknown-WARN 三态、每机型 unknown 数据、PASS 的含义边界。
- [检查与结论参考 / Checks & findings reference](checks.md) — 每项检查查什么、何时触发、严重度、怎么办。
- [私用数据包 / Private data pack](datapack.md) — 你自己的材料常数与降额系数：模板、逐字段说明、判定一览。
- [配置 / Configuration](configuration.md) — 插件式机器数据：哪个文件说了算、继承规则、字段表。
- [文件格式 / File formats](formats.md) — .nc / .mks / .prj 输入的格式事实与覆盖限度。
- [运行日志审计 / Runlog audit](runlog-audit.md) — 跑完之后用 Studio 运行日志核对实测读数。

安装与快速上手见仓库 [README](https://github.com/meokey/nccheck#readme)，版本变化见 [CHANGELOG](https://github.com/meokey/nccheck/blob/main/CHANGELOG.md)。
