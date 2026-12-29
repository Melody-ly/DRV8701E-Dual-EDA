# 从电机规格到可核对的设计网表

这套工作流把自然语言解析交给 Codex 宿主模型，把电气约束、脚号和桥臂连接校验交给本地 Python。模型不得自行消解电气矛盾。比如“PWM 接 13 脚”须在输出里原样保留，随后由检查器指出该脚属于 nSLEEP。通过后才能进入根目录 README 的 EDA 流程。

## 先在本机重跑

安装 Python 3.10 或更高版本，在仓库根目录运行。标准库即可。Windows 终端如有中文乱码，可使用支持 UTF-8 的 PowerShell 7，设置 `$env:PYTHONUTF8 = "1"`。

| 本地命令 | 输入要点 | 预期状态和退出码 | 独立核对点 |
| --- | --- | --- | --- |
| `python agent/check.py nominal` | 120 A 合计，双路均分，1 s / 60 s | READY，0 | 每路有效值 30.74 A、分流平均 0.945 W、峰值段热量 3.60 J |
| `python agent/check.py pulse` | 保持峰值，把 1 秒改为 3000 毫秒 | REVIEW，3 | 重新计算为 32.17 A、1.035 W、10.80 J，不能沿用旧热评估 |
| `python agent/check.py pin` | 两路 PWM 都指定 13 脚 | BLOCK，2 | 明确报告 13 脚为 nSLEEP，EN 应接 14 脚 |
| `python agent/check.py verify` | 重放三份记录并验证预期 | 三项符合时 0 | 某条异常被误放行则整组失败 |
| `python -m unittest agent.test_check -v` | 故意改错引脚与桥臂连接，注入不完整、矛盾或越界参数 | 4 组通过 | 全部在内存副本上完成，不改原文件 |

前三条命令重放宿主已经输出的结构化数据。只改 prompts 中的文字不会改变重放数据。若要测试新需求，请按下节重新抽取。上述命令不联网、不调用模型、不操作 EDA。脚本支持 `--json` 输出和 `--design 文件路径` 指定设计网表副本。

## 用宿主处理一条全新需求

1. 用已登录的 Codex 打开本仓库，并选择 [dual-drive 技能](../.agents/skills/dual-drive/SKILL.md)。如列表里尚不可见，可让宿主直接读取该文件并遵循它。
2. 输入下文示例，或给出新工况。宿主按 [抽取规则](extract.txt) 与 [字段表](contract.json) 解析中文需求。记录当前宿主显示的厂商、模型 ID 和所用版本。把模型生成的纯 JSON 存到全新的本地文件。
3. 检查器根据脚号、两路电流口径、周期及网表独立给出结果。若需求不明确，模型应填 null，检查器停止并指出缺项。人工对照原文核实输出。模型若遗漏条件，检查器没有原始文本语义，无法替代这一步。

> $dual-drive 请把 agent/prompts/pulse.txt 作为本次完整需求。先不要读任何已存答案。请按抽取约定生成新的 JSON，运行检查，再报告工况变化和下一步。仅做复核。

如要检查项目外的模型输出，可运行以下命令。选用实际生成的文件，避免覆盖本地历史记录。

```powershell
python agent/check.py --request .local/request-001.json --json
```

### 可选的独立 CLI 入口

已单独登录 Codex CLI、支持以下参数的电脑可以在仓库根目录使用下列命令。先核对 `codex exec --help`，在无同名输出的目录执行。在线调用会使用该账号的模型配额。本项目首次测试使用桌面宿主，未以独立 CLI 登录运行在线推理。

```bash
mkdir -p .local
python agent/prompt.py agent/prompts/nominal.txt | codex exec --ephemeral --sandbox read-only --web-search disabled --no-subagents --no-read-memories --output-schema agent/contract.json -o .local/new-params.json -
python agent/check.py --request .local/new-params.json --json
```

第一条 Python 命令仅拼装提示词。用户也可将它的输出提交给已登录的模型宿主，保留 JSON 响应再用相同命令检查。每次测试先确认模型调用成功且响应文件是刚生成的。原始会话、身份信息和本地配置均不应上传。

## 从真实输入到运行记录

2026 年 12 月 28 日在 Windows 上通过 **OpenAI Codex 桌面宿主**运行。当前线程报告的模型标识为 **gpt-6.3-astra**，未提供可独立核验的底层快照号。三个测试输入是根据正式需求整理的无隐私中文案例，后两项为刻意设计的变更与负例。该次由宿主中的智能体读取规则和三组输入，在同一工作会话内逐例输出结构化文件，并实际执行本地检查器。模型输出为宿主直接写入的 JSON，不含完整会话或个人信息。该记录未声称有三次独立的外部 API 调用。

| 工况 | 输入 | 宿主解析 | 检查结果 |
| --- | --- | --- | --- |
| 基线 | [nominal](prompts/nominal.txt) | [JSON](records/nominal.json) | [执行记录](records/run.json) |
| 脉冲延长 | [pulse](prompts/pulse.txt) | [JSON](records/pulse.json) | [执行记录](records/run.json) |
| 脚号错误 | [pin](prompts/pin.txt) | [JSON](records/pin.json) | [执行记录](records/run.json) |

复现时允许 JSON 字段顺序或空白不同。重点检查归一化后的数值和三种状态。可使用 `python agent/check.py verify --json` 与执行记录里的 result 逐一比较。

## 检查边界

检查器读取根目录的 [设计网表](../design.json)。它独立核对两个通道各自的驱动引脚、控制端、端子、四组并联桥臂、逐管独立栅阻、分流与采样连接、基准分压、去耦和保护器件。只验证该版本的电气拓扑，不能确认 PCB 实际布线、物料极性与封装方向是否正确。交付时需另核对编辑器回读、DRC、装配和测试。

有效值采用每周期两级矩形绕组电流模型。分流估算假设各阶段电流均流经 1 mΩ 分流器，单次数值指整个峰值段的 I²Rt。实际 PWM 续流使采样电流与绕组电流不同。基准电压按 4.8 V、27 kΩ 上臂和 10 kΩ 下臂计算，斩波点按增益 20、偏置 50 mV 估算。由原式计算的典型值约为 62.364865 A，直接保留两位小数为 62.36 A。脚本先将中间结果保留三位小数得到 62.365 A，终端显示 62.37 A。两种显示均未考虑器件公差、温漂和布线寄生参数，不能据此保证每路可输出 60 A。

参考资料包括 [TI DRV8701 手册](https://www.ti.com/lit/ds/symlink/drv8701.pdf) 第 3、4、7、8、14、16 页、[Codex 技能使用说明](https://developers.openai.com/codex/skills/)和[非交互式运行说明](https://developers.openai.com/codex/noninteractive/)。
