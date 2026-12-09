![HarnessAMS：工程师坐在车厢里，机器人驾车，两匹马 —— LLM 与 EDA TOOLS —— 出力拉车](docs/images/cover.png)

# HarnessAMS-SmartAnaSim

**中文** | [English](README.md)

<!-- 简介＝插件 locale 的 meta.description（`src/locale/zh.json`）原文，逐字对齐；改文案先改 locale。 -->
**简介**：SmartAnaSim实现了对 EDA 工具的CLI化改造，并提供了对snp等数据格式的直接计算功能。主要功能为：运行前把关网表、处理 S 参数、拼装原理图往返命令、按需诊断运行数据——另附可直接运行的扫描 worker 与解析脚本，以及随包的配置技能。纯工具、可单独安装。

## 关联文档

| 文档 | 内容 |
|---|---|
| [HarnessAMS 仓 README](https://github.com/THUjry/HarnessAMS/blob/main/README-zh.md) | 顶层插件：安装四步、设计哲学、插件分工总览、安全边界 |
| [HarnessAMS 仓 `docs/dependenciesIntro.md`](https://github.com/THUjry/HarnessAMS/blob/main/docs/dependenciesIntro.md) | 依赖组件：DSH 宿主、dsh-ssh 远程通道、Windows 工作区权限，以及本仓在链路里的分工 |
| 技能 `skills/smart-spectre/` | 根页＋六个伴页＋自带脚本与 `result_examples/` |
| 脚本 `scripts/{common,spectre,snp}/` | 扫描 worker、psfascii 解析器、S 参数计算、公共扫描引擎与纯标准库兜底 |
| 测试 `tests/` | 自测与夹具；功能↔测试映射见 `src/AGENTS.md` 的 Test map 表 |
| `PUBLISH.md` / `CHANGELOG.md` / `SECURITY.md` | 发布 runbook、变更记录、安全策略 |

## 1. 设计哲学

**纯工具，可单独跑。** 6 个工具各自注册、各自有描述；解析与诊断脚本是普通 Python，任何有 Python 的主机都能直接跑。本仓覆盖“网表对不对、数据怎么读、原理图怎么往返、结果坏没坏”四件事，扫描的提交、监控与取回由顶层插件负责。

**网表是接口。** 运行目录的唯一契约是 `template*.scs`＋`sweep_config.json`：模板用 `@@P@@` 占位、按参数名引用，配置描述参数网格、扫描模式、Spectre 命令与参数、输出格式、模板文件、超时与并行度。契约本身是可读文本，格式公开、状态都在文件里。

**数据不进上下文。** 原始 psfascii 可能很大，塞进模型上下文既贵又容易丢信息；解析与指标计算是脚本、在数据所在主机跑，模型只看浓缩后的结论。工具面只保留“必须工具形状”的能力。

**检查前置，产物为零。** 预检在提交前完成，坏网表在进入仿真器之前就被拦下（需要时由人工复核后显式放行）；`gen_vsch_*` 输出可运行的命令与 SKILL 文本，写入动作交给人；`post_check` 输出诊断报告，数据保持原样。

## 2. 安装与环境要求

### 环境要求

- **Python 3**：扫描 worker、psfascii 解析、S 参数计算与数据诊断都是普通 Python 脚本，PATH 里的 `python` 需可用。
- **Spectre**：跑扫描时，执行扫描的那台机器需要 Spectre 及其 license。6 个工具本身是纯文件操作——预检在 JS 里完成，S 参数读已有数据，往返工具拼文本——装完即用。
- **PDK**：预检只读网表与 include 行，模型库文件留在原处。

### 安装

装好 DSH 之后，通过插件页的「添加插件」＋ GitHub 链接即可安装本插件。

启动 DSH（`dsh --profile web`），在插件页点右上角的「添加插件」，把下面这条链接粘进输入框并确认：

```
https://github.com/THUjry/dsh-harnessams-SmartAnaSim
```

安装过程会把本仓当作 npm 包拉取、写进当前 profile 并激活；结束时插件页会多出 HarnessAMS-SmartAnaSim 一行，确认它是开启状态，重启一次 DSH 让新成员生效。要用顶层 HarnessAMS 的扫描通道与报告时，按同样方式再加上 dsh-ssh 与 HarnessAMS；单独使用时，本插件自足。

## 3. 工具面

### 3.1 功能总览

| 功能块 | 做什么 | 对应工具 / 技能 |
|---|---|---|
| 网表预检 | 纯 JS 检查，不执行、不写盘：格式、扫描参数、理想 R/C/L 值域、乘数门、保留字与标识符、模板长度门 | `spectre_pre_check` |
| S 参数 | 先转换后提取：Touchstone / psfascii / params CSV → 逐频 S/Z/Y 曲线 CSV＋摘要；再从那份 CSV 提取变压器、电感、传输线、耦合线参数 | `snp_read`、`snp_extract` |
| Virtuoso 往返 | 只拼装可运行的命令/SKILL 文本，不执行、不落盘；失败时把原文粘进已开 CIW 作为回退 | `gen_vsch_import`、`gen_vsch_export` |
| 运行后诊断 | 收集式数据完整性扫描，分类出报告，不修数据 | `post_check` |
| 脚本面 | 扫描 worker 与 psfascii 解析器用普通 Python 直接跑，数据不搬进上下文 | `scripts/spectre/*.py` |
| 配置技能 | 根页＋六个伴页：CLI 用法、语法与保留字、导入导出配方、PCell CDF 调用、ADE setup 直读 | 技能 `smart-spectre` |

结果解析做成**脚本面**；`post_check` 是其中唯一取工具形状的一个——结果为空或不完整时，它是一次诊断动作，而不是流水线的一步。

### 3.2 网表预检：五族＋长度门

- **格式**：`simulator lang=spectre`、拒绝 SPICE 指令、LF/ASCII、禁科学计数法（只许 SI 后缀或纯小数）、裸几何数字按米解释；
- **扫描参数**：`@@P@@` 与 `sweep_config.json` 的参数存在性双向对应；`@@temperature@@` 在 simulatorOptions 行上豁免（未声明只给 warning，worker 自动填 27 ℃），其余未声明占位符报错；include-only 扫描可以没有 parameters 语句；
- **值域**：理想 R/C/L 只收字面量或裸参数名（表达式拒），范围 R 0.1 Ω–1 MΩ、C 1 fF–1 µF、L 0.1 pH–10 nH；`r/c/l=0` 视为合法退化元件；`nf` 1–128 正整数，≥`nf_warn`（默认 50）告警；`m` 默认拒（含 `m=1`），同行 `// m-release` 放行后 1–1000；
- **保留字**：instance/subckt/model/net/parameter 名位撞官方合并表即错（`in`/`out`/`input`/`output`/`invisible`/`unprotect`/`visible` 作网名合法；`m` 归乘数门管）；
- **标识符**：`^[A-Za-z_][A-Za-z0-9_]*$`；网名另许纯整数与 `!`；反斜杠转义一律禁；
- **长度**：模板 >10 KB 告警、>100 KB 拒绝（大定义拆文件再 include）。

每族都按逻辑行判断：行尾 `//` 注释与反斜杠续行先折叠，值/计数法/参数/占位符检查读代码半边，`m-release` 放行读注释半边。检查参数＝内置缺省，可选的 `check_params` 参数按键合并其上（不合法的键保留缺省并告警）；托管扫描流程以此传入会话确认表，直接调用方可手写一份——格式见 smart-spectre 技能。发现列表上限 50 条并带 `(+N more …)` 尾注，计数保留全量。

### 3.3 worker 与解析

worker 是普通 Python 脚本，负责把每个参数点写成 `NN/netlist.scs`、跑 Spectre、收 `NN/netlist.scs.raw/`（psfascii）、`NN/spectre.out`、`NN/point_meta.json`；它把自己测到的工具链（解释器、解析到的 Spectre、主机名）记进 `sweep_progress.json`，顶层仓的自检可以把这些值钉到项目配置里。默认命令参数去重后为 `+lqtimeout 900`、`-maxw 5`、`-maxn 5`、`++aps`（`+preset aps` 会触发 SPECTRE-132）、`+mt`、`+logstatus`；`csh -c` 启动路径对每个 token 做引号处理。扫描值回写一律带 SI 后缀，交叉网格超过 2000 组合按配置错误拒绝。逐点结果除成功/失败外还有第三态 `partial`（退出码非零但 raw 产物存在），三者之和等于 `completed`。worker 在跑第一个点之前先往 `sweep_progress.json` 写一帧起始进度（`running`、0/N），之后每 30 s 刷新一次；它不读 raw 目录下的 `*.info`——逐点的 `signals_available` 只列扫频文件，`signals_from: psf_info` 是唯一读它们的开关。

解析器把 psfascii（`ac.ac`、`dc*.dc`、`tran*.tran`、`*.info`）转成逐点 JSON（Re/Im 对＋索引），可选长 CSV。入口是软的：每个点的失败折进结果对象（`success|partial|failure|error`），批处理不在坏点上停；访问器是硬的：`scalar`/`vector`/`axis`/`frequency_hz` 在规则违反时抛错。非扫描 VALUE 行会把一层 STRUCT 摊平成 `M1:gm`、`M1:gds`；不符合任何形状的行变成 warning，不静默丢。`--raw-dir` 也可以直接指向一个独立的 `.sp` 文件。

### 3.4 S 参数

链是严格的“先转换、再提取”：`snp_read` 接受 Touchstone v1（`.s1p`–`.sNp`）、Spectre psfascii `sp.sp`（S/Y/Z）或 params CSV，写出逐频 S/Z/Y 曲线 CSV（`%.17g` 无损往返）与摘要（头部信息、频带统计、互易性诊断）；`snp_extract` 只接受这份 params CSV，原始 `.sNp`/`sp.sp` 会以退出码 2 提示先转换。所有数学在 Z 参数上做，端口参考阻抗参与计算。

`snp_extract` 的类型：transformer（2–6 端口，L1/L2、Q1/Q2、k、两个 SRF、Gmax）、inductor（1–3 端口，L/Q/SRF）、tl（2 或 4 端口差分，Zc/γl/θ，`--length-m` 加 εeff 与单位长度损耗）、coupled_tl（4 或 8 端口差分，偶/奇模 Z0e/Z0o/θ/k 与 `theory_ok`，门限默认 5.0e-2、按已验证参考耦合器的 4 倍标定，可用 `--theory-gate` 覆盖）。端口模型支持 `coil`/`coil1`/`coil2`/`ct` 映射与 `--se` 接地；不物理的结果会调整端口方案并回显 `port_plan`，同时以退出码 1 返回。数值后端优先 numpy，缺失时自动切到内置纯标准库回退（`SNP_FORCE_FALLBACK=1` 强制），两套结果由测试保证一致。

### 3.5 Virtuoso 往返

两个工具只拼文本，不执行：

- `gen_vsch_import`：`param`（spiceIn `-param` 参数文件，默认 `+PLACE_ONLY` 按标签连）、`cli`（独立 spiceIn 旗标，完整 place and route）、`plain_skill`（自包含 SKILL 文本：conn2Sch＋symbol＋`<cell>_tb`，可粘到已开 CIW）；
- `gen_vsch_export`：`si`（`si -batch -command nl`，需要一次性 CIW 生成的 si.env）、`ocean`（headless，每次运行隔离 CDS.log，不需要 si.env）、`cdlout`（CDL/LVS 词汇，SKILL 载体）、`plain_skill`（OCEAN/SKILL 文本，零启动）。

`netlist_file`/`devmap_file`/`run_dir`/`si_env` 是 **Virtuoso 主机路径**，刻意不锚定到会话工作区（它们指的是运行原理图工具那台机器上的文件）。headless 载体失败时，`plain_skill` 就是 F1 回退：原文粘到用户已开的 CIW，把回显拷回来。配方与坑（devmap 构造、termOrder 匹配、place_only 阶梯、si.env 生成、CDS.log 隔离、CDF 参数回写步骤）在技能页 `virtuoso-import.md`/`virtuoso-export.md`。

> **措辞约定**：本仓里“SKILL 语言 / SKILL 脚本”永远指 Cadence SKILL 语言（语言本身，不一定是磁盘上的文件）；小写 `skill` 或单独的 skill 指 DSH 插件技能（如 `smart-spectre`）。

### 3.6 运行后完整性诊断

`post_check` 是解析器严格规则的收集式反转：每个点都扫（坏点报告、不跳过），每条违规都抓并枚举（不在第一个坏点抛错），最后给一份分类 JSON 报告——问题列表含严重度/检查/点/文件/键、按检查计数、逐点记录、上限截断的问题列表、与 `sweep_progress.json` 的覆盖率对比、errlog 尾部；零文件产物。输入是 `work_dir`（扫描运行目录）或 `raw_dir`（单点原始目录），二者恰给其一。检查覆盖：覆盖率与状态算术（`completed == succeeded + failed + partial`）、每点恰好一个 `*.raw`、软入口可解析、轴规则（实数、严格递增，违规穷举）、逐信号向量规则（NaN 间隔计数）、`point_meta.signals` 标量规则、解析器丢弃的 VALUE 行。JS 侧只是编排，检查全在 `scripts/spectre/spectre_post_check.py`；Python 子进程预算 300 s，stdout 不是 JSON 时返回带最后五行的可读错误而不是解析失败。

### 3.7 配置技能 smart-spectre

技能是根页＋六个伴页：`spectre-cli`（直接运行、运行目录契约、worker 与 `sweep_config.json`、PSF 解析脚本、`post_check`、负载牵引、级联拼接）、`spectre-grammar`（模板语法、m 三档语义、保留字与标识符、按分析类型分节）、`virtuoso-import`、`virtuoso-export`、`pcell-cdf-call`（无头 PCell CDF 回调调用）、`ade-setup-read`（不起 Virtuoso 直接读 ADE XL / Maestro 落盘配置）。根页必须点名每个伴页——加载器不枚举目录。技能自带 `scripts/`（cdf 与 ade 参考脚本、sweep/loadpull/cascade 模板、grammar 页的可运行伴生 `spectre_grammar_checks.py`）与 `result_examples/`（tran/dc/ac/sp 与扫描 PSS 的真实运行数据，各带一个纯标准库独立解析器）。

### 3.8 工具族开关

每个族只要对应的 DSH 插件配置开关没有被显式设为 `false` 就注册（缺省全 `true`，即完整 6 工具面）；改配置后 cordis 热重载插件，无需重启。

```json
{ "spectre": true, "snp": true, "vsch": true, "post": true }
```

本包不带浏览器半边，所以这些开关不会出现在插件管理器的设置页——请通过 profile 配置层修改。

### 3.9 脱离插件直接用脚本

worker 与解析器都可以脱离插件直接跑：任何有 Python 的主机都行（worker 需要该主机有 Spectre）。把本仓或 npm 包放到任意目录即可，`<pkg>` 指该目录：

```bash
python <pkg>/scripts/spectre/spectre_sweep_worker.py --work-dir <run dir> [--max-parallel 8] [--spectre-cmd spectre]
python <pkg>/scripts/spectre/spectre_psf_parse.py  --work-dir <run dir> [--format csv]
```

## 4. 安全边界

- **只起普通 Python 脚本。** 插件经系统 `python` 起 `scripts/` 下的脚本；它们只在被指定的运行目录里写自己的产物，主机上的其它文件保持原样，凭据由 dsh-ssh 保管。
- **产物是静态 HTML。** 本插件把报告交给顶层插件的报告查看器；把报告暴露到不可信网络前先加认证层。
- **凭据与 SSH 连接归 dsh-ssh。** 主机、密码与连接状态都存在 dsh-ssh 的配置里。
- **PDK 硬隔离。** 预检只读网表与 include 行，模型库文件留在原处；模型段与仿真器设置只从用户提供的仿真日志来。
- **执行面收在必要处。** `spectre_pre_check` 是纯 JS；`gen_vsch_import` / `gen_vsch_export` 只拼文本；`post_check` 只出报告。worker 与解析器只在运行目录内写自己的产物。
- **数据留在数据主机。** 解析与诊断在数据所在主机跑，原始 psfascii 回到上下文的形式是浓缩结论。
- **删除与回收站由顶层插件提供。** 本包对数据只读。

### 支持的版本

| 版本 | 是否支持 |
|---|---|
| 0.1.x（预览） | 是 |

漏洞请使用本仓的 GitHub 私密报告（Security ▸ Report a vulnerability）。

许可证：[MIT](LICENSE)
