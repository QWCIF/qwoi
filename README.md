# OJ 评测系统

基于 GitHub Actions 的在线评测（Online Judge）。提交通过 `repository_dispatch` 触发，
在干净的 Ubuntu runner 上编译、断网运行、比对输出，并把结构化结果写进 `result.json`。

支持语言：**C++17**、**C++14**、**C 17**、**Python 3**、**Java 17**、**Rust**、
**Go**、**JavaScript (Node.js)**、**C# (.NET)**、**PHP**、**Ruby**。

I/O 模式：**标准输入输出**（stdin/stdout）与 **OI 式文件读写**（`<题目名>.in` / `<题目名>.out`）都支持，
在 `meta.yml` 里用 `io:` 选择。赛制用 `judge_mode:` 选择：**oi**（默认，跑满全部测试点、
按点给分）、**ioi**（跑满 + 按 `subtasks` 子任务计分）、**acm**（遇到第一个非 AC 即停）。
子任务内部默认**按通过的测试点比例给分**（过 k/n 个点拿 k/n 的分），也可以切标准 IOI 的捆绑式。

[OJ客户端开发者看这里](OJDEV.md)

最近一次运行：[![Judge](https://github.com/QWCIF/qwoi/actions/workflows/judge.yml/badge.svg)](https://github.com/QWCIF/qwoi/actions/workflows/judge.yml)

---

## 目录

- [目录结构](#目录结构)
- [工作原理](#工作原理)
- [支持的语言](#支持的语言)
- [快速开始](#快速开始)
  - [本地评测](#本地评测)
  - [Python 提交](#python-提交)
  - [其他语言](#其他语言)
  - [允许联网（调试用）](#允许联网调试用)
- [命令行参数](#命令行参数)
- [配置系统](#配置系统)
  - [优先级](#优先级)
  - [meta.yml 支持的键](#metayml-支持的键)
  - [示例 1：按语言分别限制（推荐）](#示例-1按语言分别限制推荐)
  - [示例 2：全局 + 个别语言覆盖](#示例-2全局--个别语言覆盖)
  - [示例 3：字典写法（等价于 `limits`）](#示例-3字典写法等价于-limits)
  - [示例 4：不加任何限制（调试 / 特殊题）](#示例-4不加任何限制调试--特殊题)
  - [示例 5：OI 式文件读写](#示例-5oi-式文件读写)
  - [示例 6：IOI 子任务计分](#示例-6ioi-子任务计分)
  - [示例 7：ACM 赛制（遇错即停，省时间）](#示例-7acm-赛制遇错即停省时间)
  - [语言配置（`scripts/lang_spec.py`）](#语言配置scriptslang_specpy)
  - [新增一门语言](#新增一门语言)
- [子任务（subtasks）](#子任务subtasks)
- [SPJ / 自定义 checker](#spj--自定义-checker)
- [新增一道题](#新增一道题)
  - [1. 建目录](#1-建目录)
  - [2. 放用例](#2-放用例)
  - [3. 写 `meta.yml`（可选）](#3-写-metayml可选)
  - [4. 本地验证](#4-本地验证)
  - [5. 提交到线上触发一次](#5-提交到线上触发一次)
  - [检查清单](#检查清单)
- [判定结果](#判定结果)
  - [verdict 一览](#verdict-一览)
  - [与洛谷状态对照](#与洛谷状态对照)
  - [时间判定细节](#时间判定细节)
  - [内存判定细节](#内存判定细节)
  - [输出比对](#输出比对)
- [资源限制与网络隔离](#资源限制与网络隔离)
  - [断网](#断网)
  - [本地 Windows 说明](#本地-windows-说明)
- [触发评测的所有方式](#触发评测的所有方式)
  - [client_payload 字段](#client_payload-字段)
  - [方式 1：GitHub CLI](#方式-1github-cli)
  - [方式 2：curl](#方式-2curl)
  - [方式 3：PowerShell](#方式-3powershell)
  - [方式 4：Python](#方式-4python)
  - [方式 5：任意 HTTP 客户端](#方式-5任意-http-客户端)
  - [Token 权限](#token-权限)
  - [触发后如何定位这次运行](#触发后如何定位这次运行)
- [获取评测结果的所有方式](#获取评测结果的所有方式)
  - [1. 本地 `result.json`](#1-本地-resultjson)
  - [2. 工作流 Artifact（推荐）](#2-工作流-artifact推荐)
  - [3. Job Summary](#3-job-summary)
  - [4. 运行日志](#4-运行日志)
  - [5. 评论结果](#5-评论结果)
  - [6. Actions API / Webhook / 第三方](#6-actions-api--webhook--第三方)
- [result.json 字段](#resultjson-字段)
- [边界与已知行为](#边界与已知行为)
- [实测能力边界](#实测能力边界)
  - [时间](#时间)
  - [内存](#内存)
  - [进程与文件](#进程与文件)
  - [输入输出与比对](#输入输出与比对)
  - [状态与信号](#状态与信号)
  - [多用例与编译](#多用例与编译)
  - [进程树](#进程树)
  - [多语言](#多语言)
  - [OI 模式](#oi-模式)
- [排错](#排错)

## 目录结构

```
.
├── .github/workflows/judge.yml   # CI 工作流：准备源码 → 启用隔离 → 评测 → 上传/评论/摘要
├── problems/                     # 本地克隆的私有题目库（被 .gitignore 忽略，不随本仓库提交）
│   ├── <TASK>/                   # 题目目录，目录名即 task 名（[A-Za-z0-9_-]）
│   │   ├── meta.yml              # 题目配置（可选）
│   │   ├── checker.cpp           # 可选：SPJ 自定义 checker（见「SPJ / 自定义 checker」）
│   │   └── tests/
│   │       ├── 1.in              # 输入
│   │       └── 1.ans             # 期望输出（缺失 = 空答案）
│   └── <lang>/<TASK>/            # 可选：某门语言单独一套数据（优先级更高）
│       ├── meta.yml              # 同名键覆盖共用配置
│       └── tests/
├── problems-source/              # CI 里 checkout 的私有题目库（只在 Actions 工作区出现，本地不必建）
├── scripts/
│   ├── run_tests.py              # 评测器 CLI
│   └── lang_spec.py              # 语言配置：编译/运行命令 + 语言级默认限制
└── out/result.json               # 本地运行时的默认结果路径（已被 .gitignore 忽略）
```

> 查题顺序：先找 `problems/<lang>/<TASK>/`，没有再按语言别名目录找（`cpp14` ↔ `cpp`、
> `py` ↔ `python3`），最后回退到 `problems/<TASK>/`；报错信息里会列出实际尝试过的路径。
> 实际用的是哪一份会写进 `result.json` 的 `problem_dir` 字段。
> 题库自带的 `TEST` 放在共用目录 `TEST/`，11 种语言共用同一套用例。

> [!IMPORTANT]
> 题目数据不在本仓库，统一放在私有仓库 [`QWCIF/qwoi-problems`](https://github.com/QWCIF/qwoi-problems)。
> CI 会把它 checkout 到 `problems-source/`，再用 `--problems "$GITHUB_WORKSPACE/problems-source"` 指给评测器；
> 本地开发把它克隆到 `problems/` 即可（见[快速开始](#快速开始)）。
> 私有库根目录里，`<TASK>/` 是所有语言共用的题目，`<lang>/<TASK>/` 是某门语言专用的题目。

---

## 工作原理

`scripts/run_tests.py` 每次评测执行以下步骤：

1. **参数校验**：`lang` 必须已注册；`task` / `player` 只允许 `[A-Za-z0-9_-]`（防路径穿越）。
2. **读取配置**：按「题目 > 语言 > 代码保底」解析时间/内存等限制、I/O 模式与赛制（见 [配置系统](#配置系统)）。
3. **断网检测**：`unshare -n -r true` 是否可用；不可用则降级并写入 `warnings`。
4. **编译**：按 `lang_spec.SUPPORTED[lang]["compile_cmd"]` 执行（C/C++ 用 gcc/g++，
   Java 用 javac，C# 用 dotnet build，Rust 用 rustc，Go 用 go build，
   Python/PHP/Ruby/Node 只做语法检查）。
5. **编译 checker（可选）**：`meta.yml` 配置了 `checker:` / `spj:` 时，在选手代码编译
   成功之后编译一次 checker（`.cpp/.cc/.cxx/.c` 用 g++/gcc；`.py` 先做语法检查，
   语法错误直接判 `IE`），
   见 [SPJ / 自定义 checker](#spj--自定义-checker)。
6. **逐用例运行**：把 `tests/*.in` 按文件名字典序跑满（默认）；只有 `judge_mode: acm`
   才会遇到第一个非 AC 即停。输入按 `io:` 喂给 stdin 或写成 `<io_name>.in`。
7. **判定**：退出码 / 信号 / 实测耗时 / 内存报错特征 → `AC / WA / TLE / MLE / RE / CE / IE`；
   配置了 checker 时由 checker 的退出码决定 `AC / WA / IE` 与部分分。
8. **输出**：写 `result.json` 并打印到 stdout。

---

## 支持的语言

`--lang` 的取值就是 `lang_spec.SUPPORTED` 的键：

| `--lang` | 语言 | 扩展名 | 提交要求 | 编译 / 运行 | 内存限制方式 |
| --- | --- | --- | --- | --- | --- |
| `c` | C 17 | `.c` | 有 `main` | `gcc -O2 -std=c17 -DONLINE_JUDGE -fno-asm -fno-inline -Wall` | `RLIMIT_AS` |
| `cpp14` | C++14 | `.cpp` | — | `g++ -O2 -std=c++14 -DONLINE_JUDGE -fno-asm -fno-inline -Wall` | `RLIMIT_AS` |
| `cpp` | C++17 | `.cpp` | — | `g++ -O2 -std=c++17 -DONLINE_JUDGE -fno-asm -fno-inline -Wall` | `RLIMIT_AS` |
| `py` | Python 3 | `.py` | — | `python3 -S -E -s -B` | `RLIMIT_AS` |
| `java` | Java 17 | `.java` | **必须 `public class Main`** | `javac` / `java` | `-Xmx`（不用 `RLIMIT_AS`） |
| `rust` | Rust 2021 | `.rs` | — | `rustc --edition 2021 -O` | `RLIMIT_AS` |
| `go` | Go | `.go` | `package main` | `go build` | `GOMEMLIMIT`（不用 `RLIMIT_AS`） |
| `js` | Node.js | `.js` | — | `node --check` / `node` | `--max-old-space-size` |
| `cs` | C# (.NET) | `.cs` | `Main` 或顶级语句 | `dotnet build` | `DOTNET_GCHeapHardLimit` |
| `php` | PHP | `.php` | — | `php -l` / `php` | `RLIMIT_AS` |
| `rb` | Ruby | `.rb` | — | `ruby -c` / `ruby` | `RLIMIT_AS` |

> C/C++ 的编译参数与 `lang_spec.py` 一致：带了 `-DONLINE_JUDGE`（可以在代码里用它区分本地/线上）、
> `-fno-asm`、`-fno-inline`（**禁用函数内联**，靠 `inline` 压常数不生效）和 `-Wall`；
> 有警告不算错，只有非零退出码才判 `CE`。

> **为什么 Java / .NET / Go / Node 不套 `RLIMIT_AS`**：这几种运行时启动时就要预留
> 数 GB 虚拟地址空间（JVM 的 code cache、V8 的指针压缩、CoreCLR 的 GC 段、Go 的 arena），
> 实测 `RLIMIT_AS` 给到 2 GB 都起不来。它们改用各自的内存参数限制真实占用，
> 超限时分别抛 `OutOfMemoryError` / `OutOfMemoryException` / `JavaScript heap out of memory`，
> 评测器识别这些特征后判 `MLE`。Go 的 `GOMEMLIMIT` 是软限制，只能压 GC 频率，
> **不保证**触发 `MLE`。

各语言的默认限制（时间/内存/编译超时）都在 [`scripts/lang_spec.py`](scripts/lang_spec.py) 的
`SUPPORTED[lang]["limits"]` 里，题目可以在 `meta.yml` 覆盖。

---

## 快速开始

### 本地评测

```bash
# 1) 依赖：解析 meta.yml 需要 pyyaml（所有语言都一样；缺了会忽略 meta.yml）
pip install pyyaml

# 2) 克隆私有题目库到 problems/（需要该仓库的访问权限）
git clone https://github.com/QWCIF/qwoi-problems.git problems
#    没有访问权限时，也可以把 --problems 指向任意一份本地题库副本

# 3) 准备一份源码
cat > /tmp/main.cpp <<'EOF'
#include <iostream>
int main() {
    int n; std::cin >> n;
    long long s = 0, x;
    for (int i = 0; i < n; i++) { std::cin >> x; s += x; }
    std::cout << s << "\n";
}
EOF

# 4) 评测
python scripts/run_tests.py \
  --lang cpp \
  --task TEST \
  --player alice \
  --source /tmp/main.cpp \
  --out out/result.json
```

结果同时写入 `out/result.json` 并打印到终端。

### Python 提交

```bash
python scripts/run_tests.py --lang py --task TEST --player alice --source /tmp/main.py
```

### 其他语言

只换 `--lang` 和源文件即可（Java 要求 `public class Main`）：

```bash
python scripts/run_tests.py --lang c       --task TEST --player alice --source /tmp/main.c
python scripts/run_tests.py --lang cpp14   --task TEST --player alice --source /tmp/main14.cpp
python scripts/run_tests.py --lang java    --task TEST --player alice --source /tmp/Main.java
python scripts/run_tests.py --lang rust    --task TEST --player alice --source /tmp/main.rs
python scripts/run_tests.py --lang go      --task TEST --player alice --source /tmp/main.go
python scripts/run_tests.py --lang js      --task TEST --player alice --source /tmp/main.js
python scripts/run_tests.py --lang cs      --task TEST --player alice --source /tmp/main.cs
python scripts/run_tests.py --lang php     --task TEST --player alice --source /tmp/main.php
python scripts/run_tests.py --lang rb      --task TEST --player alice --source /tmp/main.rb
```

### 允许联网（调试用）

默认断网。调试需要联网时：

```bash
python scripts/run_tests.py --lang cpp --task TEST --player alice \
  --source /tmp/main.cpp --allow-network
```

---

## 命令行参数

| 参数 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--lang` | ✅ | — | `c` / `cpp14` / `cpp` / `py` / `java` / `rust` / `go` / `js` / `cs` / `php` / `rb`（取自 `lang_spec.SUPPORTED`） |
| `--task` | ✅ | — | 题目名，`[A-Za-z0-9_-]`；解析为 `problems/<lang>/<task>`，不存在时回退到 `problems/<task>` |
| `--player` | ✅ | — | 选手名，`[A-Za-z0-9_-]` |
| `--source` | ✅ | — | 提交源码路径 |
| `--out` | ❌ | `out/result.json` | 结果 JSON 输出路径（目录会自动创建） |
| `--problems` | ❌ | `problems` | 题目根目录 |
| `--allow-network` | ❌ | 关闭 | 允许网络访问；不加则用 `unshare -n -r` 断网 |

查看帮助：

```bash
python scripts/run_tests.py --help
```

---

## 配置系统

### 优先级

同一个配置项（例如 `tle_ms`）按下面的顺序取第一个存在的值：

| 层级 | 位置 | 说明 |
| --- | --- | --- |
| 1（最高） | `problems/<lang>/<TASK>/meta.yml`（回退语言别名目录，最后 `problems/<TASK>/meta.yml`） | 题目配置。语言专属写法 > 全局写法 |
| 2 | `scripts/lang_spec.py` → `SUPPORTED[lang]["limits"]` | 语言级默认值 |
| 3（最低） | `scripts/lang_spec.py` 末尾 `DEFAULT_*` | 代码保底，缺失 `meta.yml` 或未安装 pyyaml 时生效 |

在题目配置内部，语言的解析顺序是：

1. `limits.<lang>.<key>`（最具体）
2. `<key>: {<lang>: 值}`
3. `<key>: 值`（对没有单独指定的语言生效）

### meta.yml 支持的键

| 键 | 类型 | 含义 | 代码保底 |
| --- | --- | --- | --- |
| `title` | str | 题目标题（仅信息性） | — |
| `points` | int | 该题总分 | `DEFAULT_POINTS = 100` |
| `tle_ms` | int | 时间限制（毫秒，按 wall clock 判定） | `DEFAULT_TLE_MS = 1000` |
| `ml_mb` | int | 内存限制（MB，`RLIMIT_AS`） | `DEFAULT_ML_MB = 256` |
| `compile_tle` | int | 编译超时（秒） | `DEFAULT_COMPILE_TLE = 30` |
| `fsize_mb` | int | 单文件写入上限（MB），**0 = 不限制** | `DEFAULT_FSIZE_MB = 0` |
| `nproc` | int | 进程/线程数上限，**0 = 不限制** | `DEFAULT_NPROC = 0` |
| `compare` | str | 比对模式：`full` / `normalize` / `line_by_line` / `token` | `DEFAULT_COMPARE = "normalize"` |
| `checker` / `spj` | str | SPJ 自定义 checker 源文件，相对题目目录；配置后忽略 `compare`（见 [SPJ / 自定义 checker](#spj--自定义-checker)） | — |
| `checker_tle_ms` / `spj_tle_ms` | int | checker 单次运行超时（毫秒） | `DEFAULT_CHECKER_TLE_MS = 10000` |
| `checker_compile_tle` | int | checker 编译超时（秒），缺省沿用 `compile_tle` | 同 `compile_tle` |
| `io` | str | I/O 模式：`stdio`（标准输入输出）/ `file`（OI 式文件读写） | `DEFAULT_IO = "stdio"` |
| `io_name` | str | 文件模式的题目文件名（不含扩展名），缺省 = `task` 名小写 | — |
| `judge_mode` | str | `oi`（默认）/ `ioi`（子任务计分）/ `acm`（遇第一个非 AC 即停） | `DEFAULT_JUDGE_MODE = "oi"` |
| `stop_on_first` | bool | `judge_mode` 的等价单键写法：`true` = ACM，`false` = 跑满 | `false` |
| `subtasks` | list | 子任务定义，定义后自动按子任务计分（见[子任务](#子任务subtasks)） | — |
| `subtask_mode` | str | 子任务内计分方式：`per_test`（按测试点比例）/ `bundle`（全过才给） | `"per_test"` |
| `limits` | dict | 按语言分组的上述数值键 | — |

> 数值项都不接受负数语义上的特殊含义，`0` 只对 `fsize_mb` / `nproc` 表示“不设限”；
> `tle_ms` / `ml_mb` / `compile_tle` 为 0 时等价于去掉该限制（`ml_mb <= 0` 时不设置
> `RLIMIT_AS`）。

> `checker` / `spj` 与 `compare` 互斥：配置 checker 后仍会回显 `compare`，但不再参与判定。

### 示例 1：按语言分别限制（推荐）

```yaml
title: 序列求和
points: 100
limits:
  cpp:
    tle_ms: 1000
    ml_mb: 512
  py:
    tle_ms: 2000
    ml_mb: 256
compare: line_by_line
```

### 示例 2：全局 + 个别语言覆盖

```yaml
points: 100
tle_ms: 2000          # 两种语言都给 2 秒
ml_mb: 256
limits:
  cpp:
    ml_mb: 512        # C++ 单独放宽到 512 MB（优先级高于上面的全局值）
```

### 示例 3：字典写法（等价于 `limits`）

```yaml
tle_ms:
  cpp: 1000
  py: 2000
points: 100
```

### 示例 4：不加任何限制（调试 / 特殊题）

```yaml
points: 100
tle_ms: 10000
ml_mb: 0        # 不限制内存
fsize_mb: 0     # 不限制写盘
nproc: 0        # 不限制进程/线程
```

### 示例 5：OI 式文件读写

程序自己 `freopen("sum.in", "r", stdin)` / `freopen("sum.out", "w", stdout)`，
评测器负责把输入写成 `sum.in`、运行后读 `sum.out` 比对：

```yaml
title: 序列求和
points: 100
io: file
io_name: sum      # 不写则用 task 名小写，即题目目录名小写
compare: line_by_line
```

- 文件写在本次评测的临时工作目录里，程序的工作目录就是它，直接用相对文件名即可。
- 运行前会先删掉上一次留下的 `sum.out`；程序没生成 `sum.out` 时按**空输出**比对，
  并在 `warnings` 里提示（避免“没写文件”被静默当成 0 分 WA 而查不出原因）。
- `io: stdio`（默认）就是常规的标准输入输出，程序从 stdin 读、往 stdout 写。

### 示例 6：IOI 子任务计分

```yaml
points: 100
compare: line_by_line
subtasks:
  - id: 1
    points: 30
    tests: ["1", "2"]        # 用例基名（不含 .in），支持通配符 "1*"
  - id: 2
    points: 70
    tests: ["3", "4", "5"]
```

默认按测试点比例给分：子任务 1 有 2 个点、值 30 分，过 1 个得 15 分。
上面的例子中用例 2 错、其余全对 → `score = 85.0`（子任务 1 拿 1/2，子任务 2 满分）。
写了 `subtasks` 会自动跑满全部测试点。想用标准 IOI 的「全过才给分」，加
`subtask_mode: bundle`。细节见[子任务（subtasks）](#子任务subtasks)。

### 示例 7：ACM 赛制（遇错即停，省时间）

```yaml
points: 100
judge_mode: acm     # 等价于 stop_on_first: true
compare: line_by_line
```

默认已经是 `oi`（跑满全部测试点、按点给分，5 个点错 1 个 → `score = 80.0`）。
只有在题目里显式写 `acm` 才会遇错即停，适合本地调试时省时间，不建议用于正式比赛。

> `judge_mode` / `stop_on_first` 都支持按语言分别指定，例如 `stop_on_first: {py: true}`。

### 语言配置（`scripts/lang_spec.py`）

每种语言是一个字典，除 `limits` 外都可以省：

```python
"cpp": {
    "ext": ".cpp",                 # 源文件扩展名
    "compile_cmd": [...],          # 编译命令模板；None = 只做语法检查
    "run_cmd": ["{bin}"],          # 运行命令模板
    "limits": {                    # 第 2 层配置（题目未指定时生效）
        "tle_ms": 1000,
        "ml_mb": 256,
        "compile_tle": 30,
        "fsize_mb": 0,
        "nproc": 0,
    },
}
```

命令模板支持的占位符：

| 占位符 | 含义 |
| --- | --- |
| `{src}` | 源文件绝对路径 |
| `{bin}` | 编译产物绝对路径（`<workdir>/main`） |
| `{workdir}` | 本次评测的临时工作目录 |
| `{ml_mb}` | 本次生效的内存限制（MB） |
| `{mem_opt}` | 展开为 0 或 1 个参数，取自 `mem_flag`（`ml_mb > 0` 时才展开） |

可选字段：

| 字段 | 作用 |
| --- | --- |
| `src_name` | 固定源文件名，默认 `main{ext}`。Java 必须 `Main.java` |
| `aux_files` | 编译前写入工作目录的附加文件，内容支持 `{tfm}` / `{workdir}`（C# 的 `.csproj` 用它） |
| `mem_flag` | `{mem_opt}` 展开的模板，如 `-Xmx{ml_mb}m` |
| `env` | 运行时追加的环境变量，值支持 `{ml_mb}` 与 `{ml_mb_hex}`；依赖内存的变量在 `ml_mb <= 0` 时不会设置 |
| `rlimit_as` | 是否施加 `RLIMIT_AS`，默认 `True`。JVM / .NET / Go / V8 必须设 `False` |

`compile_cmd = None` 表示该语言不需要编译（如 Python，只做语法检查）。

### 新增一门语言

1. 在 `SUPPORTED` 里加一项，填 `ext` / `compile_cmd` / `run_cmd` / `limits`
   （需要的话再补 `src_name` / `aux_files` / `mem_flag` / `env` / `rlimit_as`）。
2. 在 `.github/workflows/judge.yml` 的 `Prepare source` 步骤里，`case "$LANG_TYPE"` 增加分支，
   把扩展名对应上（`--lang` 的取值直接用 `SUPPORTED` 的键）。
3. 如果 runner 镜像里没有这套工具链，再加一个 `setup-*` 步骤
   （参考已有的 `Setup Java` / `Setup .NET`，都带 `if: github.event.client_payload.lang == '...'`）。
4. 本地跑一次 `--lang <新语言> --task TEST` 验证；注意 `PATH` 是继承宿主的，
   本地装在 `~/.cargo/bin`、`~/.nvm/...` 之类的工具也能找到。

> runner 镜像（ubuntu-latest）自带：gcc/g++、Python、Node、PHP、Ruby、Go、Rust；
> Java 与 .NET 由工作流里的 `setup-java` / `setup-dotnet` 安装。

---

## 子任务（subtasks）

在 `meta.yml` 里写 `subtasks` 即可，评测器会自动切到 `ioi` 赛制并跑满全部测试点。
子任务内部有两种给分方式，用 `subtask_mode` 选择：

| `subtask_mode` | 规则 | 例子（子任务 30 分 / 2 个测试点） |
| --- | --- | --- |
| `per_test`（默认） | 按通过的测试点比例给分 | 过 1 个点 → 15 分；全过 → 30 分 |
| `bundle` | 标准 IOI 捆绑：全部 AC 才给满分，否则 0 分 | 过 1 个点 → 0 分；全过 → 30 分 |

```yaml
points: 100              # 建议等于各子任务 points 之和
compare: line_by_line
# subtask_mode: per_test # 默认；改成 bundle 就是标准 IOI 捆绑式
subtasks:
  - id: 1                # 可省略，默认按顺序编号
    points: 30
    tests: ["1", "2"]    # 用例基名（不含 .in）
  - id: 2
    points: 70
    tests: ["3", "4", "5"]
```

默认 `per_test` 下的计分：

| 场景 | 结果 |
| --- | --- |
| 5 个点全对 | `score = 100.0` |
| 用例 2 错、其余全对 | `score = 85.0`：子任务 1 过 1/2 → 15，子任务 2 拿满 70 |
| 用例 4 错、其余全对 | `score = 76.67`：子任务 1 拿满 30，子任务 2 过 2/3 → 46.67 |
| 用例 5 没被任何子任务覆盖 | 照跑、照报，但**不计分**，`warnings` 会提示 |

同一套数据加 `subtask_mode: bundle` 后，前两种场景分别变成 `70.0` 和 `30.0`。

`result.json` 里多出 `subtasks[]`，形如：

```json
"subtasks": [
  { "id": 1, "points": 30.0, "score": 15.0, "verdict": "WA", "passed": 1, "total": 2, "tests": ["1", "2"] },
  { "id": 2, "points": 70.0, "score": 70.0, "verdict": "AC", "passed": 3, "total": 3, "tests": ["3", "4", "5"] }
]
```

每个测试点条目会带上 `"subtask": 1` 方便前端分组；子任务模式下逐点 `score` 恒为 0，
分数只记在子任务上（`subtasks[].score`，`passed` / `total` 是子任务内的过点数）。
规则细节：

- `tests` 里的名字支持 `fnmatch` 通配符，如 `"1*"`、`"[12]"`、`"*"`。
- `points` 可省略；省略时把「总分 − 其他子任务已占分数」在缺省项之间平分。
- 引用了不存在的用例、用例被多个子任务重复引用、用例未覆盖、子任务总分与 `points`
  不一致，都会写进 `warnings`，评测照常进行。
- 子任务之间没有依赖关系（IOI 本身也没有），各自独立结算。
- `subtasks` 只支持题目级（全局），不支持按语言分别定义；语言差异用 `limits.<lang>` 表达。
- 不写 `subtasks` 时是全局按点计分（`judge_mode: oi`）；写了 `subtasks` 就按子任务权重计分。

> 也可以把一个子任务的所有测试点合并成一个大 `.in`/`.ans` 来"模拟"子任务，但那样
> 会丢掉部分分、出错时也不好定位。评测器已经原生支持 `subtasks`，推荐直接用。

---

## SPJ / 自定义 checker

有些题的答案不唯一（最短路有多条、构造题任意合法解），逐字节比对会误判。配置
`checker:`（别名 `spj:`）后，评测器在选手程序正常结束（`OK`）之后调用题库作者提供的
checker，由它决定 AC / WA / 部分分。

> 配置了 checker 就**忽略 `compare`**：`result.json` 里 `limits.compare` 仍照常回显，
> 但不再参与判定。没配置 checker 时行为与以前完全一致。

### 配置写法

```yaml
# problems/<TASK>/meta.yml
points: 100
checker: checker.cpp        # 相对题目目录；也支持别名 spj: checker.cpp
checker_tle_ms: 5000        # 可选，checker 单次运行超时（毫秒），默认 10000
checker_compile_tle: 30     # 可选，checker 编译超时（秒），默认沿用 compile_tle
```

| 键 | 类型 | 含义 |
| --- | --- | --- |
| `checker` / `spj` | str | checker 源文件，**相对题目目录**（如 `checker.cpp`、`judge/checker.py`） |
| `checker_tle_ms` / `spj_tle_ms` | int | checker 单次运行超时，默认 `10000` |
| `checker_compile_tle` | int | checker 编译超时，缺省沿用 `compile_tle`（默认 30 秒） |

支持的类型（按扩展名；其它扩展名直接 `IE: 不支持的 checker 类型: .xxx`）：

| 扩展名 | 处理 |
| --- | --- |
| `.cpp` / `.cc` / `.cxx` | `g++ -O2 -std=c++17 -pipe -I <题目目录> -o <workdir>/checker <checker>` |
| `.c` | `gcc -O2 -std=c17 -pipe -I <题目目录> -o <workdir>/checker <checker>` |
| `.py` | 先做语法检查（语法错误 → `IE`），再用评测器当前的 Python 解释器运行 |

checker 路径必须**相对题目目录**、且 `os.path.realpath` 解析后仍在题目目录内：
绝对路径、包含 `..`、符号链接逃逸一律 `IE`（`compile_msg` 写明原因）；文件不存在同样 `IE`。

### 调用协议（与 testlib 一致）

```text
<checker>  <输入文件>  <选手输出文件>  <答案文件>
```

- 三个参数都是绝对路径，依次是 `tests/<name>.in`、本次 stdout 的**原始字节**副本
  （`<workdir>/checker-out-<name>.txt`）、`tests/<name>.ans`（缺失时传一个空文件）。
- cwd 是本次评测的临时工作目录；环境与选手程序相同（`_clean_env`），但**不套 `unshare`**
  —— checker 是题库作者提供的可信代码，testlib 也不需要网络。
- 只在选手程序正常结束（`OK`）时运行；`TLE` / `MLE` / `RE` 不运行 checker。
- checker 的 stdout+stderr 合并、strip、截断到 500 字符后写进该测试点的 `checker_msg`。

### 退出码语义

| 退出码 | 判定 | 说明 |
| --- | --- | --- |
| `0` | `AC` | 得分 = 该测试点满分 |
| `1` | `WA` | 答案错误 |
| `2` | `WA` | 格式错误；qwoi 没有 `PE`，仍记 `WA`，checker 消息保留在 `checker_msg` |
| `7` | `WA` + 部分分 | 从输出里解析 `points <数字>`（也接受第一行第一个浮点数），clamp 到 `[0, 单点满分]`；等于满分则记 `AC` |
| 其它非零 / 被信号杀 / 超时 | `IE` | checker 自身故障；该点判 `IE` 后**立即停止**，不再跑后续测试点 |

部分分只影响 `oi` 模式的 `score`。`subtasks` 模式下子任务按 AC 测试点计数，部分分无法
折算，按 0 分处理并在 `warnings` 里提示一次「SPJ 部分分在子任务模式下不生效」。

### 示例 1：不依赖 testlib 的 C++ checker

```cpp
// problems/<TASK>/checker.cpp
#include <bits/stdc++.h>
using namespace std;

static vector<string> tokens(const char* path) {
    ifstream f(path);
    vector<string> v;
    string s;
    while (f >> s) v.push_back(s);
    return v;
}

int main(int argc, char** argv) {
    if (argc < 4) {                     // 参数不足 = checker 自己配置错了
        cerr << "usage: checker <input> <output> <answer>\n";
        return 3;                       // 非 0/1/2/7 → IE
    }
    if (tokens(argv[2]) == tokens(argv[3])) return 0;
    cerr << "wrong answer: tokens differ\n";
    return 1;
}
```

```yaml
# problems/<TASK>/meta.yml
points: 100
checker: checker.cpp
```

### 示例 2：Python checker

Python checker 不需要编译，把 `checker.py` 放在题目目录即可：

```python
# problems/<TASK>/checker.py
import sys

def tokens(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read().split()

if tokens(sys.argv[2]) == tokens(sys.argv[3]):
    sys.exit(0)          # AC
print("wrong answer: tokens differ", file=sys.stderr)
sys.exit(1)              # WA
```

```yaml
points: 100
checker: checker.py
checker_tle_ms: 3000
```

### testlib 兼容说明

标准 testlib checker 的 `#include "testlib.h"` 可以直接用：把 `testlib.h` 放在**题目目录**，
评测器编译 checker 时会带上 `-I <题目目录>`。**不要**把 `testlib.h` 复制进本仓库（许可证原因）。

```cpp
// problems/<TASK>/checker.cpp
#include "testlib.h"
int main(int argc, char* argv[]) {
    registerTestlibCmd(argc, argv);
    long long got = ouf.readLong();
    long long want = ans.readLong();
    if (got != want) quitf(_wa, "expected %lld, found %lld", want, got);
    quitf(_ok, "ok");
}
```

testlib 的退出码（`_ok`=0、`_wa`=1、`_pe`=2、`_fail`=3、`_points`=7）与上面的语义一致；
`_points` 的部分分同样只支持 `oi` 模式。testlib 的 `quitf` 消息会进 `checker_msg`。

### 结果字段

```json
{
  "verdict": "WA",
  "score": 30.0,
  "checker": { "path": "checker.cpp", "type": "cpp", "tle_ms": 10000 },
  "limits": {
    "tle_ms": 1000,
    "ml_mb": 256,
    "compile_tle": 30,
    "fsize_mb": 0,
    "nproc": 0,
    "compare": "normalize",
    "checker": "checker.cpp"
  },
  "tests": [
    {
      "name": "1",
      "verdict": "WA",
      "score": 30.0,
      "time_ms": 3,
      "mem_kb": 3120,
      "signal": 0,
      "checker_msg": "points 30"
    }
  ]
}
```

- 顶层 `checker`：没配置时是 `{}`；配置后含 `path` / `type` / `tle_ms`。
- `limits.checker`：仅在配置了 checker 时出现，回显相对路径。
- `tests[].checker_msg`：仅 checker 模式下的**非 AC** 测试点带此字段。
- checker 编译失败时顶层 `verdict` 为 `IE`、`compile_msg` 以 `checker 编译失败:` 开头，
  `tests` 为空（**不是 `CE`**：`CE` 是选手代码的错）。

### 排错

| 症状 | 排查 |
| --- | --- |
| `IE: checker 文件不存在` | `checker` 相对题目目录写，确认题库里真的有这个文件 |
| `IE: checker 路径...` | 不能用绝对路径、`..`，也不能用指向题目目录外的符号链接 |
| `IE: 不支持的 checker 类型: .xxx` | 只支持 `.cpp` / `.cc` / `.cxx` / `.c` / `.py` |
| `checker 编译失败` | 看 `compile_msg`；testlib checker 记得把 `testlib.h` 放题目目录 |
| `IE: checker 执行超时` | 调大 `checker_tle_ms`；checker 自身死循环也会这样 |
| checker 判 `WA` 但看起来对 | 参数顺序是 `<input> <output> <answer>`；选手输出按原始字节落盘 |
| checker 退出码 7 但 `score` 是 0 | `subtasks` 模式不支持部分分，看 `warnings` |

---

## 新增一道题

下面以题目 `SUM`（读入 `n` 和 `n` 个整数，输出它们的和）为例，走一遍完整流程。
题目数据在私有库 `QWCIF/qwoi-problems` 里编辑，改完提交到该仓库；本地把它克隆在
`problems/`，下面的路径都相对这个目录。

### 1. 建目录

`<TASK>` 只能用 `[A-Za-z0-9_-]`。数据有两种放法，评测器**先找语言目录、再找语言别名目录
（`cpp14` ↔ `cpp`、`py` ↔ `python3`）、最后回退到共用目录**：

```bash
# 推荐：所有语言共用一套数据
mkdir -p problems/SUM/tests

# 可选：某门语言要单独一套数据（同名键会覆盖共用 meta.yml）
mkdir -p problems/cpp/SUM/tests
```

共用目录的好处是 11 种语言只维护一份用例；只有确实需要给某门语言不同的限制或不同的
测试数据时，才建 `problems/<lang>/<TASK>/`。

实际用的是哪份目录会写进 `result.json` 的 `problem_dir` 字段，不用猜。

### 2. 放用例

```
problems/SUM/tests/
├── 1.in      # 输入
├── 1.ans     # 期望输出
├── 2.in
└── 2.ans
```

```bash
cat > problems/SUM/tests/1.in <<'EOF'
5
1 2 3 4 5
EOF
cat > problems/SUM/tests/1.ans <<'EOF'
15
EOF

printf '3\n-1 0 1\n'   > problems/SUM/tests/2.in
printf '0\n'            > problems/SUM/tests/2.ans
```

规则：

- 只看 `*.in`，同名 `.ans` 是期望输出（**缺失 = 空答案**，容易误判 `AC`，正式题务必建）。
- 用例顺序是 **文件名字典序**（`sorted()`），所以 `1, 10, 2, 3` 会按 `1, 10, 2, 3` 执行。
  想按数字顺序就补零：`01.in` `02.in` `10.in`；文件后缀不是 `.in` 的会被忽略。
- 默认跑满全部测试点、按点给分；要标准 IOI 子任务计分就写 `subtasks`；
  只有想省时间时才写 `judge_mode: acm`（遇错即停）。
- 每题至少一个 `.in`，否则 `IE: 没有找到测试用例`。

### 3. 写 `meta.yml`（可选）

最小可用版本是什么都不写（全靠语言默认：C/C++ 1s / 256MB，Java、C# 3s / 512MB，其余 2s 左右，`points` 100，`compare` `normalize`）。推荐至少写清限制：

```yaml
# problems/SUM/meta.yml
title: 序列求和
points: 100
compare: line_by_line
limits:
  cpp:
    tle_ms: 1000
    ml_mb: 512
```

各键含义见 [meta.yml 支持的键](#metayml-支持的键)，优先级见 [配置系统](#配置系统)。两个常见选择：

- 输出可能有多种合法写法 → 用 `token`（按空白切词比较）或 `line_by_line`。
- Python 常数太紧 → 在 `limits.py` 下单独放大 `tle_ms`，而不是把全局值调到两者都离谱。
- Java / C# 启动慢 → 它们的时间限制默认已经是 3s，按需再在 `limits.java` 下放宽。

### 4. 本地验证

```bash
# 选手答案
cat > /tmp/sum.cpp <<'EOF'
#include <bits/stdc++.h>
int main() {
    long long n, x, s = 0;
    std::cin >> n;
    for (int i = 0; i < n; i++) { std::cin >> x; s += x; }
    std::cout << s << "\n";
}
EOF

# 跑一次
python scripts/run_tests.py --lang cpp --task SUM --player alice \
  --source /tmp/sum.cpp --out out/sum.json
```

看三件事：`verdict` 是不是 `AC`；`limits` 回显的是不是你写的值（优先级没写错）；
`tests[*].time_ms` 离 `tle_ms` 远不远。

Python 也走一遍（同一题得在 `problems/py/SUM/` 也有目录）：

```bash
printf 'import sys\nd=sys.stdin.read().split()\nn=int(d[0])\nprint(sum(int(x) for x in d[1:1+n]))\n' > /tmp/sum.py
python scripts/run_tests.py --lang py --task SUM --player alice \
  --source /tmp/sum.py --out out/sum_py.json
```

再用错答案确认用例真能判错（否则可能是 `.ans` 没写或比对过宽）：

```bash
echo 'int main(){}' > /tmp/wrong.cpp
python scripts/run_tests.py --lang cpp --task SUM --player bob \
  --source /tmp/wrong.cpp --out out/wrong.json   # 期望 WA
```

### 5. 提交到线上触发一次

```bash
SRC=$(base64 -w0 /tmp/sum.cpp)
cat > p.json <<EOF
{"event_type":"judge","client_payload":{"lang":"cpp","task":"SUM","player":"alice","source_content":"$SRC"}}
EOF
gh api repos/<owner>/qwoi/dispatches --method POST --input p.json
gh run list --repo <owner>/qwoi --workflow judge.yml --limit 1
```

下载产物并核对 `result.json`，见 [获取评测结果的所有方式](#获取评测结果的所有方式)。

### 检查清单

- [ ] 目录是 `problems/<TASK>/tests/` 或 `problems/<lang>/<TASK>/tests/`，不是 `.../data/`
- [ ] 每个 `N.in` 都有 `N.ans`（空答案会误判 `AC`）
- [ ] 用例名位数统一（`01/02/10`），避免字典序打乱顺序
- [ ] `meta.yml` 里的语言键与 `SUPPORTED` 一致（`cpp` / `cpp14` / `c` / `java`…，不是 `c++`）
- [ ] 用了 `io: file` 的话，程序的读写文件名与 `io_name` 一致
- [ ] 要按子任务给部分分就写 `subtasks`，且各子任务 `points` 之和与 `points` 一致
- [ ] 用了 SPJ 的话，`checker` 路径在题目目录内、扩展名受支持，并用对/错两份输出各验一次
- [ ] 只在本地调试、想省时间时才写 `judge_mode: acm`
- [ ] 本地用错误答案跑出过 `WA`，确认判题真的在检查输出
- [ ] 本地 `limits` 回显与预期一致；CI 上再跑一次确认（本地没有 `unshare` 时是降级模式）

---

## 判定结果<a id="jump"></a>

> 计分与赛制：`verdict` 只表示“第一个非 AC 用例的失败类型”，得分看 `score`、`tests[]`
> 和 `subtasks[]`。默认 `oi` 跑满全部测试点（5 个点错 1 个 → `score = 80.0`）；
> 写了 `subtasks` 按子任务计分（默认按通过的测试点比例）；`judge_mode: acm` 才会遇错即停。

### verdict 一览

| 判定 | 含义 | 触发条件 |
| --- | --- | --- |
| `AC` | 通过 | 所有用例输出匹配 |
| `WA` | 答案错误 | 程序正常退出但输出与 `.ans` 不匹配；或配置了 checker 且 checker 返回 1/2/7（非满分） |
| `TLE` | 超时 | CPU 时间超限（`SIGXCPU`/`SIGALRM`）**或** wall clock 超限 |
| `MLE` | 内存超限 | `SIGKILL`，或 stderr 命中内存报错特征（`bad_alloc` / `MemoryError` / …） |
| `RE` | 运行错误 | 非零退出码 / 其他信号（段错误、`SIGABRT` 等） |
| `CE` | 编译错误 | 编译失败或语法错误，`compile_msg` 带编译器输出 |
| `IE` | 内部错误 | 语言不支持、参数非法、题目/用例目录缺失、checker 编译/运行故障等 |

### 与洛谷状态对照

洛谷（以及多数 OJ）的状态全集是 AC / CE / PC / WA / RE / TLE / MLE / OLE / UKE，
本评测器的对应关系如下：

| 洛谷状态 | 本评测器 | 说明 |
| --- | --- | --- |
| AC | `AC` | 所有用例输出匹配 |
| CE | `CE` | 编译失败，或编译用时超 `compile_tle`（`compile_msg` 写“编译超时”） |
| WA | `WA` | 输出不匹配；输出不是合法 UTF-8 也走 `WA`（附 `warnings`），不会被吞成空串误判 `AC` |
| RE | `RE` | 非零退出，或除 `SIGXCPU`/`SIGALRM`/`SIGKILL` 之外的信号（段错误、`SIGABRT`、`SIGXFSZ` 等） |
| TLE | `TLE` | `SIGXCPU`/`SIGALRM`，或 wall clock 超过 `tle_ms` |
| MLE | `MLE` | `SIGKILL`，或非正常退出且 stderr 命中 `bad_alloc`/`MemoryError` 等特征 |
| OLE | **无** | 没有输出上限：写 64 MB 也只会判 `WA`（实测 90 ms）。需要 OLE 时要自行改读循环加计数 |
| PC | **无** | 部分分只体现在 `score`（如 4 例 90 分错 1 例 → `score=22.5`），`verdict` 仍是 `WA`；标准 IOI 子任务部分分用 `subtasks` |
| UKE | **无** | 用 `IE` 代替：评测侧故障（题目/用例目录缺失、语言不支持、编译流程异常、缺工具链等）一律 `IE` |

反过来，`IE` 是洛谷没有的状态，用来区分“选手的错”和“评测器/题目配置的错”。
另：部分 OJ 的 `PE`（格式错误）这里也没有，空白与换行差异已由 `normalize`/`line_by_line`/`token` 吸收。

### 时间判定细节

- **CPU 时间**：`RLIMIT_CPU = ceil(tle_ms / 1000)` 秒，超限收到 `SIGXCPU` → `TLE`。
- **Wall clock**：`subprocess` 超时设为 `tle_ms / 1000` 秒，到点强杀 → `TLE`；
  程序正常结束但实测 `time_ms > tle_ms` 也判 `TLE`（覆盖 `sleep`、阻塞 I/O 这类不耗 CPU 的等待）。
- 因此 `time_ms` 不会出现“超过限制但判 AC”的情况。

### 内存判定细节

`RLIMIT_AS` 超限时进程通常拿到 `std::bad_alloc`（C++）或 `MemoryError`（Python），
表现为 `SIGABRT` 或非零退出；被内核 OOM killer 选中时则是 `SIGKILL`。
两种情况都判 `MLE`，不会误报成 `RE`；判定 `MLE` 要求进程非正常退出，
正常结束只在 stderr 里提到这些词不会被误判。

实测峰值内存记在 `result.json` 的 `max_mem_kb` / `tests[].mem_kb`（`ru_maxrss`，单位 KB），
只作展示与排查用，不参与判定；非 POSIX 平台没有这个数据，记为 `null`。

### 输出比对

| 模式 | 规则 |
| --- | --- |
| `full` | 逐字节一致 |
| `normalize`（默认） | 去掉每行行尾空白 + 去掉末尾空行 |
| `line_by_line` | 逐行比较，行内连续空白折叠为一个空格，去掉末尾空行 |
| `token` | 按空白切词后逐 token 比较（忽略所有换行/空格差异） |

匹配是忽略 `\r\n` 与 `\n` 差异的（按行切分后再比较）。编码统一按 UTF-8 处理：
答案或输出含非法字节时按替换字符比较并写入 `warnings`，既不会崩评测，也不会把乱码当成空输出。

> 配置了 `checker:` / `spj:` 时本节整体不生效，判定改由 checker 的退出码决定，
> `compare` 只在 `limits` 里回显。

---

## 资源限制与网络隔离

所有限制都在子进程 `exec` 前通过 `preexec_fn` 设置，随题目配置变化：

| 限制 | 实现 | 默认 | 不限制的方式 |
| --- | --- | --- | --- |
| CPU 时间 | `RLIMIT_CPU` | `tle_ms` | 设很大的 `tle_ms` |
| 内存 | `RLIMIT_AS` | 256 MB | `ml_mb: 0` |
| 单文件写入 | `RLIMIT_FSIZE` | 不限制 | `fsize_mb: 0`（默认） |
| 进程/线程数 | `RLIMIT_NPROC` | 不限制 | `nproc: 0`（默认） |
| 核心转储 | `RLIMIT_CORE` | 0 | 固定关闭 |

> 系统默认不额外限制进程数，因此 `std::thread`、`multiprocessing`、`fork` 都能正常使用；
> 需要防 fork 炸弹时在题目配置里设 `nproc`，但要设得足够大（建议 ≥ 256）：`RLIMIT_NPROC`
> 统计的是 **整个 UID 已有的进程数**，设成个位数会连求解程序自己的线程一起锁死，实测见
> [实测能力边界](#进程与文件)。

### 断网

- 运行命令会被包成 `unshare -n -r <cmd>`：新建无网络接口的 network namespace。
- 可用性在评测开始时检测；不可用则降级运行，并在 `result.json` 的 `warnings` 里给出原因，
  `network_disabled` 为 `false`。
- Ubuntu 24.04 默认用 AppArmor 限制非特权 user namespace，会让 `unshare -n -r` 直接失败。
  `.github/workflows/judge.yml` 里因此有一步：

  ```bash
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0 || true
  unshare -n -r true     # 失败则整个 job 失败，不会带着网络去评测
  ```

- 本地/其他机器上如果同样被限制，可手动执行上面的 `sysctl`（需要 root）。

### 本地 Windows 说明

`preexec_fn` 与 `resource` 是 POSIX 专有接口，Windows 上 `run_one` 会返回 `IE`
（`preexec_fn is not supported on Windows platforms`）。Windows 本地只适合验证参数解析/
配置解析/输出比对；完整评测请在 Linux（或 GitHub Actions）上跑。

---

## 触发评测的所有方式

工作流监听 `repository_dispatch`，`event_type` 固定为 `judge`。

### client_payload 字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `lang` | ✅ | `c` / `cpp14` / `cpp` / `py` / `java` / `rust` / `go` / `js` / `cs` / `php` / `rb` |
| `task` | ✅ | 题目目录名 |
| `player` | ✅ | 选手名 |
| `source_content` | ✅ | **base64 编码**的源码（注意：不是 `source`） |
| `submission_id` | ❌ | 用于并发分组，缺省用 `run_id` |
| `issue_number` | ❌ | 填了就在该 Issue 下评论评测结果 |
| `problem_repo` | ❌ | 题目库，默认 `QWCIF/qwoi-problems` |
| `problem_ref` | ❌ | 题目库的分支或标签，默认 `main` |

> 工作流用仓库 secret `QWOI_PROBLEMS_TOKEN` 读取私有题目库；该 token 需要目标题目库的
> `Contents: Read` 权限。改了默认题库时记得同步这个 secret 的仓库访问范围。

### 方式 1：GitHub CLI

```bash
B64=$(base64 -w0 main.cpp)
gh api repos/<owner>/<repo>/dispatches --method POST \
  -f event_type=judge \
  -f client_payload[lang]=cpp \
  -f client_payload[task]=TEST \
  -f client_payload[player]=alice \
  -f client_payload[source_content]="$B64" \
  -f client_payload[submission_id]=sub_001
```

（`gh api --input file.json` 也可以，避免特殊字符转义问题。）

### 方式 2：curl

```bash
B64=$(base64 -w0 main.cpp)
curl -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/<owner>/<repo>/dispatches \
  -d "{\"event_type\":\"judge\",\"client_payload\":{
        \"lang\":\"cpp\",\"task\":\"TEST\",\"player\":\"alice\",
        \"source_content\":\"$B64\",\"submission_id\":\"sub_001\"}}"
```

成功返回 `204 No Content`。

### 方式 3：PowerShell

```powershell
$token  = "github_pat_xxx"
$repo   = "QWCIF/qwoi"
$code   = Get-Content -Raw -Encoding UTF8 .\main.cpp
$b64    = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($code))

$body = @{
  event_type     = "judge"
  client_payload = @{
    lang           = "cpp"
    task           = "TEST"
    player         = "alice"
    source_content = $b64
    submission_id  = "sub_001"
  }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/dispatches" `
  -Method Post -ContentType "application/json" `
  -Headers @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json" } `
  -Body $body
```

### 方式 4：Python

```python
import base64, json, os, urllib.request

src = open("main.cpp", encoding="utf-8").read()
payload = {
    "event_type": "judge",
    "client_payload": {
        "lang": "cpp",
        "task": "TEST",
        "player": "alice",
        "source_content": base64.b64encode(src.encode()).decode(),
        "submission_id": "sub_001",
    },
}
req = urllib.request.Request(
    "https://api.github.com/repos/<owner>/<repo>/dispatches",
    data=json.dumps(payload).encode(),
    headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    },
    method="POST",
)
print(urllib.request.urlopen(req).status)   # 204
```

### 方式 5：任意 HTTP 客户端

Postman / Insomnia / 自建后端 / 另一个 Actions 工作流，只要能发 HTTPS POST 都可以，
请求体同上。GitHub 网页界面**不支持**手动触发 `repository_dispatch`，
网页上只能在 Actions 列表里查看和重跑已有的运行。

### Token 权限

这里说的是**你自己调用 API 用的 token**（不是工作流内部的 `GITHUB_TOKEN`）。按要做的事选权限：

| 要做的事 | Fine-grained PAT | Classic PAT |
| --- | --- | --- |
| 触发评测（`POST /dispatches`） | **Contents: Read and write** | `repo`（私有库）/ `public_repo`（公开库） |
| 查看运行、下载 artifact（`GET /actions/runs`、`/artifacts`） | **Actions: Read-only** | 同上 |
| 取消 / 重跑运行（`POST /actions/runs/{id}/rerun`、`/cancel`） | **Actions: Read and write** | `repo` |
| `workflow_dispatch` 手动触发 | **Actions: Read and write** | `repo` + `workflow` |
| 推送到 `.github/workflows/` 下的文件 | **Workflows: Read and write** | `repo` + `workflow` |
| 在 issue 里回填结果 | **Issues: Read and write** | `repo` / `public_repo` |

**最小可用组合**（只触发 + 取结果）：

- Fine-grained：`Contents: Read and write` + `Actions: Read-only`，Repository access 选这个仓库。
- Classic：只勾 `repo`（公开库用 `public_repo` 就够）。

要顺手改并推送 `judge.yml` 的话，Fine-grained 再加 `Workflows: Read and write`，Classic 再加 `workflow`，
否则整个 push 会被拒绝（`refusing to allow ... without workflow scope`）。

`gh` CLI 用的是 `gh auth login` 拿到的 OAuth token，`gh auth status` 能看当前带的 scope；
缺权限时补授权：`gh auth refresh -s workflow`。

> 工作流里用的是 `GITHUB_TOKEN`，权限由 `judge.yml` 的 `permissions:` 声明
> （`contents: read` + `actions: write` + `issues: write`）。它只在那次运行内有效，
> 也不能用来在自己的脚本里发 `repository_dispatch`。

### 触发后如何定位这次运行

- `run-name`：`评测 <player> - <task> (#<run_number>)`
- 并发组：`judge-<submission_id>`（不同 `submission_id` 之间并行，相同则排队）
- 列表：`gh run list --workflow judge.yml --limit 5`

---

## 获取评测结果的所有方式

### 1. 本地 `result.json`

`--out` 指定的路径（默认 `out/result.json`），同时打印到 stdout。

### 2. 工作流 Artifact（推荐）

每次运行都会上传 `out/result.json`，名称：

```
result-<player>-<task>-<run_number>
```

获取方式：

```bash
# 找到最近一次运行
gh run list --workflow judge.yml --limit 1 --json databaseId,displayTitle

# 下载该运行的全部 artifact 到目录
gh run download <run_id> -D ./artifacts

# 只下载指定名字的 artifact
gh run download <run_id> -n result-alice-TEST-22 -D ./artifacts
```

网页：Actions → 选中运行 → 页面底部 **Artifacts** → 下载 zip。

API：

```bash
# 列出 artifact
curl -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>/artifacts

# 下载（返回 302，需要跟随重定向）
curl -L -H "Authorization: Bearer $TOKEN" -o result.zip \
  https://api.github.com/repos/<owner>/<repo>/actions/artifacts/<artifact_id>/zip
```

> artifact 保留 7 天（`retention-days: 7`）。

### 3. Job Summary

每次运行会在页面的 **Summary** 标签里贴出完整 `result.json`（```json 代码块），
不需要下载任何东西。也可用 API 读取：

```bash
curl -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>
# 然后在网页上看 summary，或读日志中的 "Summary" 步骤
```

### 4. 运行日志

```bash
gh run view <run_id> --log                 # 全部日志
gh run view <run_id> --log-failed          # 只失败步骤
gh run view <run_id> --log | grep 评测
```

评测器会把最终 JSON 也 `print` 到 stdout，所以日志里一定有完整结果。

### 5. 评论结果

若 `client_payload` 带 `issue_number`，工作流会用 `GITHUB_TOKEN` 在该 Issue 下评论：

```
✅ **alice** - TEST: AC (100.0 分) | 21.3 MB | Run #24
```

`VERDICT` 的 emoji 映射见 `judge.yml` 的 `Comment result` 步骤。

### 6. Actions API / Webhook / 第三方

```bash
# 运行状态与结论
curl -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>

# 某次运行的所有 job / step
curl -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>/jobs

# 最近的工作流运行
gh api repos/<owner>/<repo>/actions/workflows/judge.yml/runs
```

可以在仓库 Settings → Webhooks 里订阅 `workflow_run` 事件，把结果回调到自己的服务。

---

## result.json 字段

```json
{
  "player": "alice",
  "task": "TEST",
  "lang": "cpp",
  "verdict": "AC",
  "score": 100.0,
  "total_score": 100,
  "tests": [
    {
      "name": "1",
      "verdict": "AC",
      "score": 100.0,
      "time_ms": 3,
      "mem_kb": 3120,
      "signal": 0
    }
  ],
  "compile_msg": "",
  "time_ms": 3,
  "max_time_ms": 3,
  "max_mem_kb": 3120,
  "network_disabled": true,
  "warnings": [],
  "io": "stdio",
  "io_name": "",
  "judge_mode": "oi",
  "subtasks": [],
  "subtask_mode": "per_test",
  "problem_dir": "problems/TEST",
  "limits": {
    "tle_ms": 1000,
    "ml_mb": 512,
    "compile_tle": 30,
    "fsize_mb": 0,
    "nproc": 0,
    "compare": "line_by_line"
  },
  "checker": {}
}
```

| 字段 | 说明 |
| --- | --- |
| `verdict` | 最终判定（第一个非 AC 用例的判定，全 AC 则为 `AC`） |
| `score` / `total_score` | 已得分 / 满分 |
| `tests[]` | 已运行的用例（每个 `points / 用例数`） |
| `tests[].signal` | 终止信号编号，0 表示正常退出 |
| `compile_msg` | 编译/语法错误输出（`CE` 时） |
| `time_ms` / `max_time_ms` | 所有已运行用例耗时之和 / 最大单个用例耗时 |
| `max_mem_kb` / `tests[].mem_kb` | 峰值内存（KB，取 `ru_maxrss`）：所有用例的最大值 / 每个用例各自的值；非 POSIX 平台为 `null` |
| `network_disabled` | 本次是否真的断网 |
| `warnings` | 降级信息（如 `unshare` 不可用原因） |
| `io` / `io_name` | 本次生效的 I/O 模式；文件模式下 `io_name` 是题目文件名 |
| `judge_mode` | `oi`（默认，跑满按点计分）/ `ioi`（子任务计分）/ `acm`（遇错即停） |
| `subtask_mode` | 子任务内计分方式：`per_test` / `bundle` |
| `subtasks[]` | 子任务计分结果（`ioi` 时非空）：`id` / `points` / `score` / `verdict` / `passed` / `total` / `tests` |
| `tests[].subtask` | 该测试点所属的子任务 id（仅 `ioi` 模式） |
| `problem_dir` | 实际使用的题目目录（语言目录、语言别名目录或共用目录） |
| `limits` | **本次实际生效**的限制与比对模式，便于核对配置优先级；配置 SPJ 时多一个 `checker` 回显相对路径 |
| `checker` | SPJ checker 元信息：`path` / `type` / `tle_ms`；没有配置时为 `{}`（始终存在，老消费者可忽略） |
| `tests[].checker_msg` | checker 的 stdout+stderr（合并、strip、最多 500 字符）；仅 checker 模式下的非 AC 测试点带此字段 |

计分规则：

- **按点计分**（默认 `oi`）：`per_test_score = points / 用例数`，`score` 为已通过用例
  的分数之和；总分用未舍入的分值累加后再保留两位（100 分 3 个用例全对是 `100.0`
  而不是 `99.99`）。
- **子任务计分**（`ioi`）：每个子任务有自己的分值，`score` 为各子任务得分之和。
  子任务内部默认 `per_test`（过 k/n 个点拿 `points × k / n`），`subtask_mode: bundle`
  则是全过才拿满分；逐点 `score` 恒为 0，分数看 `subtasks[]`。
- **ACM**（`acm`）：遇第一个非 AC 用例即停，只结算已跑的测试点。

`verdict` 始终取**第一个**非 AC 用例的判定（全 AC 则为 `AC`）。

---

## 边界与已知行为

| 现象 | 原因 / 说明 |
| --- | --- |
| 空 `.ans` + 不输出的程序 → `AC` | `line_by_line`/`normalize` 会把空答案和空输出都规整为空列表。写调试用例时故意为之即可，正式题务必填答案 |
| `.ans` 缺失 → 按空答案比对 | 不报错，避免用例未准备好时整体 IE |
| 一个用例失败即中止 | 只在 `judge_mode: acm` 时；默认跑满全部测试点 |
| 子任务内错一个点 | 默认 `per_test` 按过点数比例给分；`subtask_mode: bundle` 才是全过才给 |
| Java / .NET / Go / Node 不受 `RLIMIT_AS` 约束 | 这些运行时启动就要预留数 GB 虚拟地址空间，改为 `-Xmx` / `DOTNET_GCHeapHardLimit` / `GOMEMLIMIT` / `--max-old-space-size`；Go 的是软限制，可能压不住 |
| `sleep` 也会 `TLE` | wall clock 判定生效，不再只看 CPU |
| 内存超限是 `MLE` 而非 `RE` | 通过 stderr 特征识别 `bad_alloc`/`MemoryError`，且要求进程非正常退出；正常退出只在 stderr 里提到这些词不会被误判 |
| 答案/输出不是合法 UTF-8 | 按替换字符比较并写进 `warnings`，既不会让评测崩溃，也不会把乱码吞成空串而误判 `AC` |
| 程序可以开线程/子进程 | 默认 `nproc: 0` 不限制；需要时在题目里设，注意下面的 per-UID 说明 |
| 写盘默认不限制 | `fsize_mb: 0`；共享 runner 资源有限，正式题建议设一个上限 |
| Windows 本地跑出 `IE` | `preexec_fn` 不可用（POSIX only） |
| 中文警告在 Windows 控制台乱码 | 控制台代码页问题，不影响 `result.json`（UTF-8） |
| `unshare` 不可用时只警告 | `network_disabled: false` + `warnings` 说明；CI 里已用前置步骤强制可断网 |
| 整个 job 15 分钟超时 | `timeout-minutes: 15`；用例过多或程序卡在无法杀掉的状态时会在这里被截断 |
| 子进程只能看到有限的环境变量 | `_clean_env()` 只给 `PATH`（继承宿主，工具链靠它定位）/ `HOME=TMPDIR=工作目录` / `LANG=C.UTF-8` 等，不继承 `GITHUB_TOKEN` 之类的变量 |
| Java 只能提交 `public class Main` | Java 要求公有类名与文件名一致，评测器把源文件固定存成 `Main.java` |
| 文件模式没写 `.out` | 按空输出比对并写进 `warnings`，不会静默消失 |
| 缺工具链 → `IE` 而不是 `CE` | 编译命令找不到可执行文件属于评测环境问题，`compile_msg` 会写明“编译器/解释器不存在” |
| C# 首次编译较慢 | `dotnet build` 单文件工程约 5~10 s（冷启动），`compile_tle` 默认 180 s |
| 答案分与总分的小差异 | `tests[].score` 按两位小数展示，总分用未舍入分值累加后再舍入 |
| SPJ 部分分（checker 退出码 7） | `oi` 模式计入 `score`（`verdict` 仍是 `WA`）；`subtasks` 模式按 0 分并只警告一次 |
| checker 故障（其它退出码 / 信号 / 超时） | 该点判 `IE` 并立即停止后续测试点，`warnings` 记录原因 |
| checker 编译失败 | 顶层 `IE`（不是 `CE`），`compile_msg` 以 `checker 编译失败:` 开头，`tests` 为空 |
| 配置了 SPJ 又写了 `compare` | `compare` 仍回显但被忽略，判定完全看 checker 退出码 |

---

## 实测能力边界

下面的数字都是在 `ubuntu-latest`（4 vCPU / 16 GB）上跑 `repository_dispatch` 实测得到的，
不是理论值。题目侧的限制都可以按 [配置优先级](#配置系统) 覆盖。

### 时间

| 场景 | 结果 |
| --- | --- |
| `sleep(0.95s)`，限制 1000 ms | `AC`，`time_ms = 954` |
| `sleep(0.99s)`，限制 1000 ms | `AC`，`time_ms = 1000`（判定用 `elapsed > tle_ms`，恰好等于限制算过） |
| `sleep(1.0s)`，限制 1000 ms | `TLE`，`time_ms ≈ 1004~1009` |
| 每秒约 1e9 次空循环，限制 1000 ms | `TLE`，`time_ms ≈ 1064` |
| 每个用例的计时 | 从 `fork/exec` 到进程退出的 wall clock，含 `unshare` 启动开销约 5~10 ms |

### 内存

`ml_mb` 是 **虚拟地址空间** 上限（`RLIMIT_AS`），程序本身的代码段和动态库都算在内，
所以实际可用的堆比 `ml_mb` 略小。

| 场景（`ml_mb: 512`） | 结果 |
| --- | --- |
| `vector` 申请 480 MB 并逐页触碰 | 通过（`WA` 只是因为输出不对），`time_ms ≈ 244` |
| `vector` 申请 512 MB 并逐页触碰 | `MLE`（`SIGABRT`，stderr 有 `bad_alloc`） |
| `vector` 申请 600 MB | `MLE`，`time_ms ≈ 50` |
| Python `bytearray(600 MB)` | `MLE`（`MemoryError` 或 `SIGKILL` 都能识别） |
| 多线程 | **线程栈也计入**：默认 8 MB/线程，`ml_mb: 512` 时约 50 个线程会撞上限；要开很多线程请调大 `ml_mb` 或直接用 `ml_mb: 0` |

### 进程与文件

| 场景 | 结果 |
| --- | --- |
| `nproc: 0`（默认）+ `std::thread` / `fork` | 正常，可以随意开 |
| `nproc: 8` + 50 线程 | **一个都建不起来**：`RLIMIT_NPROC` 是 **整个 UID 的进程/线程总数**，runner 上该 UID 已有进程，余量不够 |
| `nproc: 512` + 50 线程（`ml_mb: 0`） | 正常，50 个线程全建成 |
| `fsize_mb: 0`（默认）写 30 MB 文件 | 成功 |
| `fsize_mb: 1` 写 2 MB 文件 | `SIGXFSZ`（25）→ `RE`，`time_ms ≈ 97` |

> 结论：`nproc` 要限制就设一个明显大于 runner 已有进程数的值（如 256/512），
> 设成个位数会把求解程序一起锁死。

### 输入输出与比对

| 场景 | 结果 |
| --- | --- |
| 108 KB 的 `1.in`（两万个整数） | `AC`，`time_ms ≈ 7`（`subprocess` 并发读写，不会死锁） |
| 8.4 MB stdout | 正常比对，`WA`，`time_ms ≈ 21`（输出全量捕获在内存里） |
| 64 MB stdout | `WA`，`time_ms ≈ 90` |
| 100 字节 `0xFF` 的非法 UTF-8 输出 | `WA` + `warnings`（旧版本会 `ignore` 成空串而误判 `AC`） |
| `.ans` 是非 UTF-8（如 GBK） | 按替换字符比对 + `warnings`（旧版本会直接崩掉整个评测，连 `result.json` 都不产出） |
| 输出 `3\r\n`、答案 `3\n` | `line_by_line` / `normalize` 都判 `AC`（`splitlines` 吃掉 `\r`） |
| 输出前后带多余空格/空行 | `line_by_line`/`normalize`/`token` 都容忍；`full` 不容忍 |
| `.ans` 缺失 | 按空答案；程序无输出 → `AC`，有输出 → `WA` |
| 空 `.ans` + 空输出 | `AC`（故意留空样例时就会这样） |

### 状态与信号

| 程序行为 | 判定 | `signal` |
| --- | --- | --- |
| 空指针解引用 | `RE` | 11 |
| 无限递归爆栈 | `RE` | 11 |
| `exit(42)` | `RE` | 0（`exit_code = 42`） |
| `raise(SIGKILL)` / OOM killer | `MLE` | 9 |
| `SIGXCPU`（CPU 时间到） | `TLE` | 24 |
| 输出里带 `bad_alloc` 但正常 `return 0` | `AC`（不再误判 `MLE`） |

### 多用例与编译

| 场景 | 结果 |
| --- | --- |
| 4 个用例、`points: 90` | 每个 22.5 分，`score` 累加，`total_score` 仍是 90 |
| 第 2 个用例答案错（默认 `oi`） | 4 个点全跑，`WA`，`score = 67.5`（22.5 × 3），`tests` 里有全部 4 条 |
| 同上 + `judge_mode: acm` | 只跑前 2 个点即停，`score = 22.5`，`tests` 里只有 2 条 |
| 用例文件 `1.in 2.in 3.in 10.in` | 执行顺序是 **字典序** `1, 10, 2, 3`（按文件名排序，不是按数值） |
| `compile_tle: 1` + `#include <bits/stdc++.h>` | `CE`，`compile_msg: 编译超时` |
| `#include <bits/stdc++.h>` 正常编译 | 约 1.5~2 s，默认 `compile_tle: 30` 很宽裕 |

### 进程树

| 场景 | 结果 |
| --- | --- |
| 程序 `fork` 后父进程立刻退出，子进程 `sleep(120)` 且持有 stdout | 评测仍在 `time_ms ≈ 1008` 返回 `TLE`，**不会被孤儿进程拖住** |
| 说明 | 超时只对直接子进程发 `SIGKILL`（也不建进程组），孤儿进程不会回收但已无法影响本次判定；正式题请避免依赖子进程行为 |


### 多语言

同一道 `TEST`（5 个用例，共用 `problems/TEST/`）在 ubuntu 24.04 / 4 vCPU 上实测：

| 语言 | 结果 | 5 个用例总耗时 | 备注 |
| --- | --- | --- | --- |
| `c` | `AC` 100 | ≈ 20 ms | `gcc -O2 -std=c17` |
| `cpp14` | `AC` 100 | ≈ 26 ms | 泛型 lambda（C++14 特性）编译通过 |
| `cpp` | `AC` 100 | ≈ 25 ms | — |
| `py` | `AC` 100 | ≈ 200 ms | 仅做 `py_compile` 语法检查 |
| `java` | `AC` 100 | ≈ 450 ms | 每用例 JVM 启动 ≈ 90 ms，故默认 tle 3 s |
| `js` | `AC` 100 | ≈ 250 ms | 只做 `node --check` |
| `cs` | `AC` 100 | ≈ 200 ms | 编译约 5~6 s，运行很快 |
| `rb` | `AC` 100 | ≈ 430 ms | 只做 `ruby -c` |
| `rust` / `go` / `php` | 未在本机实测 | — | 本机缺 go/php，rustup 无默认 toolchain；CI 镜像自带 |

状态判定补充实测：

| 场景 | 结果 |
| --- | --- |
| Java 分配超过 `-Xmx` | `MLE`（stderr 命中 `OutOfMemoryError`） |
| Node 分配超过 `--max-old-space-size` | `MLE`（`SIGABRT` + `JavaScript heap out of memory`） |
| C++ 超过 `RLIMIT_AS` | `MLE`（`SIGABRT` + `bad_alloc`） |
| 缺工具链（未装 go） | `IE`，`compile_msg: 编译器/解释器不存在` |

### OI 模式

| 场景 | 结果 |
| --- | --- |
| `io: file` + 正确的 `freopen` 程序 | `AC` 100，`io_name` 回显 `fio` |
| `io: file` + 不写 `.out` 的程序 | `WA`，`warnings` 有“未生成输出文件” |
| 默认（`oi`）+ 第 2 个点错 | 5 个点全跑，`score = 80.0`，`verdict = WA`，`tests[]` 完整 |
| `judge_mode: acm` + 第 2 个点错 | 跑 2 个点即停（1 AC + 1 WA），`score = 20.0` |
| `subtasks` A(30/2 点) + 用例 2 错（默认 `per_test`） | 跑满 5 个点，`score = 85.0`（A 拿 15 + B 拿 70） |
| `subtasks` A(30/2 点) + 用例 4 错（默认 `per_test`） | 跑满 5 个点，`score = 76.67`（A 30 + B 46.67） |
| 同上两个场景 + `subtask_mode: bundle` | 分别是 `70.0` 和 `30.0`（对应子任务归零） |
| 子任务引用了不存在的用例 | 写 `warnings` 并忽略该名字 |
| 子任务总分与 `points` 不一致 | 以子任务总和为 `total_score`，写 `warnings` |
| 有测试点没被任何子任务覆盖 | 照跑照报但不计分，写 `warnings` |

---

## 排错

| 症状 | 排查 |
| --- | --- |
| `IE: 题目目录不存在` | 查题顺序：`problems/<lang>/<TASK>/` → 语言别名目录（`cpp14` ↔ `cpp`、`py` ↔ `python3`）→ `problems/<TASK>/`；大小写敏感，报错信息列出所有尝试过的路径 |
| `IE: 测试用例目录不存在` | 需要 `tests/` 子目录，不是 `data/` |
| 不清楚用的是哪份数据 | 看 `result.json` 的 `problem_dir` 字段 |
| `IE: 没有找到测试用例` | `tests/` 里没有 `*.in` |
| `CE` 但本地能编译 | 线上标准：C++17（`cpp`）/ C++14（`cpp14`）/ C17（`c`）；`cpp` 提交里用了 C++20 特性会 CE |
| Java 报 `class Main is public, should be declared in a file named Main.java` | 提交里必须是 `public class Main`，且不加 `package` |
| Rust/Go 报 `编译器/解释器不存在`（`IE`） | runner 缺工具链；本地装好或确认 CI 镜像，Java/.NET 走 `setup-*` 步骤 |
| C# 报 `NETSDK1045`（SDK 不支持目标框架） | 工作流 `setup-dotnet` 的版本与代码里探测的 TFM 不一致，改 `dotnet-version` |
| 文件模式一直 `WA` | 确认程序写的是 `io_name` 指定的文件名、且写在当前工作目录（相对路径）；看 `warnings` 是否有“未生成输出文件” |
| 结果里 `limits` 和预期不符 | 按 [优先级](#优先级) 检查：`limits.<lang>` → 全局键 → 语言默认 |
| `checker 编译失败`（`IE`） | 确认 checker 在题目目录内、路径不带 `..`、扩展名受支持；testlib checker 要把 `testlib.h` 放题目目录；细节看 `compile_msg` |
| checker 相关 `IE` / 超时 | 看 `tests[].checker_msg`；checker 死循环或太慢就调大 `checker_tle_ms` |
| checker 判 `WA` 但答案看着对 | 参数顺序是 `<input> <output> <answer>`，选手输出按原始字节落盘；用同一份数据本地手跑 checker |
| `network_disabled: false` | `unshare` 不可用，看 `warnings`；CI 需确认 `Enable network isolation` 步骤通过 |
| push 被拒 `without workflow scope` | token 需要 **Workflows: Read and write** 权限 |
| 触发后没有运行 | 检查 `event_type` 是否 `judge`、token 是否有 Contents 写权限 |
| `source_content 为空` | 字段名必须是 `source_content`，且值必须是 base64 |
