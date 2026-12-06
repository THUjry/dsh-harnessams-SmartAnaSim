![HarnessAMS：工程师坐在车厢里，机器人驾车，两匹马 —— LLM 与 EDA TOOLS —— 出力拉车](docs/images/cover.png)

# HarnessAMS-SmartAnaSim

**中文** | [English](README.md)

> SmartAnaSim实现了对 EDA 工具的CLI化改造，并提供了对snp等数据格式的直接计算功能。主要功能为：运行前把关网表、处理 S 参数、拼装原理图往返命令、按需诊断运行数据——另附可直接运行的扫描 worker 与解析脚本，以及随包的配置技能。纯工具、可单独安装。
>
> 当前对外是**预览版（preview）**：npm 包尚未发布，请通过 GitHub 直装。英文版后续另写。

SmartAnaSim 是 HarnessAMS 项目里的仿真插件，但它被设计成**纯工具集**：不引用顶层插件的工具，不假设自己跑在某个 suite 里；管理扫描通道（批量提交、监控、取回）是 suite 的事，本插件只负责“网表对不对、数据怎么读、原理图怎么往返、结果坏没坏”。

## 1. 核心判断

### 1.1 纯工具独立可用

7 个工具各自注册、各自有描述，不依赖 HarnessAMS 顶层；worker 与解析/诊断脚本可以直接用系统 Python 跑。这样做的目的不是“拆得干净”，而是让仿真能力可以脱离界面与编排单独使用：用户在自己的终端里跑 worker，得到的产物与 suite 里跑出来的完全一致。

### 1.2 网表是接口

运行目录的唯一契约是 `template*.scs`＋`sweep_config.json`。模板里用 `@@P@@` 占位参数与 include 行（路径或 `section=` 值可以扫描，dspf/corner 都走这条路），电路按参数名引用；`sweep_config.json` 描述参数网格、扫描模式、Spectre 命令与参数、输出格式、模板文件、超时与并行度。没有私有格式、没有 GUI 状态、没有“点出来的配置”。

### 1.3 数据不进上下文

解析与指标计算是脚本，不是工具。原始 psfascii 可能很大，把它塞进模型上下文既贵又容易丢信息；正确做法是让脚本在数据所在的主机上跑，模型只看浓缩后的结论。工具面只保留“必须工具形状”的能力，数据加工交给脚本。

### 1.4 检查前置且可解释

预检不是“跑一下看看”，而是五族规则的确定性检查：格式、扫描参数、值域、保留字、标识符。每条错误都报规则与位置；能修的直接给出修法，不能修的说清楚为什么。检查在提交前完成，坏网表不进仿真器；确有需要时留 `no_pre_check` 逃生门，复核后放行。

### 1.5 零文件产物、不执行

`gen_vsch_import`/`gen_vsch_export` 只拼装可运行的命令/SKILL 文本，不执行、不写文件；`spectre_pre_check` 是纯 JS，读了就返回；`post_check` 只出报告，不修数据、不落盘。这是刻意的约束：环境相关的执行（cds.lib、license、安装根）交给调用者，工具只负责把“该跑什么”组装对。

### 1.6 PDK 硬隔离

预检只认网表里的 include 行，不读模型库文件；模型段与仿真器设置来自用户提供的仿真日志，不从 PDK 目录里取。需要换工艺/换 corner 时，改的是 include 行与 `section=`，不是让模型去翻模型文件。

### 1.7 按需加载

`snp_read`/`snp_extract` 注册为 `deferLoading`，只有先调用常驻的 `snp_guide` 才会出现在模型可见的工具声明里。这样纯 Spectre 会话不必为 S 参数工具付声明 token；需要时再展开，激活是单向的、按 agent 会话记忆，重启后模型自我恢复（再调一次 `snp_guide`）。

## 2. 具体做了什么

### 2.1 工具面（7）

| 族 | 工具 | 运行位置 | 说明 |
|---|---|---|---|
| Spectre | `spectre_pre_check` | 插件宿主 | 纯 JS 检查，不执行、不写盘 |
| S 参数 | `snp_guide`（常驻） | 本地 | 使用流程与门控入口 |
| S 参数 | `snp_read`、`snp_extract`（延迟加载） | 本地 | 读取/转换与参数提取 |
| Virtuoso | `gen_vsch_import` | 本地 | 拼装导入命令/SKILL 文本，不执行 |
| Virtuoso | `gen_vsch_export` | 本地 | 拼装导出命令/SKILL 文本，不执行 |
| 运行后 | `post_check` | 本地 | 收集式数据完整性诊断，只报告 |

扫描执行与结果解析刻意做成**脚本面**：`scripts/spectre/spectre_sweep_worker.py` 跑扫描，`scripts/spectre/spectre_psf_parse.py` 把 psfascii 解析成逐点 JSON/CSV。唯一的工具形例外是 `post_check`：当结果看起来不对、为空或不完整时，它是一个诊断工具，而不是流水线的一步。

### 2.2 预检规则（五族＋长度门）

- **格式**：`simulator lang=spectre`、拒绝 SPICE 指令、LF/ASCII、禁科学计数法（只许 SI 后缀或纯小数）；
- **扫描参数**：`@@P@@` 与 `sweep_config.json` 的参数存在性对应；`@@temperature@@` 在 simulatorOptions 行上豁免；include-only 扫描可以没有 parameters 语句；
- **值域**：理想 R/C/L 只收字面量或裸参数名（表达式拒），范围 R 0.1–1 MΩ、C 1 fF–1 µF、L 0.1 pF–10 nH；`r/c/l=0` 视为合法退化元件；`nf` 1–128 正整数，≥`nf_warn`（默认 50）告警；`m` 默认拒（含 `m=1`），同行 `// m-release` 放行后 1–1000；
- **保留字**：instance/subckt/model/net/parameter 名位撞官方合并表即错；`m` 不入表（m 门已更严）；
- **标识符**：`^[A-Za-z_][A-Za-z0-9_]*$`；网名另许纯整数与 `!`；反斜杠转义一律禁；
- **长度**：模板 >10 KB 告警、>100 KB 拒绝（大定义拆文件再 include）。

温度缺省只给 warning，worker 自动填 27 ℃。检查参数走三级链（内置缺省←项目 `check_params.json`←会话确认表），子代理沿父会话上溯；读侧跳过旧形/坏条目并告警，写侧严格，下次写盘自愈。

### 2.3 worker 与解析

worker 是普通 Python 脚本，负责把每个参数点写成 `NN/netlist.scs`、跑 Spectre、收 `NN/netlist.scs.raw/`（psfascii）、`NN/spectre.out`、`NN/point_meta.json`；它记录自己测到的工具链（解释器、解析到的 Spectre、主机名）到 `sweep_progress.json`，suite 的自检可以把这些值钉到项目配置里。worker 有智能超时：license 等待行与 raw 目录出现新文件各延长一次截止；全局预算保证被遗忘的任务自己结束。

解析器把 psfascii（`ac.ac`、`dc*.dc`、`tran*.tran`、`*.info`）转成逐点 JSON（Re/Im 对＋索引），可选长 CSV。入口是软的：每个点失败折进 `PsfResult`（`success|partial|failure|error`），批处理不在坏点上停；访问器是硬的：`scalar`/`vector`/`axis`/`frequency_hz` 在规则违反时抛错，供需要 fail-loud 的消费者使用。非扫描 VALUE 行会把一层 STRUCT 摊平成 `M1:gm`、`M1:gds`；不符合任何形状的行变成 warning，不静默丢。

### 2.4 S 参数

链是严格的“先转换、再提取”：`snp_read` 接受 Touchstone v1（`.s1p`–`.sNp`）、Spectre psfascii `sp.sp`（S/Y/Z）或 params CSV，写出逐频 S/Z/Y 曲线 CSV（`%.17g` 无损往返）与摘要；`snp_extract` 只接受这份 params CSV，原始 `.sNp`/`sp.sp` 会以退出码 2 提示先转换。所有数学在 Z 参数上做，端口参考阻抗参与计算。

`snp_extract` 的类型：transformer（2–6 端口，L1/L2、Q1/Q2、k、两个 SRF、Gmax）、inductor（1–3 端口，L/Q/SRF）、tl（2 或 4 端口差分，Zc/γl/θ，`--length-m` 加 εeff 与单位长度损耗）、coupled_tl（4 或 8 端口差分，偶/奇模 Z0e/Z0o/θ/k 与 `theory_ok`）。端口模型支持 `coil`/`coil1`/`coil2`/`ct` 映射与 `--se` 接地；不物理的结果会调整端口方案并回显 `port_plan`，同时以退出码 1 返回，方便诊断。数值后端优先 numpy，缺失时自动切到内置纯标准库回退，两套结果由测试保证一致。

### 2.5 Virtuoso 原理图往返

两个工具只拼文本，不执行：

- `gen_vsch_import`：`param`（spiceIn `-param` 参数文件，默认 `+PLACE_ONLY` 按标签连）、`cli`（独立 spiceIn 旗标，完整 place and route）、`plain_skill`（自包含 SKILL 文本：conn2Sch＋symbol＋`<cell>_tb`，可粘到已开 CIW）；
- `gen_vsch_export`：`si`（`si -batch -command nl`，需要一次性 CIW 生成的 si.env）、`ocean`（headless，每次运行隔离 CDS.log，不需要 si.env）、`cdlout`（CDL/LVS 词汇，SKILL 载体）、`plain_skill`（OCEAN/SKILL 文本，零启动）。

headless 载体失败时，`plain_skill` 就是 F1 回退：原文粘到用户已开的 CIW，把回显拷回来。配方与坑（devmap 六构造、termOrder 匹配、place_only 阶梯、si.env 生成、CDS.log 隔离、CDF 参数回写五步）在技能页 `virtuoso-import.md`/`virtuoso-export.md`。

### 2.6 运行后完整性诊断

`post_check` 是解析器严格规则的收集式反转：每个点都扫（坏点报告、不跳过），每条违规都抓并枚举（不在第一个坏点抛错），最后给一份分类 JSON 报告（问题列表、按检查计数、逐点记录、覆盖率、errlog 尾部；零文件产物）。输入是 `work_dir`（扫描运行目录）或 `raw_dir`（单点原始目录）。检查覆盖：覆盖率与状态算术、每点恰好一个 `*.raw`、软入口可解析、轴规则（实数、严格递增）、逐信号向量规则（NaN 间隔计数）、`point_meta.signals` 标量规则、解析器丢弃的 VALUE 行。

### 2.7 smart-spectre 技能

技能是根页＋四个伴页：`spectre-cli`（命令行、超时、协议文件、级联网表拼接、扫描 PSS 配置）、`spectre-grammar`（模板语法、m 三档语义、保留字与标识符）、`virtuoso-import`、`virtuoso-export`。根页列全所有伴页；加载器不枚举目录，根页必须点名。

### 2.8 安装与直跑

预览版请用 GitHub 直装（需要 DSH 0.2.3 及以上、Node.js 24.22.3，另需 pnpm：`npm i -g pnpm`）：

```powershell
dsh plugin --profile web add https://github.com/THUjry/dsh-harnessams-SmartAnaSim
dsh --profile web
```

npm 包发布后改用 `dsh-harnessams-smart-ana-sim`；也可以不装插件，直接运行脚本：

```bash
python <pkg>/scripts/spectre/spectre_sweep_worker.py --work-dir <run dir> [--max-parallel 8] [--spectre-cmd spectre]
python <pkg>/scripts/spectre/spectre_psf_parse.py  --work-dir <run dir> [--format csv]
```

脚本跑在任何有 Python 的主机上（worker 需要该主机有 Spectre）。测试基线：78/78。

## 3. 安全边界

- **PDK 隔离**：预检只读网表与 include 行，不读模型库；模型段只从用户日志来。
- **不执行**：`spectre_pre_check` 纯 JS；`gen_vsch_*` 只拼文本；`post_check` 只报告。
- **不写盘**：预检、vsch、post_check 都零文件产物；worker/parser 只在运行目录里写自己的产物。
- **数据留在数据主机**：解析与诊断在数据所在主机跑，不把原始 psfascii 搬进上下文。
- **不持有凭据**：本插件不管 SSH、不存主机、不存密码；远程连接由 dsh-ssh 负责。

## 4. 开发计划

- **预览版**：随 suite 发布；npm 包后续再发。
- **后仿数据链**：把后仿（PEX/寄生）数据的解析与诊断接进现有脚本面；保持“工具只做工具形状的事”。
- **DSH 0.2.3 适配**：延迟加载、工具更新面、宿主注册随版本跟进。
- **snp/vsch 继续硬化**：更多端口模型/工艺 corner 的实测；Virtuoso 往返的配方与坑继续回填技能页。
- **纯工具独立可用**：不引入对顶层插件的依赖；脚本接口保持可直接调用。

## 5. 文档指针

- 技能：`skills/smart-spectre/`（根页＋四伴页）
- 脚本：`scripts/{common,spectre,snp}/`
- 测试：`tests/`（Test map 见仓根 README）
- 发布/安全：`PUBLISH.md`、`SECURITY.md`

## License

[MIT](LICENSE)
