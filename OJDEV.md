# OJ 客户端开发者一篇就好

## 目录

- [判定结果](#判定结果)
  - [verdict 一览](#verdict-一览)
  - [与洛谷状态对照](#与洛谷状态对照)
  - [时间判定细节](#时间判定细节)
  - [内存判定细节](#内存判定细节)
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
- [排错](#排错)

## 判定结果<a id="jump"></a>

> 计分与赛制：`verdict` 只表示“第一个非 AC 用例的失败类型”，得分看 `score`、`tests[]`
> 和 `subtasks[]`。默认 `oi` 跑满全部测试点（5 个点错 1 个 → `score = 80.0`）；
> 写了 `subtasks` 按子任务计分（默认按通过的测试点比例）；`judge_mode: acm` 才会遇错即停。

### verdict 一览

| 判定 | 含义 | 触发条件 |
| --- | --- | --- |
| `AC` | 通过 | 所有用例输出匹配 |
| `WA` | 答案错误 | 程序正常退出，但输出与 `.ans` 不匹配 |
| `TLE` | 超时 | CPU 时间超限（`SIGXCPU`/`SIGALRM`）**或** wall clock 超限 |
| `MLE` | 内存超限 | `SIGKILL`，或 stderr 命中内存报错特征（`bad_alloc` / `MemoryError` / …） |
| `RE` | 运行错误 | 非零退出码 / 其他信号（段错误、`SIGABRT` 等） |
| `CE` | 编译错误 | 编译失败或语法错误，`compile_msg` 带编译器输出 |
| `IE` | 内部错误 | 语言不支持、参数非法、题目/用例目录缺失等 |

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

## 触发评测的所有方式

工作流监听 `repository_dispatch`，`event_type` 固定为 `judge`。

### client_payload 字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `lang` | y | `c` / `cpp14` / `cpp` / `py` / `java` / `rust` / `go` / `js` / `cs` / `php` / `rb` |
| `task` | y | 题目目录名 |
| `player` | y | 选手名 |
| `source_content` | y | **base64 编码**的源码（注意：不是 `source`） |
| `submission_id` |  | 用于并发分组，缺省用 `run_id` |
| `issue_number` |  | 填了就在该 Issue 下评论评测结果 |
| `problem_repo` |  | 题目库，默认 `QWCIF/qwoi-problems` |
| `problem_ref` |  | 题目库的分支或标签，默认 `main` |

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
  "problem_dir": "problems-source/TEST",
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
| `checker` | SPJ checker 元信息：`path` / `type` / `tle_ms`；没配置时为 `{}`（字段始终存在，可忽略） |
| `tests[].checker_msg` | checker 的 stdout+stderr（合并、最多 500 字符）；仅 checker 模式下的非 AC 测试点带此字段 |

计分规则：

- **按点计分**（默认 `oi`）：`per_test_score = points / 用例数`，`score` 为已通过用例
  的分数之和；总分用未舍入的分值累加后再保留两位（100 分 3 个用例全对是 `100.0`
  而不是 `99.99`）。
- **子任务计分**（`ioi`）：每个子任务有自己的分值，`score` 为各子任务得分之和。
  子任务内部默认 `per_test`（过 k/n 个点拿 `points × k / n`），`subtask_mode: bundle`
  则是全过才拿满分；逐点 `score` 恒为 0，分数看 `subtasks[]`。
- **ACM**（`acm`）：遇第一个非 AC 用例即停，只结算已跑的测试点。

`verdict` 始终取**第一个**非 AC 用例的判定（全 AC 则为 `AC`）。

## 排错

| 症状 | 排查 |
| --- | --- |
| 不清楚用的是哪份数据 | 看 `result.json` 的 `problem_dir` 字段 |
| `CE` 但本地能编译 | 线上标准：C++17（`cpp`）/ C++14（`cpp14`）/ C17（`c`）；`cpp` 提交里用了 C++20 特性会 CE |
| Java 报 `class Main is public, should be declared in a file named Main.java` | 提交里必须是 `public class Main`，且不加 `package` |
| 文件模式一直 `WA` | 确认程序写的是 `io_name` 指定的文件名、且写在当前工作目录（相对路径）；看 `warnings` 是否有“未生成输出文件” |
| push 被拒 `without workflow scope` | token 需要 **Workflows: Read and write** 权限 |
| 触发后没有运行 | 检查 `event_type` 是否 `judge`、token 是否有 Contents 写权限 |
| `source_content 为空` | 字段名必须是 `source_content`，且值必须是 base64 |

其他问题不关你事喵
