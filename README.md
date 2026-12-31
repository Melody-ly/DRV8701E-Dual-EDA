# 双路 DRV8701E 有刷电机驱动板

#嘉立创EDA AI生态热身赛

**AI Agent 赛道 · OpenAI Codex · 嘉立创 EDA 专业版**

给智能车的左右两台 12 V 有刷电机各配一组独立全桥，用 3.3 V 方向信号和 PWM 调速。项目把中文工况转换为可以逐项核对的参数，在调用官方 CLI 绘图前检查电流口径、芯片脚号和双路网表。

| PCB 版次 | 嘉立创 EDA 专业版导入文件 | 说明 |
| --- | --- | --- |
| R5 XT60 母座版 · 88 × 92 mm | [下载 R5.epro2](https://raw.githubusercontent.com/Melody-ly/DRV8701E-Dual-EDA/main/hardware/R5/DRV8701E-Dual-R5.epro2) | [接线、封装和验收](hardware/R5/)。接 12 V 电源板引出的 XT60 公头。须外部限流，原大电流目标不适用 |
| R4 螺钉端子版 · 88 × 99.5 mm | [下载 R4.epro2](https://raw.githubusercontent.com/Melody-ly/DRV8701E-Dual-EDA/main/hardware/R4/DRV8701E-Dual-R4.epro2) | [接线、导入、BOM 和验收](hardware/R4/)。共用一组电池输入，两组电机输出。三只两位端子，待实板验证 |
| R3 直焊版 · 88 × 67.5 mm | [下载 R3.epro2](https://raw.githubusercontent.com/Melody-ly/DRV8701E-Dual-EDA/main/hardware/R3/DRV8701E-Dual-R3.epro2) | [接线、原理图、BOM、导入和验证](hardware/R3/)。一对共用电源，另两对各接一台电机。待实板验证 |
| R2 紧凑版 · 100 × 99 mm | [下载 R2.epro2](https://raw.githubusercontent.com/Melody-ly/DRV8701E-Dual-EDA/main/hardware/R2/DRV8701E-Dual-R2.epro2) | [布局、安装孔位与导入检查](hardware/R2/)。同工况冷态导通损耗估算增加约 12%，待实板验证 |
| R1 参赛版 · 160 × 88 mm | [下载 R1.epro2](https://raw.githubusercontent.com/Melody-ly/DRV8701E-Dual-EDA/main/hardware/DRV8701E-Dual-R1.epro2) | 六孔安装。参赛录像和本页以下的重放步骤、检查结果对应 R1 |

**选用 R5 时，请按 [R5 接线表](hardware/R5/#接线) 操作。** 电源板输出的 12 V 经一只 XT60PW-F30.G.Y 母座 J2 同时供两路全桥。限流值待定，单路斩波无法保护共用输入。接入电池前需核实外部总限流、直流熔断保护和回灌能力。母座朝板外伸出约 7.8 mm，未插合的名义总投影约 88 × 99.8 mm。

**选用 R4 时，请按 [R4 接线表](hardware/R4/) 操作。** J2 接电池，J4 和 J14 各接一台电机。电机的两根线都由全桥驱动。整板 120 A 为双路同时各 60 A、每分钟 1 秒的设计目标。[端子和阻焊](hardware/R4/mech/) 与 [分流和温升风险](hardware/R4/model/) 仍需实物验证。需要低矮直焊线束时可选 [R3](hardware/R3/#接线)。

参赛视频中的绘图实录及下方重放步骤对应 R1。赛车动画版片尾另用 R4 实际板图讲解三个端子的接法。

[原理图大图](docs/schematic.png)　·　[R1 PCB 大图](docs/pcb.png)　·　[BOM](BOM.csv)　·　[目标验收表](docs/acceptance.md)　·　[电气复核](docs/hardware.md)

![嘉立创 EDA 专业版实录中的整板三维预览，两路功率级在上，控制接口在下](docs/board-3d.png)

> **R1 是工程样机设计。** 每路持续 30 A，双路同时各 60 A 保持 1 s，每 60 s 一次。120 A 指这 1 秒内两台电机的电流绝对值之和。两路各有自己的电源端子。尚无实物温升、载流或保护动作记录。请先完成[台架检查](docs/hardware.md#投板与台架检查表)，严禁直接接电池做大电流试车。

## 打开工程

**推荐用单文件导入。** 在嘉立创 EDA 专业版选择「导入」，文件类型选「嘉立创 EDA 专业版」，选择 [DRV8701E-Dual-R1.epro2](hardware/DRV8701E-Dual-R1.epro2)，导入为新工程。保留 `.epro2` 后缀，无需解压。若已有同名工程，请另选空目录或新名称。打开工程树中的 **PCB1** 查看板图，**Schematic1 → P1** 查看原理图。

**使用本地文件夹工程。** 从 GitHub 下载的源码 ZIP 要先完整解压。用专业版桌面客户端的本地工程模式打开 [工程目录](hardware/DRV8701E-Dual-R1/) 里的 `DRV8701E-Dual-R1.eprj3`。这个小文件只保存索引，移动时请把同级的 `pcb`、`sch`、`panel` 三个目录一起带上。若打开后工程树空白，先检查层级，或改用上面的单文件导入。请勿将源码 ZIP 或 Gerber 压缩包直接交给工程导入窗口。

2026 年 12 月 29 日，用 Windows 专业版 4.1.148 将单文件分别导入为本地单文件工程和文件夹工程，再关闭、重新打开。两次回读的 PCB 截图和贴片坐标文件均与导出前逐字节一致。[导入复验记录](reports/import-148.json)包含校验值、叠层、网表和原生 DRC 结果。测试使用独立的半离线会话，未测试云端导入。加载部分三维模型可能需要联网。

| 工程项目 | R1 回读结果 |
| --- | --- |
| 原理图 | 94 个器件、374 个引脚、68 个网络。引脚全部匹配，无重叠。4.1.140 曾报 1 组 ATTRMATCHCODE 属性警告，4.1.148 复查未复现，仍需核实相应物料 |
| PCB | 160 × 88 mm，6 个 3.2 mm 安装孔。390 个器件焊盘、552 段铜线、468 个过孔、84 个固定铜区、4 个内层铺铜区 |
| 物理叠层 | 顶层、内层 1、内层 2、底层，铜厚各约 35 µm，合计板厚约 1.60 mm。生产工艺待板厂确认 |
| 检查 | 首轮 54 项违规、10 条飞线。调整间距和排针连接后，原生 PCB DRC 通过，0 违规、0 失败项、0 飞线 |
| 制造数据 | [四层 Gerber、坐标表及导出清单](cam/)，仅供审图。已比对四层图形、孔数、位号、朝向、飞针网名与焊盘位置 |

首次绘制后，编辑器的活动信号层有四层，物理叠层仍只有两层。随后在独立副本中补齐内铜和介质，并固定重开后的 A2 图幅。[4.1.140 复查证据](reports/compare.json)记录了当时的正式工程和从空工程重绘的结果。本次适配 4.1.148 只清理空显示字段和空分框文字，修正未启用层的显示颜色。[格式检查](reports/format.json)保留三条跨文件引用提示，经工程清单核对均能找到对应文档。录屏中的三维预览用于展示器件摆放和外观。

## 运行三个案例

安装 Python 3.10 或更新版本。安装 Git 后可直接执行下面的命令。也可以下载仓库 ZIP，解压后进入包含本文件的目录，从第三行开始执行。重放保存的模型输出只需 Python 标准库，离线检查不会打开或修改 EDA 工程。

```powershell
git clone https://github.com/Melody-ly/DRV8701E-Dual-EDA.git
cd DRV8701E-Dual-EDA
$env:PYTHONUTF8 = "1"
python agent/check.py verify
python -m unittest agent.test_check -v
python eda/replay.py --dry-run
python verify_release.py
```

最后一条命令检查未改动的交付包，包括模型记录、BOM、五个工程文件的校验值、已保存的 DRC 报告，以及从制版包读取的坐标和飞针数据。需要再次在编辑器里实际执行 DRC 时，请使用下节的 `inspect_board.py`。

| 单独运行 | 输入变化 | 预期结果 |
| --- | --- | --- |
| `python agent/check.py nominal` | 整板合计 120 A，两路均分，1 s / 60 s | READY，退出 0。单路有效值 30.74 A，峰值段分流器发热 3.60 J |
| `python agent/check.py pulse` | 峰值延长到 3000 ms | REVIEW，退出 3。单路有效值 32.17 A，分流器发热 10.80 J，暂停沿用旧设计 |
| `python agent/check.py pin` | 把 PWM 指定到第 13 脚 | BLOCK，退出 2。指出 13 脚为 nSLEEP，PWM 应接 14 脚 EN，阻止写入 |

`verify` 在三例都符合预期时返回 0。四组额外回归覆盖缺项、异常值、驱动引脚和桥臂连线。可通过 `python eda/replay.py --dry-run --request agent/records/pulse.json` 验证绘图入口同样会停在 REVIEW。2026 年 12 月 29 日从公开仓库重新下载并完成两轮离线复验，见[九条命令的实测输出与预期结果](reports/offline-recheck.md)。

## 使用模型和官方 CLI

1. 安装[嘉立创 EDA 专业版桌面客户端](https://lceda.cn/page/download)和[官方 easyeda-cli Skill](https://github.com/easyeda/easyeda-cli-skill)。本项目实测 Windows、客户端 4.1.140.8cc86230。将官方技能文件夹安装到宿主技能目录，确认其中直接包含 SKILL.md 和 scripts。运行 `lceda-pro doctor` 和 `lceda-pro mode query` 核对客户端。
2. 在已登录的 Codex 中打开本仓库，使用项目内的 [dual-drive 技能](.agents/skills/dual-drive/SKILL.md)。模型负责阅读中文规格，区分整板和单路电流、归一化时间、保留不一致的脚号。将输出保存为新的 JSON 后，运行 `python agent/check.py --request .local/request-001.json --json`。详细输入与命令见[模型复现说明](agent/README.md)。
3. 通过检查后，如需重新绘图，准备以 `DRV8701E-Dual-` 开头的独立空工程，核实会话和工程 UUID。按[可见窗口绘制步骤](docs/replay.md)执行下列命令。会话检测或焊盘基线不一致时停止。绘制使用本版已经审查的拓扑、布局和走线，更换器件或工况需要重新评估。
4. 保存并关闭新工程，按[独立重放说明](docs/reproduction.md)运行 `eda/finish.py` 和 `eda/inspect_board.py`。后处理针对本机版本和本项目，使用全新输出目录。下载本仓库已有的正式工程可以直接执行下面最后一条命令，跳过绘制和补层。

```powershell
python eda/replay.py --session "<新会话ID>" --project-id "<空工程UUID>" --request agent/records/nominal.json
# 已经保存并关闭新工程后，另建一份校正过叠层的工程副本
python eda/finish.py --source "<新重放工程的完整路径.eprj3>" --output .local/DRV8701E-Dual-R1
python eda/inspect_board.py --project .local/DRV8701E-Dual-R1/DRV8701E-Dual-R1.eprj3 --output .local/verification
# 或者直接核对仓库中的原始交付包
python eda/inspect_board.py --project hardware/DRV8701E-Dual-R1/DRV8701E-Dual-R1.eprj3 --output .local/review
```

本次验证使用 OpenAI Codex 桌面宿主。宿主提供的模型版本标识为 `gpt-6.3-astra`，未单独报告底层快照号。已保存[三份中文输入](agent/prompts/)、[宿主输出和运行记录](agent/records/run.json)及[第二个空工程的重放日志](agent/records/replay.json)。本地案例会读取已保存的结构化输入。测试新的自然语言需求时须重新执行模型抽取。

## 接线与功率路径

![嘉立创 EDA 实操中完成丝印后的 PCB 正面画布](docs/pcb.png)

| 连接 | 通道 A | 通道 B |
| --- | --- | --- |
| 独立 12 V 输入与回流 | J2 正、J3 负 | J12 正、J13 负 |
| 电机两端 | J4 / J5 | J14 / J15 |
| 控制排针 | J1 | J11 |

排针从 1 到 8 为 GND、外供 3.3 V、PH、PWM、nSLEEP、nFAULT、SNSOUT、ADC。nSLEEP 拉高且 PWM 为低时桥臂制动。两路地在板上分网，控制系统仍需正确共地，防止动力回流经过控制排针。板上 “FUSE AT BUS” 提醒在外部母线各分支加熔断器。

两颗 DRV8701E 各控制一套全桥，每个开关位置并联两只 CSD18540Q5B，逐管设置栅阻。分流器 1 mΩ，单独引出差分采样。评估基线只计 PCB 铜箔和过孔，没有加入铜排。每路使用 M5 接线端子封装，实物型号与额定值还需确认。

- 在 20 ℃、35 µm 铜厚、0.25 mm 网格的简化模型下，A 路 60 A 正反向导通损耗约 25.18 / 23.88 W。4 分 33 秒完整版采用 0.4 mm 网格，结果约 25.6 / 24.3 W。计算不含完整开关损耗、自动铺铜和端子接触电阻。
- 典型限流斩波点约 62.36 A，器件容差可能使其低于 60 A。两只 470 µF 电解的纹波能力、分流器焊盘及端子温升均需验证。未集成支路熔断、反接或独立超温切断。
- 设计参考、损耗模型和分阶段测试见[硬件说明](docs/hardware.md)。装配前逐项核实 J1、J11 与 14 只电容的库属性警告。

## 演示与开源

**参赛精剪版约 2 分 35 秒**，由作者另行上传。片中用智能车双路驱动需求演示如何在画板前识别峰值时长变化和 PWM 引脚错误，随后展示专业版实际绘图、排查飞线、检查结果、三维预览与复现命令。中文男声为合成旁白，实际录屏经过剪辑和画面变速，语音片段保持原速。

| 精剪版位置 | 核对内容 |
| --- | --- |
| 00:00 | 目标用户、两台电机独立控制、整板峰值分配与中文输入 |
| 00:26 | 延长脉冲触发 REVIEW，错误脚号触发 BLOCK，复核三例 |
| 00:51 | 通过官方 CLI 放置器件、接线并修复原理图引脚网络 |
| 01:26 | 同步 PCB、调整布局、排查 10 条飞线、重新铺铜和布线 |
| 02:11 | PCB 检查通过、三维预览、待打样验证的项目 |
| 02:24 | GitHub 仓库、Python 版本和复现命令 |

[目标验收与完整时间索引](docs/acceptance.md)　·　[精剪版画面字幕](reports/short.srt)　·　[发布简介](docs/video-description.txt)　·　[精剪版校验记录](reports/short-media.json)　·　[活动主页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

本仓库原创程序、设计文件与文档使用 [MIT 许可证](LICENSE)。第三方器件库、符号、封装、模型、商标与引用资料的权利归原权利人，遵循各自许可。

