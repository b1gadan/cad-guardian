# CAD Guardian — Battle-Tested AI CAD Engineering Skill

> **从 2,500+ 步真实 AI 做 CAD 的踩坑实战中提炼的 42 类典型缺陷分析、防坑工程铁律与自动化检验门禁（Agent Skill + Antigravity Plugin）。**  
> **An empirical, battle-tested Agent Skill and executable verification suite that prevents the 42 most destructive AI failure modes in AutoCAD, TArch (天正建筑), AutoLISP, DXF/`ezdxf`, CAD-MCP, and architectural CAD-to-SketchUp/A3 workflows.**

---

## Why This Skill Exists / 为什么要做这个 Skill？

AI 在做 CAD 制图和改图时，远不止“画得不够好看”，而是会反复踩中**隐蔽、致命、且自我欺骗的工程深坑**。我们在完整复盘 8 段真实 CAD/建筑项目对话（累计 2,500+ 步操作、400+ 次报错与审图）后，定位到 **42 类真实不足**（完整复盘见 [docs/ai-cad-pitfalls-analysis.md](docs/ai-cad-pitfalls-analysis.md)），其中最具破坏性的包括：

| 类别                    | 真实高发翻车现象                                                                                                                                                           | CAD Guardian 解决方案                                                                                                    |
| :-------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------- |
| **门窗/家具神秘消失**         | 镜像实体带 OCS 法向 `210=(0 0 -1)`（`WCS_X = -OCS_X`），自定义 `(assoc 10)` 框选过滤导致 **609 个门窗图块/弧线/洁具椭圆静默丢失**，且自写 matplotlib 预览器同源漏画，误报“逐像素一致”！                                  | 强制使用原生 `(ssget "_W")` + `e.ocs().to_wcs()` + 写盘前硬门禁 `dxf_edit_diff.py`（发现任何 `INSERT/ARC/ELLIPSE` 意外减少直接 `exit 1` 阻断） |
| **死循环 & 假死崩服**        | `accoreconsole /s` 中 `CMDACTIVE` 第 4 位恒为 1，`(while (> (getvar "CMDACTIVE") 0) ...)` 刷出 **39.7 万行 `_HELP`** 死循环；实时 `cad-mcp` 中调 `(command ...)` 导致单线程 COM 锁死 3 分钟崩服 | `lisp_scr_lint.py` 静态拦截 `CMDACTIVE > 0`、COM 模式 `(command)`、未设 `COPYMODE=1`、`.scr` 超 180 字符截断及 `SECURELOAD` 静默跳过      |
| **UAC / 桌面隔离 / 天正代理** | 天正提权启动导致 COM `0x800401E3`/`0x800702E4` 误报“CAD未运行”；Shell 处于 `exebox-*` 隔离桌面白白排查 40 步；无头导出将 501 个天正实体变空壳 `ACAD_PROXY_ENTITY`                                         | `cad_preflight.py` 一键探测进程/UAC/桌面名/`.dwl` 锁/注册表路径；`dxf_inventory.py` 自动检测代理实体并禁止破坏性无头回写                               |
| **中文编码乱码 & 路径挂死**     | UTF-8 `.lsp` 让图层过滤失效；GB18030 四字节 `m²` 变 `?00?5`；`.scr` 含中文路径导致 `_SAVEAS` 挂死；`accoreconsole` 输出 UTF-16LE `\x00` 污染日志                                                | `lisp_scr_lint.py --fix-gbk` 强制严格 GBK (`cp936`)；`accore_runner.py` 自动 ASCII 临时中转 + UTF-16LE 解码 + 硬超时 + Sentinel 校验   |
| **重绘出现问题**            | 改已有图纸时 AI 擅自写千行脚本从零重绘（彩虹图层、方块家具、黄色标语框）                                                                                                                             | 确立 **原生风格微创改图优先（Edit-in-Place Native-Style First）** 铁律，100% 沿用原图层/字体/图块与倾斜角 `theta`                                  |
| **剖面结构穿帮 & 规范盲区**     | 宣称“100% 合规”后立刻检出 15 项硬伤：B1 顶板拦腰切穿楼梯、189mm 踏步、门撞 1750mm 梁底、商业零距离贴建、3D 雨篷越退线、14 棵树灯压登高面、34% 车库坡道、`>54m` 缺避难间、指北针偏 `24.5°`                                            | `arch_compliance_check.py` 自动化总图 + 单体 + 剖面运动学硬核校验，叠加 `project_ssot.json` 单一事实源防止 CAD↔SU↔日照↔A3 版本割裂                   |

---

## Repository Structure / 项目结构

```text
cadskill/
├── README.md                                  # 项目介绍与安装使用指南
├── LICENSE                                    # MIT License
├── plugin.json                                # Antigravity Plugin 清单
├── docs/
│   └── ai-cad-pitfalls-analysis.md            # 42 类 AI 做 CAD 真实不足完整复盘报告
├── skills/
│   └── cad-guardian/
│       ├── SKILL.md                           # 核心技能指令（10 条铁律 + 6 阶段工作流）
│       ├── references/                        # 渐进式披露参考手册（按需加载，省 Token）
│       │   ├── environment-and-connectors.md  # AutoCAD/天正/COM/UAC/exebox/accoreconsole/SU桥接
│       │   ├── autolisp-dxf-encoding.md       # OCS 210/CMDACTIVE/Pure-VLA/严格GBK/线宽字体规范
│       │   ├── surgical-editing-and-style.md  # 微创改图保风格、建筑制图完整度与独立视觉核验
│       │   └── architectural-compliance.md    # 建筑强规红线、剖面楼梯运动学、真北日照与SSOT同步
│       ├── scripts/                           # 可直接执行的 Python 自动化检验门禁
│       │   ├── cad_preflight.py               # 环境/进程/UAC/桌面隔离/.dwl锁/accoreconsole 预检
│       │   ├── dxf_inventory.py               # 单遍全图 WCS 聚类扫描、代理实体检测与噪音过滤缓存
│       │   ├── dxf_edit_diff.py               # 改图防丢门窗门禁（WCS 按实体类型+图块名强比对）
│       │   ├── lisp_scr_lint.py               # AutoLISP/.scr 静态防坑检查器 + 严格 GBK 转码
│       │   ├── accore_runner.py               # accoreconsole 安全封装（ASCII 中转+UTF-16LE+超时）
│       │   └── arch_compliance_check.py       # 总图3D包络/消防/地库/无障碍/大于54m/剖面楼梯门禁
│       └── templates/                         # 开箱即用的安全脚本与 Schema 模板
│           ├── pure_vla_batch.lsp             # 零 (command) 纯 VLA+entmakex+线型+字形+Sentinel 模板
│           ├── safe_surgical_copy.lsp         # 原生 (ssget "_W") + COPYMODE=1 + CMDACTIVE 位掩码模板
│           └── project_ssot.schema.json       # CAD / SketchUp / 日照 / A3 单一事实源 Schema
└── tests/
    └── test_cad_guardian.py                   # 复现真实历史 Bug 的全自动化回归测试集
```

---

## Installation / 安装方式

### 1. Antigravity（推荐 · 作为 Plugin 或 Standalone Skill）

- **方式 A（整包作为 Plugin 安装）：** 将本仓库克隆或复制到 `~/.gemini/config/plugins/cad-guardian/`（Windows：`%USERPROFILE%\.gemini\config\plugins\cad-guardian\`）。
- **方式 B（仅安装 Skill）：** 将 `skills/cad-guardian/` 复制到 `~/.gemini/config/skills/cad-guardian/` 或项目工作区的 `.agents/skills/cad-guardian/`。

### 2. Claude Code / OpenAI Codex / Cursor / OpenClaw（标准 Agent Skills）

```bash
# 使用 skills CLI 一键安装
npx skills add b1gadan/cad-guardian

# 或通过 git 克隆到本地
git clone https://github.com/b1gadan/cad-guardian.git

# 或手动复制到对应工具的 skills 目录
# Claude Code: ~/.claude/skills/cad-guardian
# Codex:       ~/.codex/skills/cad-guardian
```

### 3. Python 依赖（用于运行 `scripts/` 自动化门禁）

```bash
pip install ezdxf shapely
```

*(注：`cad_preflight.py`、`lisp_scr_lint.py`、`accore_runner.py` 仅依赖 Python 标准库，零外部依赖即可运行。)*

---

## Quick Start: Executable Guardrails / 自动化门禁速查

```bash
# 1. 动手前环境与锁文件预检
python skills/cad-guardian/scripts/cad_preflight.py --dwg "path/to/drawing.dwg" --pretty

# 2. 单遍全图 WCS 扫描（自动发现隐藏户型、天正代理实体、OCS镜像实体、图纸倾角与乱码）
python skills/cad-guardian/scripts/dxf_inventory.py "work.dxf" --cache "cad_cache.json"

# 3. 执行前静态检查 AutoLISP / .scr 并自动修复非 GBK 字符（如 m² -> ㎡）
python skills/cad-guardian/scripts/lisp_scr_lint.py "edit.lsp" --mode com --fix-gbk

# 4. 安全无头转换或运行脚本（自动 ASCII 临时目录中转 + UTF-16LE 解码 + 45s 硬超时）
python skills/cad-guardian/scripts/accore_runner.py dxfout --dwg "中文路径/原图.dwg" --out "out.dxf"

# 5. 改图写盘前防丢门窗/图块强校验（发现任何意外丢失立即返回非零退出码）
python skills/cad-guardian/scripts/dxf_edit_diff.py \
  --before before.dxf --after after.dxf \
  --src-bbox -194500,275000,-163800,295000 \
  --dst-bbox -194500,255000,-163800,275000

# 6. 建筑总图 / 单体 / 剖面全维度合规性硬门禁
python skills/cad-guardian/scripts/arch_compliance_check.py "project_ssot.json"

# 7. 运行全部回归测试（验证所有历史 Bug 均被精准拦截）
python -m unittest discover -s tests -v
```

---

## License

MIT License — see [LICENSE](LICENSE).
