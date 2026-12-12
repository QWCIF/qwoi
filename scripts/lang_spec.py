"""
语言配置模块
定义各语言的编译命令、运行命令、文件扩展名、默认资源限制。

配置优先级（高 → 低）：
  1. 题目配置  problems/<lang>/<TASK>/meta.yml
               （找不到时按 LANG_DIR_ALIASES 找语言别名目录，
                最后回退到共用目录 problems/<TASK>/meta.yml）
  2. 语言配置  本文件 SUPPORTED[lang]["limits"]
  3. 代码保底  本文件末尾的 DEFAULT_* 常量

compile_cmd / run_cmd 使用模板占位符：
  {src}       源文件绝对路径
  {bin}       编译产物绝对路径
  {workdir}   本次评测的临时工作目录
  {ml_mb}     本次生效的内存限制（MB）
  {mem_opt}   内存限制参数；展开为 0 个或 1 个命令行参数（见 "mem_flag"）

可选字段：
  "src_name"    固定源文件名（默认 main{ext}）。Java 要求 public class Main 且文件名必须是 Main.java。
  "aux_files"   编译前写入工作目录的附加文件（如 C# 的 .csproj）。
  "mem_flag"    注入 {mem_opt} 的参数模板，ml_mb > 0 时生效。
  "env"         运行时追加的环境变量，支持 {ml_mb} / {ml_mb_hex} 占位符。
  "rlimit_as"   是否施加 RLIMIT_AS（默认 True）。JVM / .NET / Go / V8 会预留
                数 GB 虚拟地址空间，对它们设 RLIMIT_AS 会让程序根本起不来，
                因此这些语言改为通过 mem_flag / env 限制真实内存占用。

limits 中的每一项都可以被 meta.yml 覆盖；数值 0 表示"不设置该限制"。
"""

# C# 单文件工程骨架：{tfm} 由评测器按本机 SDK 主版本号填（如 net8.0 / net10.0）
CS_PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>{tfm}</TargetFramework>
    <AssemblyName>main</AssemblyName>
    <Nullable>disable</Nullable>
    <ImplicitUsings>disable</ImplicitUsings>
    <InvariantGlobalization>true</InvariantGlobalization>
    <SatelliteResourceLanguages>en</SatelliteResourceLanguages>
  </PropertyGroup>
</Project>
"""

SUPPORTED = {
    # ==================== C ====================
    "c": {
        "ext": ".c",
        "compile_cmd": [
            "gcc",
            "-O2",
            "-std=c17",
            "-DONLINE_JUDGE",
            "-fno-asm",
            "-fno-inline",
            "-Wall",
            "{src}",
            "-o", "{bin}",
        ],
        "run_cmd": ["{bin}"],
        "limits": {
            "tle_ms": 1000,
            "ml_mb": 256,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== C++14 ====================
    "cpp14": {
        "ext": ".cpp",
        "compile_cmd": [
            "g++",
            "-O2",
            "-std=c++14",
            "-DONLINE_JUDGE",
            "-fno-asm",
            "-fno-inline",
            "-Wall",
            "{src}",
            "-o", "{bin}",
        ],
        "run_cmd": ["{bin}"],
        "limits": {
            "tle_ms": 1000,
            "ml_mb": 256,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== C++17 ====================
    "cpp": {
        "ext": ".cpp",
        "compile_cmd": [
            "g++",
            "-O2",
            "-std=c++17",
            "-DONLINE_JUDGE",
            "-fno-asm",
            "-fno-inline",
            "-Wall",
            "{src}",
            "-o", "{bin}",
        ],
        "run_cmd": ["{bin}"],    # 运行命令模板
        # ---- 语言级默认限制（第 2 层配置）----
        "limits": {
            "tle_ms": 1000,      # 时间限制（毫秒，按 wall clock 判定）
            "ml_mb": 256,        # 内存限制（MB，RLIMIT_AS）
            "compile_tle": 30,   # 编译超时（秒）
            "fsize_mb": 0,       # 单文件写入上限（MB），0 = 不限制
            "nproc": 0,          # 进程/线程数上限，0 = 不限制
        },
    },
    # ==================== Python 3 ====================
    "py": {
        "ext": ".py",
        "compile_cmd": None,     # Python 不需要编译
        # -S: 不加载 site 模块
        # -E: 忽略 PYTHON* 环境变量
        # -s: 不加载用户 site-packages
        # -B: 不写 .pyc 文件
        "run_cmd": [
            "python3",
            "-S", "-E", "-s", "-B",
            "{src}",
        ],
        # ---- 语言级默认限制（第 2 层配置）----
        "limits": {
            "tle_ms": 1000,
            "ml_mb": 256,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== Java 17 ====================
    "java": {
        "ext": ".java",
        # 只能评测 Top-Level 类名为 Main 的提交（Java 语言本身的限制）
        "src_name": "Main.java",
        "compile_cmd": [
            "javac",
            "-encoding", "UTF-8",
            "-d", "{workdir}",
            "{src}",
        ],
        "run_cmd": [
            "java",
            "{mem_opt}",
            "-Xss64m",                 # 深递归题目别让 JVM 默认 1MB 栈直接崩
            "-XX:+UseSerialGC",
            "-Dfile.encoding=UTF-8",
            "-cp", "{workdir}",
            "Main",
        ],
        # JVM 启动就要预留数 GB 虚拟地址空间，RLIMIT_AS 256MB 会直接起不来
        "rlimit_as": False,
        "mem_flag": "-Xmx{ml_mb}m",
        "limits": {
            "tle_ms": 3000,      # JVM 启动 + JIT 预热都要计入
            "ml_mb": 512,
            "compile_tle": 60,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== Rust ====================
    "rust": {
        "ext": ".rs",
        "compile_cmd": [
            "rustc",
            "--edition", "2021",
            "-O",
            "-C", "debuginfo=0",
            "-o", "{bin}",
            "{src}",
        ],
        "run_cmd": ["{bin}"],
        "limits": {
            "tle_ms": 2000,
            "ml_mb": 256,
            "compile_tle": 90,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== Go ====================
    "go": {
        "ext": ".go",
        "compile_cmd": ["go", "build", "-o", "{bin}", "{src}"],
        "run_cmd": ["{bin}"],
        # Go runtime 会预留大量虚拟地址空间，RLIMIT_AS 容易误杀
        "rlimit_as": False,
        # GOMEMLIMIT 是软限制：超过后疯狂 GC，不保证抛 OOM
        # GOTOOLCHAIN=local：禁止为满足 go 指令去联网下载新工具链
        "env": {"GOMEMLIMIT": "{ml_mb}MiB", "GOTOOLCHAIN": "local"},
        "limits": {
            "tle_ms": 2000,
            "ml_mb": 512,
            "compile_tle": 120,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== JavaScript (Node.js) ====================
    "js": {
        "ext": ".js",
        "compile_cmd": ["node", "--check", "{src}"],
        "run_cmd": ["node", "{mem_opt}", "{src}"],
        # V8 的指针压缩会预留 4GB 级虚拟空间
        "rlimit_as": False,
        "mem_flag": "--max-old-space-size={ml_mb}",
        "limits": {
            "tle_ms": 2000,
            "ml_mb": 512,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== C# (.NET) ====================
    "cs": {
        "ext": ".cs",
        "aux_files": {"judge.csproj": CS_PROJECT},
        "compile_cmd": [
            "dotnet", "build", "{workdir}",
            "--nologo", "-v", "q",
            "-c", "Release",
            "-o", "{workdir}/bin",
        ],
        "run_cmd": ["{workdir}/bin/main"],
        # CoreCLR 同样需要 GB 级虚拟地址空间
        "rlimit_as": False,
        # 0x... 十六进制字节数，超过即抛 OutOfMemoryException
        "env": {
            "DOTNET_GCHeapHardLimit": "{ml_mb_hex}",
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
            "DOTNET_NOLOGO": "1",
            "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        },
        "limits": {
            "tle_ms": 3000,
            "ml_mb": 512,
            "compile_tle": 180,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== PHP ====================
    "php": {
        "ext": ".php",
        "compile_cmd": ["php", "-l", "{src}"],
        "run_cmd": ["php", "{src}"],
        "limits": {
            "tle_ms": 2000,
            "ml_mb": 256,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
    # ==================== Ruby ====================
    "rb": {
        "ext": ".rb",
        "compile_cmd": ["ruby", "-c", "{src}"],
        "run_cmd": ["ruby", "{src}"],
        "limits": {
            "tle_ms": 2000,
            "ml_mb": 256,
            "compile_tle": 30,
            "fsize_mb": 0,
            "nproc": 0,
        },
    },
}

# ==================== SPJ / 自定义 checker ====================
# 按扩展名识别 checker 类型（扩展名一律转小写后查表）：
#   cpp / c  先编译成可执行文件，再按 <input> <选手输出> <答案> 调用
#   py       不编译，直接用当前 Python 解释器运行
# compiler 为 None 表示解释执行。编译命令由 run_tests.py 组装：
#   <compiler> -O2 <std> -pipe -I <题目目录绝对路径> -o <workdir>/checker <checker 绝对路径>
CHECKER_TYPES = {
    ".cpp": {"type": "cpp", "compiler": "g++", "std": "-std=c++17"},
    ".cc": {"type": "cpp", "compiler": "g++", "std": "-std=c++17"},
    ".cxx": {"type": "cpp", "compiler": "g++", "std": "-std=c++17"},
    ".c": {"type": "c", "compiler": "gcc", "std": "-std=c17"},
    ".py": {"type": "py", "compiler": None},
}

# 语言目录别名：题目数据通常按「主力语言」建目录，同一份数据可能同时适用多个语言。
# judge() 查题顺序：problems/<lang>/<task> → problems/<alias>/<task> → problems/<task>。
LANG_DIR_ALIASES = {
    "cpp14": ("cpp",),
    "cpp": ("cpp14",),
    # cpp17 / python3 暂未进 SUPPORTED，先把映射留好，将来加语言时直接生效
    "cpp17": ("cpp", "cpp14"),
    "py": ("python3",),
    "python3": ("py",),
}

# ==================== 第 3 层：代码保底 ====================
DEFAULT_TLE_MS = 1000       # 1 秒
DEFAULT_ML_MB = 256         # 256 MB
DEFAULT_POINTS = 100
DEFAULT_COMPARE = "normalize"
DEFAULT_COMPILE_TLE = 30    # 编译超时秒数
DEFAULT_FSIZE_MB = 0        # 0 = 不限制单文件写入
DEFAULT_NPROC = 0           # 0 = 不限制进程/线程数

# SPJ / 自定义 checker 单次运行超时（毫秒），可用 meta.yml 的 checker_tle_ms 覆盖
DEFAULT_CHECKER_TLE_MS = 10000

# I/O 模式：stdio = 标准输入输出；file = OI 式文件读写（<题目名>.in / <题目名>.out）
DEFAULT_IO = "stdio"

# 赛制（judge_mode）：
#   acm  = 遇到第一个非 AC 用例即停（省时间）
#   oi   = 跑满全部测试点、每个测试点独立计分（默认）
#   ioi  = 跑满全部测试点、按 subtasks 定义的子任务整体计分
#          （meta.yml 里定义了 subtasks 时自动启用）
DEFAULT_JUDGE_MODE = "oi"

# 兜底：judge_mode 缺省时是否遇错即停。与 DEFAULT_JUDGE_MODE 保持一致。
DEFAULT_STOP_ON_FIRST = False

# 子任务（subtasks）内部怎么给分：
#   per_test = 按测试点比例给分：子任务有 n 个点、拿 k 个 AC，得 points * k / n（默认）
#   bundle   = 捆绑式（标准 IOI）：子任务内全部 AC 才拿满分，否则 0 分
DEFAULT_SUBTASK_MODE = "per_test"
