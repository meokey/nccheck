# 贡献指南 / Contributing

欢迎贡献。nccheck 是一个开切前安全检查器，贡献的门槛只有
一条是硬性的（见下文「绝不提交私有机器数据」），其余都是
常规流程。

Contributions are welcome. nccheck is a pre-cut safety
checker; only one rule below is a hard gate (see "Never
contribute private machine data"), the rest is ordinary
process.

## 流程 / Workflow

- 一律走分支 → PR → 维护者评审合并，**不直接推 main**。
  Always branch → pull request → maintainer review and
  merge. **No direct pushes to `main`.**
- PR 说明写清改了什么、为什么；涉及检查逻辑的改动要带
  测试（见下文测试的合成数据要求）。
  Describe what changed and why. Changes to checking logic
  must come with tests (synthetic data only, see below).
- 行为或检查规则有变化时，同一 PR 内同步更新文档（本仓
  的 `docs/` 与 README）。
  When behaviour or a check rule changes, update the docs
  (`docs/` and the README) in the same pull request.

## 绝不提交私有机器数据（硬门）/ Never contribute private machine data (hard gate)

- 不得提交任何**具体某台机器的实测值**：实测原点/偏移、
  实测行程与剖面、某台机器的对刀或运行日志数值等，一律
  不进本仓——包括代码、配置、文档、测试夹具与提交信息。
  Never commit **measured values from a specific physical
  machine**: measured origins/offsets, measured travel or
  profile data, a specific unit's setter or run-log numbers
  — in code, configuration, documentation, test fixtures or
  commit messages.
- 不得提交下载来的工程文件、语料或他人的项目文件作为测
  试材料。测试数据只能是**合成**的（虚构数值、虚构机
  器）。
  Never commit downloaded project files, corpora, or anyone
  else's project files as test material. Test data must be
  **synthetic only** — invented numbers, invented machines.
- 机器配置只用占位值与厂商公布值；你自己机器的实测覆盖
  放在你本地的私有配置里，不要开 PR 提上来。
  Machine configurations ship placeholder and
  manufacturer-published values only. Keep your own unit's
  measured overrides in your local private configuration;
  do not open a PR with them.
- 维护者会在评审时按此门检查；带私有数据的 PR 会被要求
  改写历史后重提。
  Maintainers check every PR against this gate; a PR
  carrying private data will be asked to rewrite history
  and resubmit.

## 语言与文档体例 / Language and document conventions

- 代码与代码注释一律英文。
  Code and code comments are in English.
- 对外文档用**一份双语文档**（中文 + English 同文件），
  不按语言拆成两个文件。
  User-facing documents are **single bilingual documents**
  (Chinese + English in one file), never split by language.
- 用户可见的程序输出字符串必须 i18n 就绪：走消息目录、
  不硬编码单一语言。
  User-facing program output strings must be i18n-ready:
  through the message catalogue, never hard-coded in one
  language.

## 许可 / License

本项目采用 PolyForm Noncommercial License 1.0.0（见仓库
根目录 `LICENSE`）。提交贡献即表示你同意你的贡献在该许
可下发布；商用授权不在贡献流程内，另行开 issue 申请。

This project is licensed under the PolyForm Noncommercial
License 1.0.0 (see `LICENSE` at the repository root). By
submitting a contribution you agree it is released under
that license. Commercial licensing is not part of the
contribution flow; request it by opening an issue.
