#!/usr/bin/env python3
"""
OJ 评测脚本
支持 C / C++14 / C++17 / Python 3 / Java / Rust / Go / JavaScript / C# / PHP / Ruby，
含资源限制、断网、信号判定、两种 I/O 模式（标准输入输出 / OI 式文件读写），
三种赛制（oi 跑满按点计分 / ioi 跑满按 subtasks 子任务计分 / acm 遇错即停）。
支持 SPJ（自定义 checker）：在 meta.yml 里用 `checker:` 指定，见 README「SPJ / 自定义 checker」。

断网方案：使用 unshare -n -r 创建独立网络命名空间。
如果 unshare 不可用，会降级为无断网模式并在结果中记录警告。

配置优先级（高 → 低）：
  1. 题目配置：problems/<lang>/<TASK>/meta.yml
              （语言目录 → 别名目录 problems/<alias>/<TASK> → 共用 problems/<TASK>）
        limits.<lang>.<key>  →  <key>.<lang>  →  <key>
  2. 语言配置：scripts/lang_spec.py 中 SUPPORTED[lang]["limits"]
  3. 代码保底：lang_spec.py 末尾的 DEFAULT_* 常量

资源限制中的 0 表示"不设置该限制"（沿用系统行为），不会额外限制系统。
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

# 确保能导入同目录模块
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lang_spec import (  # noqa: E402
    CHECKER_TYPES,
    LANG_DIR_ALIASES,
    SUPPORTED,
    DEFAULT_TLE_MS,
    DEFAULT_ML_MB,
    DEFAULT_POINTS,
    DEFAULT_COMPARE,
    DEFAULT_COMPILE_TLE,
    DEFAULT_CHECKER_TLE_MS,
    DEFAULT_FSIZE_MB,
    DEFAULT_NPROC,
    DEFAULT_IO,
    DEFAULT_JUDGE_MODE,
    DEFAULT_STOP_ON_FIRST,
    DEFAULT_SUBTASK_MODE,
)

# 进程启动时的真实 HOME：工具链（rustup / cargo）装在它下面，
# 评测时 HOME 会被换成临时目录，需要靠它把工具链位置指回去
_ORIG_HOME = os.environ.get("HOME", "")

# 安全字符校验正则
_SAFE_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')
# io_name 会拼进文件路径，只允许安全字符
_SAFE_IO_NAME_RE = re.compile(r'^[A-Za-z0-9_.-]+$')

# 支持的输出比对方言
COMPARE_MODES = ("full", "normalize", "line_by_line", "token")

# I/O 模式别名：stdio = 标准输入输出；file = OI 式文件读写
IO_MODES = {
    "stdio": "stdio",
    "std": "stdio",
    "standard": "stdio",
    "stdin": "stdio",
    "stdin/stdout": "stdio",
    "file": "file",
    "fio": "file",
    "oi": "file",
}

# 判定为内存超限的报错特征
# RLIMIT_AS 触发时不会走 SIGKILL：C++ 是 bad_alloc，Python 是 MemoryError；
# JVM / Node / .NET 不施加 RLIMIT_AS（预留虚拟空间太大），只能靠运行时错误特征识别
_OOM_MARKERS = (
    b"MemoryError",
    b"bad_alloc",
    b"std::bad_alloc",
    b"Cannot allocate memory",
    b"cannot allocate memory",
    b"Out of memory",
    b"OutOfMemoryError",                  # Java
    b"JavaScript heap out of memory",     # Node.js (V8)
    b"System.OutOfMemoryException",       # .NET
)

# 检测 unshare 是否可用（用于断网）
_HAS_UNSHARE = None
_UNSHARE_ERR = ""


def _check_unshare() -> bool:
    """检测 unshare -n -r 是否可用"""
    global _HAS_UNSHARE, _UNSHARE_ERR
    if _HAS_UNSHARE is not None:
        return _HAS_UNSHARE
    try:
        r = subprocess.run(
            ["unshare", "-n", "-r", "true"],
            capture_output=True,
            timeout=5,
        )
        _HAS_UNSHARE = (r.returncode == 0)
        if not _HAS_UNSHARE:
            _UNSHARE_ERR = (r.stderr or b"").decode("utf-8", "ignore").strip()[:200]
    except Exception as e:
        _HAS_UNSHARE = False
        _UNSHARE_ERR = str(e)[:200]
    return _HAS_UNSHARE


# ==================== 资源限制 ====================
def set_limits(tle_ms: int, ml_mb: int, fsize_mb: int = 0, nproc: int = 0):
    """
    在子进程 exec 前设置资源限制（通过 preexec_fn 调用）。

    每一项 <= 0 时跳过，不额外限制系统：
      ml_mb   <= 0 → 不设置 RLIMIT_AS
      fsize_mb<= 0 → 不设置 RLIMIT_FSIZE
      nproc   <= 0 → 不设置 RLIMIT_NPROC（线程/多进程求解可用）
    """
    import resource

    # CPU 时间限制（秒），向上取整
    cpu_sec = max(1, (tle_ms + 999) // 1000)
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_sec, cpu_sec + 1))

    # 地址空间限制
    if ml_mb and ml_mb > 0:
        ml_bytes = ml_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (ml_bytes, ml_bytes))

    # 单文件写入大小限制
    if fsize_mb and fsize_mb > 0:
        fsize_bytes = fsize_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_bytes, fsize_bytes))

    # 进程/线程数限制
    if nproc and nproc > 0:
        resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))

    # 核心转储关闭
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _clean_env(workdir: str, for_compile: bool = False,
               lang: str = None, ml_mb: int = 0) -> dict:
    """构造干净的环境变量，防止泄漏敏感信息。

    PATH 需要继承宿主：Java / Rust / Go / Node / .NET 的编译器入口由
    setup-* 动作或 runner 镜像注入 PATH，裁掉 PATH 它们就找不到了。
    PATH 本身不含机密，其余变量仍按白名单构造。
    """
    path = os.environ.get("PATH", "")
    for d in ("/usr/local/bin", "/usr/bin", "/bin"):
        if d not in path.split(os.pathsep):
            path = f"{path}{os.pathsep}{d}" if path else d
    env = {
        "PATH": path,
        "HOME": workdir,
        "TMPDIR": workdir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONHASHSEED": "0",
    }
    if for_compile:
        # 编译时可能需要更多环境
        env["CC"] = "gcc"
        env["CXX"] = "g++"
        # rustup / cargo 的工具链装在 $HOME 下，HOME 被换成临时目录后
        # rustup shim 会报 "no default toolchain configured"，这里指回原路径
        if _ORIG_HOME:
            env["RUSTUP_HOME"] = (os.environ.get("RUSTUP_HOME")
                                  or os.path.join(_ORIG_HOME, ".rustup"))
            env["CARGO_HOME"] = (os.environ.get("CARGO_HOME")
                                 or os.path.join(_ORIG_HOME, ".cargo"))

    # 语言级环境变量（如 Go 的 GOMEMLIMIT、.NET 的 DOTNET_GCHeapHardLimit）
    conf = SUPPORTED.get(lang) or {}
    for key, val in (conf.get("env") or {}).items():
        val = str(val)
        if "{ml_mb" in val:
            # 依赖内存限制的变量，ml_mb <= 0（不限制）时干脆不设
            if not ml_mb or ml_mb <= 0:
                continue
            val = val.replace("{ml_mb_hex}", hex(ml_mb * 1024 * 1024))
            val = val.replace("{ml_mb}", str(ml_mb))
        env[key] = val
    return env


# ==================== 命令模板展开 ====================
_CS_TFM = None


def _cs_tfm() -> str:
    """探测本机 .NET SDK 主版本，生成 TargetFramework（如 net8.0）。"""
    global _CS_TFM
    if _CS_TFM:
        return _CS_TFM
    tfm = "net8.0"
    try:
        r = subprocess.run(
            ["dotnet", "--list-sdks"],
            capture_output=True,
            timeout=30,
            env=_clean_env(os.getcwd()),
        )
        majors = [int(m) for m in re.findall(
            r"^(\d+)\.", r.stdout.decode("utf-8", "ignore"), re.M)]
        if majors:
            tfm = f"net{max(majors)}.0"
    except Exception:
        pass
    _CS_TFM = tfm
    return tfm


def _format_cmd(items, mapping: dict, list_map: dict = None) -> list:
    """展开命令模板；list_map 里的键会展开为 0 个或多个参数。"""
    list_map = list_map or {}
    out = []
    for arg in items:
        if arg in list_map:
            out.extend(list_map[arg])
        else:
            out.append(arg.format(**mapping))
    return out


# ==================== 输出比对 ====================
def _split_lines(s: str):
    """按行分割，去掉末尾空行"""
    lines = s.splitlines()
    while lines and lines[-1].strip() == "":
        lines.pop()
    return lines


def compare_output(got: str, want: str, mode: str) -> bool:
    """
    比对输出。
    模式：
      - full:       完全一致（含空格换行）
      - normalize:  去掉行尾空格和末尾空行后比较（默认）
      - line_by_line: 逐行比较，行内连续空白折叠为单个空格
      - token:      按空白分词后逐 token 比较
    """
    if mode == "full":
        return got == want

    if mode == "line_by_line":
        g = [" ".join(line.split()) for line in _split_lines(got)]
        w = [" ".join(line.split()) for line in _split_lines(want)]
        return g == w

    if mode == "token":
        return got.split() == want.split()

    # full / normalize / 未知模式都退化为 normalize
    g = "\n".join(line.rstrip() for line in _split_lines(got))
    w = "\n".join(line.rstrip() for line in _split_lines(want))
    return g == w


# ==================== meta.yml 加载 ====================
_INT_KEYS = ("tle_ms", "ml_mb", "points", "compile_tle", "fsize_mb", "nproc")


def _language_default(lang: str, key: str, fallback):
    """第 2 层：lang_spec.py 中该语言的默认值"""
    conf = SUPPORTED.get(lang) or {}
    limits = conf.get("limits")
    if isinstance(limits, dict) and key in limits:
        return limits[key]
    return fallback


def _resolve(cfg: dict, lang: str, key: str, fallback):
    """
    按“题目 > 语言 > 代码保底”解析单个配置项。

    题目配置支持两种写法（同时存在时 <key>.<lang> 优先于 limits.<lang>.<key>？否：
    limits.<lang>.<key> 更具体，优先）：
      limits:
        cpp:
          tle_ms: 2000
      tle_ms:
        cpp: 2000
      tle_ms: 1000          # 全局，对未单独指定该语言的情况生效
    """
    if isinstance(cfg, dict):
        limits = cfg.get("limits")
        if isinstance(limits, dict):
            per_lang = limits.get(lang)
            if isinstance(per_lang, dict) and key in per_lang:
                return per_lang[key]

        val = cfg.get(key)
        if isinstance(val, dict):
            if lang in val:
                return val[lang]
        elif val is not None:
            return val

    return _language_default(lang, key, fallback)


def _resolve_alias(cfg: dict, lang: str, keys, fallback):
    """按 keys 顺序取第一个有定义的配置项（用于 checker / spj 这类同义键）。"""
    for key in keys:
        val = _resolve(cfg, lang, key, None)
        if val is not None:
            return val
    return fallback


def load_meta(problem_dir: str, lang: str) -> dict:
    """读取 meta.yml，按优先级返回生效的限制与评分配置。"""
    meta = {
        "tle_ms": DEFAULT_TLE_MS,
        "ml_mb": DEFAULT_ML_MB,
        "points": DEFAULT_POINTS,
        "compare": DEFAULT_COMPARE,
        "compile_tle": DEFAULT_COMPILE_TLE,
        "fsize_mb": DEFAULT_FSIZE_MB,
        "nproc": DEFAULT_NPROC,
        "io": DEFAULT_IO,
        "io_name": "",
        "judge_mode": DEFAULT_JUDGE_MODE,
        "stop_on_first": DEFAULT_STOP_ON_FIRST,
        "subtask_mode": DEFAULT_SUBTASK_MODE,
        "subtasks_raw": None,
        # SPJ / 自定义 checker
        "checker": None,
        "checker_tle_ms": DEFAULT_CHECKER_TLE_MS,
        "checker_compile_tle": None,
    }

    cfg = {}
    meta_path = os.path.join(problem_dir, "meta.yml")
    if os.path.exists(meta_path):
        try:
            import yaml
            with open(meta_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except ImportError:
            print("[WARN] 未安装 pyyaml，忽略 meta.yml", file=sys.stderr)
        except Exception as e:
            print(f"[WARN] 读取 meta.yml 失败: {e}", file=sys.stderr)
    if not isinstance(cfg, dict):
        cfg = {}

    for key in _INT_KEYS:
        try:
            meta[key] = int(_resolve(cfg, lang, key, meta[key]))
        except (TypeError, ValueError):
            pass

    # SPJ / 自定义 checker：checker（别名 spj）+ 运行超时（别名 spj_tle_ms）
    # 编译超时是可选项，缺省由 judge() 回落到 compile_tle
    checker_val = _resolve_alias(cfg, lang, ("checker", "spj"), None)
    if isinstance(checker_val, str) and checker_val.strip():
        meta["checker"] = checker_val.strip()

    checker_tle = _resolve_alias(
        cfg, lang, ("checker_tle_ms", "spj_tle_ms"), None)
    if checker_tle is not None:
        try:
            meta["checker_tle_ms"] = int(checker_tle)
        except (TypeError, ValueError):
            pass

    checker_compile_tle = _resolve(cfg, lang, "checker_compile_tle", None)
    if checker_compile_tle is not None:
        try:
            meta["checker_compile_tle"] = int(checker_compile_tle)
        except (TypeError, ValueError):
            pass

    cmp_val = _resolve(cfg, lang, "compare", DEFAULT_COMPARE)
    if isinstance(cmp_val, str) and cmp_val in COMPARE_MODES:
        meta["compare"] = cmp_val

    # I/O 模式：stdio（标准输入输出，默认）或 file（OI 式文件读写）
    io_val = _resolve(cfg, lang, "io", DEFAULT_IO)
    io_mode = IO_MODES.get(str(io_val).strip().lower())
    if io_mode:
        meta["io"] = io_mode

    # 文件模式下的题目文件名（不含扩展名），缺省由 judge() 取 task 名小写
    io_name = _resolve(cfg, lang, "io_name", "")
    if isinstance(io_name, str) and _SAFE_IO_NAME_RE.match(io_name.strip()):
        meta["io_name"] = io_name.strip()

    # 赛制：
    #   acm = 遇到第一个非 AC 用例即停
    #   oi  = 跑满全部测试点、每个测试点独立计分（默认）
    #   ioi = 跑满全部测试点、按 subtasks 子任务整体计分（见 judge()）
    mode = _resolve(cfg, lang, "judge_mode", DEFAULT_JUDGE_MODE)
    mode = str(mode).strip().lower() if mode is not None else DEFAULT_JUDGE_MODE
    if mode in ("oi", "full", "partial"):
        mode = "oi"
    elif mode in ("acm", "icpc", "stop"):
        mode = "acm"
    elif mode in ("ioi", "subtask", "subtasks"):
        mode = "ioi"
    else:
        mode = DEFAULT_JUDGE_MODE
    meta["judge_mode"] = mode

    # stop_on_first 是显式写法，优先级高于 judge_mode
    sof = _resolve(cfg, lang, "stop_on_first", None)
    if sof is None:
        meta["stop_on_first"] = (mode == "acm")
    else:
        if isinstance(sof, bool):
            meta["stop_on_first"] = sof
        elif isinstance(sof, int):
            meta["stop_on_first"] = sof != 0
        else:
            meta["stop_on_first"] = str(sof).strip().lower() not in (
                "false", "0", "no", "off", "")
        # 与 judge_mode 对齐，避免 result 里自相矛盾
        if meta["stop_on_first"]:
            meta["judge_mode"] = "acm"
        elif meta["judge_mode"] == "acm":
            meta["judge_mode"] = "oi"

    # 子任务定义：这里只取原始结构，实际解析需要结合用例文件列表（见 judge()）
    meta["subtasks_raw"] = cfg.get("subtasks") if isinstance(cfg, dict) else None
    if meta["subtasks_raw"] and meta["judge_mode"] != "ioi":
        meta["judge_mode"] = "ioi"

    # 子任务内部计分方式：per_test（按测试点比例，默认）/ bundle（全过才给）
    st_mode = _resolve(cfg, lang, "subtask_mode", None)
    if st_mode is None:
        st_mode = _resolve(cfg, lang, "subtask_scoring", DEFAULT_SUBTASK_MODE)
    st_mode = str(st_mode).strip().lower() if st_mode is not None else DEFAULT_SUBTASK_MODE
    if st_mode in ("per_test", "per-test", "pertest", "point", "points", "partial", "step"):
        st_mode = "per_test"
    elif st_mode in ("bundle", "bundled", "all", "group", "ioi", "acm"):
        st_mode = "bundle"
    else:
        st_mode = DEFAULT_SUBTASK_MODE
    meta["subtask_mode"] = st_mode

    return meta


# ==================== 子任务（subtasks） ====================
def _parse_subtasks(raw, test_files, total_points):
    """
    解析 meta.yml 里的 subtasks，返回 (subtasks, warnings)。

    写法（标准 IOI 子任务）：

        subtasks:
          - id: 1                 # 可省略，默认按出现顺序编号
            points: 30
            tests: ["1", "2"]     # 用例基名（不含 .in），支持通配符 "1*"
          - id: 2
            points: 70
            tests: ["3", "4", "5"]

    计分规则由 meta.yml 的 subtask_mode 决定：
      per_test（默认）：按通过的测试点比例给分，过 k/n 个点拿 points * k / n
      bundle：子任务内**所有**用例都 AC 才拿该子任务满分，否则 0 分
    """
    warnings = []
    if not raw:
        return [], warnings
    if not isinstance(raw, list):
        warnings.append("subtasks 必须是列表，已忽略")
        return [], warnings

    existing = sorted(test_files)
    used = {}       # 用例名 -> 已占用它的子任务 id
    subtasks = []

    for idx, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            warnings.append(f"subtasks 第 {idx} 项不是字典，已忽略")
            continue

        sid = item.get("id", idx)
        names = item.get("tests")
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, list) or not names:
            warnings.append(f"子任务 {sid} 缺少 tests，已忽略")
            continue

        resolved = []
        for name in names:
            name = str(name).strip()
            if not name:
                continue
            if name in existing:
                matched = [name]
            else:
                matched = [n for n in existing if fnmatch.fnmatchcase(n, name)]
                if not matched:
                    warnings.append(f"子任务 {sid} 引用的用例 {name} 不存在，已忽略")
                    continue
            for m in matched:
                if m in used:
                    warnings.append(
                        f"用例 {m} 同时出现在子任务 {used[m]} 和 {sid}，按子任务 {used[m]} 计")
                    continue
                if m not in resolved:
                    resolved.append(m)
                    used[m] = sid

        if not resolved:
            warnings.append(f"子任务 {sid} 没有匹配到任何用例，已忽略")
            continue

        pts = item.get("points")
        if pts is not None:
            try:
                pts = float(pts)
            except (TypeError, ValueError):
                warnings.append(f"子任务 {sid} 的 points 不是数字，改为自动分配")
                pts = None

        if any(st["id"] == sid for st in subtasks):
            warnings.append(f"子任务 id {sid} 重复，后出现的仍会独立计分")
        subtasks.append({"id": sid, "points": pts, "tests": sorted(resolved)})

    # points 缺省时：把剩余分数在缺省的子任务之间平分
    explicit = sum(s["points"] for s in subtasks if s["points"] is not None)
    auto = [s for s in subtasks if s["points"] is None]
    if auto:
        remain = max(0.0, float(total_points) - explicit)
        share = round(remain / len(auto), 2)
        for s in auto:
            s["points"] = share
    for s in subtasks:
        if s["points"] is None:
            s["points"] = 0.0

    return subtasks, warnings


# ==================== 编译 ====================
def compile_src(lang: str, src: str, workdir: str, binary: str,
                compile_tle: int = DEFAULT_COMPILE_TLE, ml_mb: int = 0) -> dict:
    """编译源文件，返回 {ok, msg}"""
    conf = SUPPORTED.get(lang)
    if conf is None:
        return {"ok": False, "msg": f"不支持的语言: {lang}"}

    # 写附加文件（如 C# 的工程文件），{tfm} 等占位符在此展开
    for name, content in (conf.get("aux_files") or {}).items():
        target = os.path.join(workdir, name)
        os.makedirs(os.path.dirname(target) or workdir, exist_ok=True)
        try:
            with open(target, "w", encoding="utf-8") as f:
                f.write(content.format(tfm=_cs_tfm(), workdir=workdir))
        except Exception as e:
            return {"ok": False, "msg": f"写入附加文件 {name} 失败: {e}"}

    # Python 不需要编译，做语法检查即可
    if conf["compile_cmd"] is None:
        try:
            r = subprocess.run(
                [sys.executable, "-m", "py_compile", src],
                capture_output=True,
                timeout=compile_tle,
                cwd=workdir,
                env=_clean_env(workdir, lang=lang, ml_mb=ml_mb),
            )
            if r.returncode != 0:
                return {
                    "ok": False,
                    "msg": r.stderr.decode("utf-8", "ignore")[:2000],
                }
            return {"ok": True, "msg": ""}
        except subprocess.TimeoutExpired:
            return {"ok": False, "msg": "编译超时"}
        except Exception as e:
            return {"ok": False, "msg": str(e)[:2000]}

    # 需要编译的语言
    cmd = _format_cmd(conf["compile_cmd"], {
        "src": src,
        "bin": binary,
        "workdir": workdir,
        "ml_mb": ml_mb,
    })
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            timeout=compile_tle,
            cwd=workdir,
            env=_clean_env(workdir, for_compile=True, lang=lang, ml_mb=ml_mb),
        )
        if r.returncode != 0:
            msg = r.stderr.decode("utf-8", "ignore")[:2000]
            if not msg.strip():
                msg = r.stdout.decode("utf-8", "ignore")[:2000]
            return {"ok": False, "msg": msg}
        return {"ok": True, "msg": ""}
    except FileNotFoundError as e:
        # 评测机上没有这套工具链 —— 算评测侧故障（IE），不是选手编译错误（CE）
        return {"ok": False, "msg": f"编译器/解释器不存在: {e}", "ie": True}
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "编译超时"}
    except Exception as e:
        return {"ok": False, "msg": str(e)[:2000]}


# ==================== SPJ / 自定义 checker ====================
# checker 输出的消息最多保留这么多字符，避免一个话痨 checker 把结果 JSON 撑爆
_CHECKER_MSG_LIMIT = 500
# testlib 风格的部分分输出：一行 "points 12.5"
_POINTS_RE = re.compile(r"(?im)^\s*points\s+([0-9]+(?:\.[0-9]+)?)")
# 兜底：第一行里的第一个浮点数
_FIRST_NUM_RE = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def _checker_kind(rel_path: str):
    """按扩展名返回 (CHECKER_TYPES 中的配置, 小写扩展名)。

    不支持的类型返回 (None, ext)，由调用方报 IE。
    """
    ext = os.path.splitext(rel_path or "")[1].lower()
    return CHECKER_TYPES.get(ext), ext


def resolve_checker_path(problem_dir: str, rel_path: str) -> dict:
    """校验 checker 路径的安全性并解析为绝对路径。

    checker 来自题库作者，但题库仓库可能被误改或被注入，因此仍然限制在题目目录内：
      - 必须是相对路径，不允许盘符 / 绝对路径；
      - 不允许出现 '..' 路径段（即使 realpath 后仍在目录内也直接拒绝）；
      - realpath 解析后必须仍位于题目目录内（防符号链接逃逸）；
      - 必须是已存在的普通文件。

    返回 {ok, path, msg}。
    """
    rel = (rel_path or "").strip()
    if not rel:
        return {"ok": False, "path": "", "msg": "checker 路径为空"}
    if os.path.isabs(rel) or os.path.splitdrive(rel)[0]:
        return {"ok": False, "path": "",
                "msg": f"checker 路径必须是相对于题目目录的相对路径: {rel}"}

    parts = [p for p in re.split(r"[\\/]+", rel) if p not in ("", ".")]
    if ".." in parts:
        return {"ok": False, "path": "",
                "msg": f"checker 路径不允许包含 '..'（可能越出题目目录）: {rel}"}

    base = os.path.realpath(problem_dir)
    target = os.path.realpath(os.path.join(problem_dir, rel))
    try:
        inside = os.path.commonpath([base, target]) == base
    except ValueError:
        inside = False
    if not inside:
        return {"ok": False, "path": "",
                "msg": f"checker 路径越出题目目录: {rel}"}
    if not os.path.exists(target):
        return {"ok": False, "path": target,
                "msg": f"checker 文件不存在: {rel}"}
    if not os.path.isfile(target):
        return {"ok": False, "path": target,
                "msg": f"checker 不是普通文件: {rel}"}
    return {"ok": True, "path": target, "msg": ""}


def inspect_checker(problem_dir: str, rel_path: str) -> dict:
    """校验 checker 的路径与类型，返回 {ok, msg, type, path, kind}。

    只做检查，不编译；编译放在选手代码编译成功之后（见 compile_checker）。
    """
    kind, ext = _checker_kind(rel_path)
    ctype = (kind or {}).get("type") or (ext.lstrip(".") if ext else "")
    resolved = resolve_checker_path(problem_dir, rel_path)
    if not resolved["ok"]:
        return {"ok": False, "msg": resolved["msg"], "type": ctype,
                "path": "", "kind": None}
    if kind is None:
        return {"ok": False,
                "msg": f"不支持的 checker 类型: {ext or '(无扩展名)'}",
                "type": ctype, "path": resolved["path"], "kind": None}
    return {"ok": True, "msg": "", "type": ctype,
            "path": resolved["path"], "kind": kind}


def compile_checker(checker: dict, problem_dir: str, workdir: str,
                    compile_tle: int) -> dict:
    """编译（或准备）checker，返回 {ok, msg, cmd}。

    cmd 是后续运行 checker 的命令前缀，三个文件参数由调用方追加。
    编译失败一律算评测侧故障（IE），不是选手的 CE。
    """
    kind = checker["kind"]
    binary = os.path.join(workdir, "checker")

    # .py：不编译，直接用当前解释器运行；先做语法检查，
    # 避免 checker 的语法错误在运行时被当成选手 WA
    if kind.get("compiler") is None:
        if kind.get("type") == "py":
            try:
                with open(checker["path"], "r", encoding="utf-8") as handle:
                    source = handle.read()
                compile(source, checker["path"], "exec")
            except SyntaxError as exc:
                return {"ok": False,
                        "msg": f"checker 语法错误: {exc}"[:2000],
                        "cmd": None}
            except OSError as exc:
                return {"ok": False,
                        "msg": f"checker 无法读取: {exc}"[:2000],
                        "cmd": None}
        return {"ok": True, "msg": "", "cmd": [sys.executable, checker["path"]]}

    # -I <题目目录>：让把 testlib.h 放在题目目录里的标准 testlib checker 能直接编译。
    # 不往 qwoi 仓库里复制 testlib.h（许可证原因）。
    cmd = [
        kind["compiler"],
        "-O2",
        kind["std"],
        "-pipe",
        "-I", os.path.realpath(problem_dir),
        "-o", binary,
        checker["path"],
    ]
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            timeout=compile_tle,
            cwd=workdir,
            env=_clean_env(workdir, for_compile=True),
        )
        if r.returncode != 0:
            msg = r.stderr.decode("utf-8", "ignore")[:2000]
            if not msg.strip():
                msg = r.stdout.decode("utf-8", "ignore")[:2000]
            return {"ok": False, "msg": f"checker 编译失败: {msg}",
                    "cmd": None}
        return {"ok": True, "msg": "", "cmd": [binary]}
    except FileNotFoundError as e:
        return {"ok": False, "msg": f"checker 编译失败: 编译器不存在: {e}",
                "cmd": None}
    except subprocess.TimeoutExpired:
        return {"ok": False,
                "msg": f"checker 编译失败: 编译超时（>{compile_tle}s）",
                "cmd": None}
    except Exception as e:
        return {"ok": False, "msg": f"checker 编译失败: {e}"[:2000],
                "cmd": None}


def _checker_text(stdout: bytes, stderr: bytes, limit: int = None) -> str:
    """合并 checker 的 stdout+stderr，decode 后 strip（limit 不为 None 时截断）。"""
    parts = [p for p in (stdout or b"", stderr or b"") if p]
    text = b"\n".join(parts).decode("utf-8", "replace").strip()
    if limit is None:
        return text
    return text[:limit]


def _parse_partial_points(text: str):
    """从 checker 输出里解析部分分：先找 `points <数字>`，再退化为第一行第一个浮点数。"""
    m = _POINTS_RE.search(text)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    first_line = text.splitlines()[0] if text.strip() else ""
    m = _FIRST_NUM_RE.search(first_line)
    if m:
        try:
            return float(m.group(0))
        except ValueError:
            return None
    return None


def run_checker(cmd, input_path: str, out_path: str, ans_path: str,
                workdir: str, tle_ms: int, max_score: float) -> dict:
    """运行 checker，返回 {verdict, score, msg, ie}。

    调用协议与 testlib 一致：
        <checker> <input> <选手输出> <答案>
    退出码语义：
        0 → AC（得分 = 单点满分）
        1 → WA
        2 → WA（格式错误；qwoi 没有 PE，仍记 WA，消息保留 checker 输出）
        7 → 部分分（从 stdout+stderr 解析 points，clamp 到 [0, 单点满分]）
        其他 / 被信号杀死 / 超时 → IE（checker 自身故障）
    """
    try:
        r = subprocess.run(
            list(cmd) + [input_path, out_path, ans_path],
            capture_output=True,
            timeout=tle_ms / 1000.0,
            cwd=workdir,
            env=_clean_env(workdir, for_compile=False),
        )
    except subprocess.TimeoutExpired as e:
        text = _checker_text(e.stdout, e.stderr)
        msg = f"checker 执行超时（>{tle_ms}ms）"
        if text:
            msg = f"{msg}: {text}"
        return {"verdict": "IE", "score": 0.0,
                "msg": msg[:_CHECKER_MSG_LIMIT], "ie": True}
    except FileNotFoundError as e:
        return {"verdict": "IE", "score": 0.0,
                "msg": f"checker 无法执行: {e}"[:_CHECKER_MSG_LIMIT], "ie": True}
    except Exception as e:
        return {"verdict": "IE", "score": 0.0,
                "msg": f"checker 运行异常: {e}"[:_CHECKER_MSG_LIMIT], "ie": True}

    # 解析 points 要看完整输出（消息本身可能被截断到 500 字符）
    full_text = _checker_text(r.stdout, r.stderr)
    text = full_text[:_CHECKER_MSG_LIMIT]
    rc = r.returncode

    if rc < 0:
        msg = f"checker 被信号终止（signal {-rc}）"
        if text:
            msg = f"{msg}: {text}"
        return {"verdict": "IE", "score": 0.0,
                "msg": msg[:_CHECKER_MSG_LIMIT], "ie": True}
    if rc == 0:
        return {"verdict": "AC", "score": max_score, "msg": text, "ie": False}
    if rc in (1, 2):
        return {"verdict": "WA", "score": 0.0, "msg": text, "ie": False}
    if rc == 7:
        pts = _parse_partial_points(full_text)
        if pts is None:
            msg = "checker 返回 7（部分分）但无法解析 points"
            if text:
                msg = f"{msg}: {text}"
            return {"verdict": "IE", "score": 0.0,
                    "msg": msg[:_CHECKER_MSG_LIMIT], "ie": True}
        pts = min(max(pts, 0.0), max_score)
        if pts >= max_score - 1e-9:
            return {"verdict": "AC", "score": max_score, "msg": text,
                    "ie": False}
        return {"verdict": "WA", "score": pts, "msg": text, "ie": False}

    msg = f"checker 异常退出（exit={rc}）"
    if text:
        msg = f"{msg}: {text}"
    return {"verdict": "IE", "score": 0.0,
            "msg": msg[:_CHECKER_MSG_LIMIT], "ie": True}


def judge_with_checker(cmd, test_name: str, in_path: str, ans_path: str,
                       raw_out: bytes, workdir: str, tle_ms: int,
                       max_score: float) -> dict:
    """把选手输出原样落盘后调用 checker。"""
    out_copy = os.path.join(workdir, f"checker-out-{test_name}.txt")
    try:
        # 必须按字节写：解码再写会把非 UTF-8 字节替换掉，checker 看到的就是另一份输出
        with open(out_copy, "wb") as f:
            f.write(raw_out)
    except OSError as e:
        return {"verdict": "IE", "score": 0.0,
                "msg": f"checker 无法准备选手输出: {e}"[:_CHECKER_MSG_LIMIT],
                "ie": True}

    use_ans = ans_path
    if not os.path.exists(ans_path):
        use_ans = os.path.join(workdir, "checker-ans-empty.txt")
        if not os.path.exists(use_ans):
            try:
                open(use_ans, "wb").close()
            except OSError as e:
                return {"verdict": "IE", "score": 0.0,
                        "msg": f"checker 无法准备答案文件: {e}"[:_CHECKER_MSG_LIMIT],
                        "ie": True}

    return run_checker(cmd, in_path, out_copy, use_ans, workdir,
                       tle_ms, max_score)


# ==================== 运行 ====================
def _looks_like_oom(stderr: bytes) -> bool:
    """判断进程是否因内存上限而失败（RLIMIT_AS 不会触发 SIGKILL）"""
    return any(marker in stderr for marker in _OOM_MARKERS)


def _spawn_and_wait(cmd, feed, tle_ms, workdir, env, preexec):
    """启动子进程并等它结束，顺带取峰值内存。

    POSIX 上用 os.wait4 拿 rusage（ru_maxrss，单位 KB）；没有 wait4 的平台
    （Windows）退化为 subprocess.run，内存记为 None。
    """
    start = time.perf_counter()
    if not hasattr(os, "wait4"):
        try:
            r = subprocess.run(
                cmd, input=feed, capture_output=True, timeout=tle_ms / 1000.0,
                cwd=workdir, env=env, preexec_fn=preexec,
            )
        except subprocess.TimeoutExpired as e:
            return {"stdout": e.stdout or b"", "stderr": e.stderr or b"",
                    "exit_code": -1,
                    "time_ms": int((time.perf_counter() - start) * 1000),
                    "mem_kb": None, "timed_out": True}
        return {"stdout": r.stdout, "stderr": r.stderr, "exit_code": r.returncode,
                "time_ms": int((time.perf_counter() - start) * 1000),
                "mem_kb": None, "timed_out": False}

    fin = tempfile.TemporaryFile()
    fout = tempfile.TemporaryFile()
    ferr = tempfile.TemporaryFile()
    fin.write(feed)
    fin.seek(0)
    proc = subprocess.Popen(cmd, stdin=fin, stdout=fout, stderr=ferr,
                            cwd=workdir, env=env, preexec_fn=preexec)
    deadline = start + tle_ms / 1000.0
    timed_out = False
    ru = None
    wstatus = 0
    while True:
        pid, wstatus, ru = os.wait4(proc.pid, os.WNOHANG)
        if pid == proc.pid:
            break
        if time.perf_counter() >= deadline:
            timed_out = True
            try:
                proc.kill()
            except OSError:
                pass
            pid, wstatus, ru = os.wait4(proc.pid, 0)
            break
        time.sleep(0.002)
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    if os.WIFSIGNALED(wstatus):
        proc.returncode = -os.WTERMSIG(wstatus)
    else:
        proc.returncode = os.WEXITSTATUS(wstatus)
    fout.seek(0)
    ferr.seek(0)
    stdout = fout.read()
    stderr = ferr.read()
    for f in (fin, fout, ferr):
        f.close()
    return {"stdout": stdout, "stderr": stderr, "exit_code": proc.returncode,
            "time_ms": elapsed_ms, "mem_kb": ru.ru_maxrss if ru else None,
            "timed_out": timed_out}


def run_one(
    lang: str,
    binary: str,
    src: str,
    stdin_data: bytes,
    tle_ms: int,
    ml_mb: int,
    workdir: str,
    use_network: bool = False,
    fsize_mb: int = 0,
    nproc: int = 0,
    io_mode: str = "stdio",
    io_name: str = "",
) -> dict:
    """
    运行一次测试。
    返回 {stdout, stderr, exit_code, signal, time_ms, verdict, out_missing}
    verdict: OK / TLE / MLE / RE / IE
    """
    _ie = {
        "stdout": b"",
        "stderr": "不支持的语言".encode("utf-8"),
        "exit_code": -1,
        "signal": 0,
        "time_ms": 0,
        "mem_kb": None,
        "verdict": "IE",
        "out_missing": False,
    }
    conf = SUPPORTED.get(lang)
    if conf is None:
        return _ie

    # 构造运行命令
    list_map = {}
    mem_flag = conf.get("mem_flag")
    if mem_flag:
        # 只有 ml_mb > 0 才注入内存参数，0 表示交给运行时默认值
        list_map["{mem_opt}"] = (
            [mem_flag.format(ml_mb=ml_mb)] if ml_mb and ml_mb > 0 else []
        )
    cmd = _format_cmd(conf["run_cmd"], {
        "src": src,
        "bin": binary,
        "workdir": workdir,
        "ml_mb": ml_mb,
    }, list_map)

    # OI 文件 I/O：输入写成 <io_name>.in，运行结束后读 <io_name>.out
    use_file_io = (io_mode == "file" and bool(io_name))
    out_file = None
    feed = stdin_data
    if use_file_io:
        in_file = os.path.join(workdir, f"{io_name}.in")
        out_file = os.path.join(workdir, f"{io_name}.out")
        try:
            with open(in_file, "wb") as f:
                f.write(stdin_data)
            if os.path.exists(out_file):
                os.remove(out_file)
        except OSError as e:
            _ie["stderr"] = f"无法准备文件输入: {e}".encode("utf-8")
            return _ie
        # 文件模式下程序不该再读标准输入
        feed = b""

    # 断网：用 unshare -n -r 包裹
    # -n: 新的网络命名空间（无网络接口）
    # -r: 映射当前用户为 root（避免权限问题）
    use_unshare = (not use_network) and _check_unshare()
    if use_unshare:
        cmd = ["unshare", "-n", "-r"] + cmd

    # JVM / .NET / Go / V8 预留的虚拟地址空间远大于真实占用，
    # RLIMIT_AS 会让它们直接起不来，故这些语言跳过 RLIMIT_AS
    rlimit_ml = ml_mb if conf.get("rlimit_as", True) else 0

    try:
        # wall clock 上限就是 tle_ms 本身，不再额外放宽
        r = _spawn_and_wait(
            cmd, feed, tle_ms, workdir,
            _clean_env(workdir, lang=lang, ml_mb=ml_mb),
            lambda: set_limits(tle_ms, rlimit_ml, fsize_mb, nproc),
        )
        elapsed_ms = r["time_ms"]

        # 文件模式：程序输出以 .out 为准，stdout 丢弃
        stdout = r["stdout"]
        out_missing = False
        if use_file_io:
            if os.path.exists(out_file):
                with open(out_file, "rb") as f:
                    stdout = f.read()
            else:
                stdout = b""
                out_missing = True

        # 判断是否被信号杀死
        sig = 0
        exit_code = r["exit_code"]
        if exit_code < 0:
            sig = -exit_code

        # 判定顺序：评测器主动杀掉（wall 超时）> CPU 超时信号 > OOM > 其他信号 > 非零退出 > wall 超时
        if r["timed_out"]:
            verdict = "TLE"
        elif sig in (signal.SIGXCPU, signal.SIGALRM):
            verdict = "TLE"
        elif sig == signal.SIGKILL:
            # 被 OOM killer 杀掉时只可能是内存问题
            verdict = "MLE"
        elif exit_code != 0 and _looks_like_oom(r["stderr"]):
            # RLIMIT_AS 触发的是 bad_alloc / MemoryError / SIGABRT，不是 SIGKILL；
            # JVM / .NET / Node 的 OOM 也是往 stderr 打特征串。
            # 必须同时是非正常退出，否则正常结束的程序只要 stderr 提到 bad_alloc 就会被误判。
            verdict = "MLE"
        elif sig != 0:
            verdict = "RE"
        elif exit_code != 0:
            verdict = "RE"
        elif elapsed_ms > tle_ms:
            # 0 CPU 的等待（sleep、阻塞 IO）只能靠 wall clock 抓
            verdict = "TLE"
        else:
            verdict = "OK"

        return {
            "stdout": stdout,
            "stderr": r["stderr"],
            "exit_code": exit_code,
            "signal": sig,
            "time_ms": elapsed_ms,
            "mem_kb": r["mem_kb"],
            "verdict": verdict,
            "out_missing": out_missing,
        }

    except Exception as e:
        _ie["stderr"] = str(e).encode("utf-8", "ignore")
        _ie["verdict"] = "IE"
        return _ie


# ==================== 主评测流程 ====================
def _task_dir_candidates(problems_dir: str, lang: str, task: str) -> list:
    """题目目录候选（按优先级、去重保序）。

    1. problems/<lang>/<task>
    2. problems/<alias>/<task>（见 lang_spec.LANG_DIR_ALIASES，如 cpp14 → cpp）
    3. problems/<task>（多语言共用测试数据）
    """
    candidates = [os.path.join(problems_dir, lang, task)]
    for alias in LANG_DIR_ALIASES.get(lang, ()):
        cand = os.path.join(problems_dir, alias, task)
        if cand not in candidates:
            candidates.append(cand)
    shared = os.path.join(problems_dir, task)
    if shared not in candidates:
        candidates.append(shared)
    return candidates


def judge(
    lang: str,
    task: str,
    player: str,
    source_path: str,
    out_path: str,
    problems_dir: str = "problems",
    use_network: bool = False,
):
    """执行完整评测流程"""

    result = {
        "player": player,
        "task": task,
        "lang": lang,
        "verdict": "IE",
        "score": 0,
        "total_score": 0,
        "tests": [],
        "compile_msg": "",
        "time_ms": 0,
        "max_time_ms": 0,
        "max_mem_kb": 0,
        "network_disabled": False,
        "warnings": [],
        "limits": {},
        "checker": {},
        "subtasks": [],
        "subtask_mode": DEFAULT_SUBTASK_MODE,
        "io": DEFAULT_IO,
        "io_name": "",
        "judge_mode": DEFAULT_JUDGE_MODE,
        "problem_dir": "",
    }

    # 参数校验
    if lang not in SUPPORTED:
        result["verdict"] = "IE"
        result["compile_msg"] = f"不支持的语言: {lang}"
        _write_result(result, out_path)
        return

    if not _SAFE_NAME_RE.match(task) or not _SAFE_NAME_RE.match(player):
        result["verdict"] = "IE"
        result["compile_msg"] = "非法 task 或 player 名"
        _write_result(result, out_path)
        return

    if not os.path.exists(source_path):
        result["verdict"] = "IE"
        result["compile_msg"] = "源文件不存在"
        _write_result(result, out_path)
        return

    # 题目目录：problems/<lang>/<task> → 语言别名目录（如 cpp14 → cpp）
    #  → problems/<task>（多语言共用测试数据）
    task_candidates = _task_dir_candidates(problems_dir, lang, task)
    task_dir = next(
        (d for d in task_candidates if os.path.isdir(d)), None)
    if task_dir is None:
        result["verdict"] = "IE"
        result["compile_msg"] = (
            "题目目录不存在，已尝试: " + " / ".join(str(d) for d in task_candidates))
        _write_result(result, out_path)
        return
    result["problem_dir"] = task_dir

    # 读取 meta（题目 > 语言 > 代码保底）
    meta = load_meta(task_dir, lang)
    tle_ms = meta["tle_ms"]
    ml_mb = meta["ml_mb"]
    points = meta["points"]
    compare_mode = meta["compare"]
    compile_tle = meta["compile_tle"]
    fsize_mb = meta["fsize_mb"]
    nproc = meta["nproc"]
    result["total_score"] = points
    result["limits"] = {
        "tle_ms": tle_ms,
        "ml_mb": ml_mb,
        "compile_tle": compile_tle,
        "fsize_mb": fsize_mb,
        "nproc": nproc,
        "compare": compare_mode,
    }

    # SPJ / 自定义 checker：路径与类型先校验（配置错误尽早暴露，别浪费一次编译）
    checker_rel = meta.get("checker") or ""
    checker_tle_ms = meta["checker_tle_ms"]
    checker_compile_tle = (meta["checker_compile_tle"]
                           if meta["checker_compile_tle"] is not None
                           else compile_tle)
    checker_info = None
    checker_cmd = None
    if checker_rel:
        result["limits"]["checker"] = checker_rel
        checker_info = inspect_checker(task_dir, checker_rel)
        result["checker"] = {
            "path": checker_rel,
            "type": checker_info.get("type", ""),
            "tle_ms": checker_tle_ms,
        }
        if not checker_info["ok"]:
            result["verdict"] = "IE"
            result["compile_msg"] = checker_info["msg"]
            _write_result(result, out_path)
            return

    # I/O 模式与赛制
    io_mode = meta["io"]
    io_name = meta["io_name"] or task.lower()
    if not _SAFE_IO_NAME_RE.match(io_name):
        result["warnings"].append(
            f"io_name 含非法字符（{io_name}），已回退为 {task.lower()}")
        io_name = task.lower()
    stop_on_first = meta["stop_on_first"]
    judge_mode = meta["judge_mode"]
    subtask_mode = meta["subtask_mode"]
    result["io"] = io_mode
    result["io_name"] = io_name if io_mode == "file" else ""
    result["judge_mode"] = judge_mode
    result["subtask_mode"] = subtask_mode

    # 断网检测
    if not use_network:
        if _check_unshare():
            result["network_disabled"] = True
        else:
            detail = f": {_UNSHARE_ERR}" if _UNSHARE_ERR else ""
            result["warnings"].append(f"unshare 不可用，无法断网，已降级运行{detail}")

    # 创建临时工作目录
    with tempfile.TemporaryDirectory(prefix="judge_") as workdir:
        # 复制源文件到工作目录（Java 等语言对文件名有硬性要求）
        conf = SUPPORTED[lang]
        src_name = conf.get("src_name") or f"main{conf['ext']}"
        src_in_work = os.path.join(workdir, src_name)
        shutil.copy2(source_path, src_in_work)

        # 编译
        binary = os.path.join(workdir, "main")
        compile_result = compile_src(lang, src_in_work, workdir, binary,
                                     compile_tle, ml_mb=ml_mb)
        if not compile_result["ok"]:
            result["verdict"] = "IE" if compile_result.get("ie") else "CE"
            result["compile_msg"] = compile_result["msg"]
            _write_result(result, out_path)
            return

        # 编译 / 准备 checker：选手代码编译成功之后、跑测试点之前，同一评测只做一次。
        # 不套 unshare（checker 是题库作者提供的可信代码，且 testlib 不需要网络）。
        if checker_info is not None and checker_info["ok"]:
            checker_build = compile_checker(
                checker_info, task_dir, workdir, checker_compile_tle)
            if not checker_build["ok"]:
                result["verdict"] = "IE"
                result["compile_msg"] = checker_build["msg"]
                _write_result(result, out_path)
                return
            checker_cmd = checker_build["cmd"]

        # 查找测试用例
        tests_dir = os.path.join(task_dir, "tests")
        if not os.path.isdir(tests_dir):
            result["verdict"] = "IE"
            result["compile_msg"] = "测试用例目录不存在"
            _write_result(result, out_path)
            return

        # 收集 .in 文件
        test_files = sorted([
            f[:-3] for f in os.listdir(tests_dir)
            if f.endswith(".in")
        ])

        if not test_files:
            result["verdict"] = "IE"
            result["compile_msg"] = "没有找到测试用例"
            _write_result(result, out_path)
            return

        # 解析子任务（IOI 赛制）：子任务内全部用例 AC 才拿该子任务的分
        subtasks, subtask_warnings = _parse_subtasks(
            meta.get("subtasks_raw"), test_files, points)
        result["warnings"].extend(subtask_warnings)
        if subtasks:
            if stop_on_first:
                result["warnings"].append(
                    "已定义 subtasks，忽略 ACM 的遇错即停，改为跑满全部测试点")
                stop_on_first = False
            result["judge_mode"] = "ioi"
            st_total = round(sum(st["points"] for st in subtasks), 2)
            if abs(st_total - points) > 1e-6:
                result["warnings"].append(
                    f"子任务总分 {st_total} 与题目 points {points} 不一致，以子任务总和为准")
            result["total_score"] = st_total
            covered = {n for st in subtasks for n in st["tests"]}
            uncovered = [n for n in test_files if n not in covered]
            if uncovered:
                result["warnings"].append(
                    f"用例 {', '.join(uncovered)} 未纳入任何子任务，不计分")
        elif judge_mode == "ioi":
            result["warnings"].append(
                "judge_mode=ioi 但没有可用的 subtasks，已退回按测试点计分")
            result["judge_mode"] = "oi"
        subtask_of = {n: st["id"] for st in subtasks for n in st["tests"]}

        # 逐个测试
        per_test_score = points / len(test_files)
        test_verdicts = {}
        total_time = 0
        max_time = 0
        max_mem = 0
        raw_total = 0.0
        checker_partial_warned = False

        for test_name in test_files:
            in_path = os.path.join(tests_dir, f"{test_name}.in")
            ans_path = os.path.join(tests_dir, f"{test_name}.ans")

            # 读取输入
            with open(in_path, "rb") as f:
                stdin_data = f.read()

            # 有 checker 时答案文件直接交给 checker，不再解码参与 compare。
            # 无 checker 时：读取期望输出（不存在则视为空答案）；
            # 用二进制读 + 宽松解码：非 UTF-8 的答案（如 GBK）不会让整个评测崩溃。
            want = ""
            if checker_cmd is None and os.path.exists(ans_path):
                with open(ans_path, "rb") as f:
                    raw_ans = f.read()
                try:
                    want = raw_ans.decode("utf-8")
                except UnicodeDecodeError:
                    want = raw_ans.decode("utf-8", "replace")
                    result["warnings"].append(
                        f"答案文件 {test_name}.ans 不是合法 UTF-8，已按替换字符比较"
                    )

            # 运行
            run_result = run_one(
                lang=lang,
                binary=binary,
                src=src_in_work,
                stdin_data=stdin_data,
                tle_ms=tle_ms,
                ml_mb=ml_mb,
                workdir=workdir,
                use_network=use_network,
                fsize_mb=fsize_mb,
                nproc=nproc,
                io_mode=io_mode,
                io_name=io_name,
            )

            if run_result.get("out_missing"):
                result["warnings"].append(
                    f"用例 {test_name}: 程序未生成输出文件 {io_name}.out（按空输出比对）")

            total_time += run_result["time_ms"]
            max_time = max(max_time, run_result["time_ms"])
            test_mem = run_result.get("mem_kb") or 0
            max_mem = max(max_mem, test_mem)

            test_verdict = run_result["verdict"]
            test_score = 0.0
            checker_msg = ""
            checker_ie = False

            if test_verdict == "OK":
                if checker_cmd is not None:
                    # 有 checker 时忽略 compare：退出码 0 一个点满分，
                    # 1/2 是 WA，7 是部分分，其余是 checker 自身故障（IE）
                    checker_result = judge_with_checker(
                        checker_cmd, test_name, in_path, ans_path,
                        run_result["stdout"], workdir, checker_tle_ms,
                        per_test_score)
                    test_verdict = checker_result["verdict"]
                    checker_msg = checker_result["msg"]
                    if checker_result["ie"]:
                        checker_ie = True
                    else:
                        test_score = checker_result["score"]
                        if (subtasks and test_verdict == "WA"
                                and test_score > 0):
                            # 子任务按 AC 点计数，部分分没法折算成比例
                            test_score = 0.0
                            if not checker_partial_warned:
                                result["warnings"].append(
                                    "SPJ 部分分在子任务模式下不生效"
                                    "（已按 0 分处理）")
                                checker_partial_warned = True
                else:
                    # replace 而非 ignore：非法字节必须留下痕迹，否则会被吞成空串而误判 AC
                    raw_out = run_result["stdout"]
                    try:
                        got = raw_out.decode("utf-8")
                    except UnicodeDecodeError:
                        got = raw_out.decode("utf-8", "replace")
                        result["warnings"].append(
                            f"用例 {test_name} 的输出含非 UTF-8 字节，已按替换字符比较"
                        )
                    if compare_output(got, want, compare_mode):
                        test_verdict = "AC"
                        test_score = per_test_score
                    else:
                        test_verdict = "WA"
            # TLE / MLE / RE / IE 直接沿用

            test_verdicts[test_name] = test_verdict
            entry = {
                "name": test_name,
                "verdict": test_verdict,
                # IOI 赛制下分数记在子任务上，逐点 score 只是信息位
                "score": 0.0 if subtasks else round(test_score, 2),
                "time_ms": run_result["time_ms"],
                "mem_kb": run_result.get("mem_kb"),
                "signal": run_result["signal"],
            }
            if subtasks:
                entry["subtask"] = subtask_of.get(test_name)
            # checker 模式下非 AC 的测试点带上 checker 输出（AC 点不写，避免结果膨胀）
            if checker_cmd is not None and test_verdict != "AC":
                entry["checker_msg"] = checker_msg
            result["tests"].append(entry)
            raw_total += test_score

            # checker 自身故障（IE）：该点判 IE 后不再跑后续点
            if checker_ie:
                result["warnings"].append(
                    f"用例 {test_name}: checker 故障（IE），已停止后续用例")
                break
            # ACM 赛制：遇到第一个非 AC 即停；OI 赛制：跑满全部测试点
            if test_verdict != "AC" and stop_on_first:
                break

        # 计分
        if subtasks:
            sub_results = []
            for st in subtasks:
                names = st["tests"]
                n = len(names)
                passed = sum(1 for t in names if test_verdicts.get(t) == "AC")
                if subtask_mode == "bundle":
                    # 捆绑式（标准 IOI）：子任务内全部 AC 才拿满分，否则 0 分
                    sc = round(st["points"], 2) if n and passed == n else 0.0
                else:
                    # per_test：按测试点比例，过 k/n 个点拿 k/n 的分数
                    sc = round(st["points"] * passed / n, 2) if n else 0.0
                sub_results.append({
                    "id": st["id"],
                    "points": round(st["points"], 2),
                    "score": sc,
                    "verdict": "AC" if n and passed == n else "WA",
                    "passed": passed,
                    "total": n,
                    "tests": names,
                })
            result["subtasks"] = sub_results
            result["score"] = round(sum(x["score"] for x in sub_results), 2)
        else:
            # 普通模式：未舍入的分值累加，避免 100/3 这类题目算出 99.99
            result["score"] = round(raw_total, 2)
        result["time_ms"] = total_time
        result["max_time_ms"] = max_time
        result["max_mem_kb"] = max_mem

        # 最终判定
        if result["tests"] and all(t["verdict"] == "AC" for t in result["tests"]):
            result["verdict"] = "AC"
        else:
            # 取第一个非 AC 的 verdict
            for t in result["tests"]:
                if t["verdict"] != "AC":
                    result["verdict"] = t["verdict"]
                    break

    _write_result(result, out_path)


def _write_result(result: dict, out_path: str):
    """写出结果 JSON（同时打印到标准输出）"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


# ==================== CLI ====================
def main():
    parser = argparse.ArgumentParser(description="OJ 评测脚本")
    parser.add_argument("--lang", required=True, choices=list(SUPPORTED.keys()),
                        help="语言: " + " / ".join(SUPPORTED.keys()))
    parser.add_argument("--task", required=True,
                        help="题目名：problems/<lang>/<task>，与语言无关的题可放 problems/<task>")
    parser.add_argument("--player", required=True, help="选手名（仅字母数字下划线短横线）")
    parser.add_argument("--source", required=True, help="源文件路径")
    parser.add_argument("--out", default="out/result.json", help="结果输出路径")
    parser.add_argument("--problems", default="problems", help="题目根目录")
    parser.add_argument("--allow-network", action="store_true",
                        help="允许网络访问（默认断网）")

    args = parser.parse_args()

    judge(
        lang=args.lang,
        task=args.task,
        player=args.player,
        source_path=args.source,
        out_path=args.out,
        problems_dir=args.problems,
        use_network=args.allow_network,
    )


if __name__ == "__main__":
    main()
