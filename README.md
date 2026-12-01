# OJ 评测系统

基于 GitHub Actions 的在线评测（Online Judge）。提交通过 `repository_dispatch` 触发，
在干净的 Ubuntu runner 上编译、断网运行、比对输出，并把结构化结果写进 `result.json`。

支持语言：**C++17**、**C++14**、**C 17**、**Python 3**、**Java 17**、**Rust**、
**Go**、**JavaScript (Node.js)**、**C# (.NET)**、**PHP**、**Ruby**。

I/O 模式：**标准输入输出**（stdin/stdout）与 **OI 式文件读写**（`<题目名>.in` / `<题目名>.out`）都支持，
在 `meta.yml` 里用 `io:` 选择。赛制用 `judge_mode:` 选择：**oi**（默认，跑满全部测试点、
按点给分）、**ioi**（跑满 + 按 `subtasks` 子任务计分）、**acm**（遇到第一个非 AC 即停）。
子任务内部默认**按通过的测试点比例给分**（过 k/n 个点拿 k/n 的分），也可以设标准 IOI 的捆绑式。

[OJ客户端开发者看这里](OJDEV.md)

最近一次运行：[![Judge](https://github.com/QWCIF/qwoi/actions/workflows/judge.yml/badge.svg)](https://github.com/QWCIF/qwoi/actions/workflows/judge.yml)

---

> [!NOTE]
> 本行由 GitHub Copilot 写入，用于验证仓库写入能力。
> 第二次小更新：写入接口重试验证。
