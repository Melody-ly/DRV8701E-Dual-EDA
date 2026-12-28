# 在嘉立创 EDA 专业版重放 R1

[复现入口](../eda/replay.py)把宿主模型的结构化工况交给[本地检查器](../agent/README.md)，经核对后再调用官方 CLI。原理图、焊盘和布线均写入可见客户端的可编辑工程。重放采用本版固定的布局与已保存的走线数据。改变器件、工况或布局时，应重新设计对应部分，不能沿用当前布线。

## 1. 先做离线检查

在仓库根目录使用 Python 3.10 或以上版本。所有示例命令均适用于 PowerShell。运行离线检查只需 Python 标准库，无需启动 EDA 或调用在线模型。

```powershell
$env:PYTHONUTF8 = "1"
python agent/check.py verify
python eda/replay.py --dry-run
python eda/replay.py --dry-run --request agent/records/pulse.json
python eda/replay.py --dry-run --request agent/records/pin.json
```

| 输入 | 预期结果 | 是否会绘图 |
| --- | --- | --- |
| 默认的 nominal.json | READY，退出码 0，读取设计与绘制数据 | 带 `--dry-run` 时不会 |
| pulse.json | REVIEW，退出码 3，脉冲延长须重算温升 | 否 |
| pin.json | BLOCK，退出码 2，PWM 指向 nSLEEP | 否 |

每次命令结束后可用 `$LASTEXITCODE` 查看退出码。提供自己的模型输出时，用 `--request .local/request-001.json` 替换示例路径。输入应为[字段表](../agent/contract.json)约定的 JSON 对象。没有指定文件时使用仓库内的 [nominal.json](../agent/records/nominal.json)。

离线检查只验证本地输入、程序阶段和基础数据。它不会检查远端器件库、编辑器权限、真实铺铜和板级 DRC。

## 2. 准备独立空工程

制作环境为 Windows、嘉立创 EDA 专业版 4.1.140 和 [easyeda-cli Skill](https://github.com/easyeda/easyeda-cli-skill)。安装对应版本的桌面客户端，确保能访问立创器件库。在其他版本上，先查当前安装的 CLI 帮助和内置 API 文档。CLI 不在 PATH 时，可以按 Skill 的安装检测结果将下文的 `lceda-pro` 换成完整路径，并在 Python 命令后添加 `--cli "可执行文件的绝对路径"`。

```powershell
lceda-pro --help
lceda-pro doctor
lceda-pro mode query
lceda-pro invoke --help
lceda-pro session list
```

1. 在独立的可见窗口中新建本地空白工程，命名如 `DRV8701E-Dual-Replay-01`。保留唯一一张原理图、一个图页和一块 PCB。请勿选择交付工程、已有作品或含图元的模板。
2. 从 `session list` 确认新窗口的会话 ID。执行下列只读查询，核对显示的工程名和 UUID。若窗口没有对应会话，先核实客户端、命令行和桥接版本，再继续。
3. 把下方两个占位值换成实际 ID。运行期间保留此窗口，不切换工程，也不要同时编辑或启动第二份脚本。录制复现视频时应在绘图命令前开始窗口录制。

```powershell
$sid = '此处填独立窗口的会话ID'
lceda-pro invoke --session $sid --code 'const p=await eda.dmt_Project.getCurrentProjectInfo(); return {name:p.friendlyName,id:p.uuid}'
$project = '此处填刚才返回的工程UUID'
python eda/replay.py --session $sid --project-id $project --request agent/records/nominal.json
```

脚本每次调用都校验工程 UUID、名称前缀 `DRV8701E-Dual-` 和文档数量。初次写入前会检查常见原理图和 PCB 图元。发现已有器件、导线、文字、矩形、焊盘、走线、过孔、填充、铺铜或板框等内容会停止。这个检查只覆盖程序查询的图元种类，请始终选用新建空工程。

## 3. 阅读实际回读结果

每次实际调用都会新建 `.local/replay-日期-时间-随机后缀/`。文件名与终端显示的阶段一致，某些绘制阶段没有返回值，对应 JSON 为 `null`。失败时查看最后一个已完成的阶段及终端错误。目录可能包含工程标识，默认由 Git 忽略。

| 阶段或报告 | 检查要点 |
| --- | --- |
| `sch-frame` 至 `sch-polish` | 建立图框，按料号放置器件，按实际引脚坐标分组写线，补充标注 |
| `sch-check.json` | 必须回读 94 件、374 个逻辑引脚和 68 个网络。料号、逐脚网名均须一致，重叠数和未检查数均须为零 |
| `pcb-import.json` | 原理图同步至 PCB，位号和焊盘网名无差异 |
| `pcb-layout.json` | 对照 [pads.json](../eda/pads.json) 逐个匹配 390 个物理焊盘。每个 MOS 管有两个标为 8 的焊盘，均须保留 |
| `pcb-layers.json` | 活动 SIGNAL 层必须是 1、2、15、16。另列物理叠层回读，两者不一致会警告 |
| `pcb-power`、`pcb-route`、`pcb-planes` | 写入功率铜皮和过孔、信号走线、内层铺铜。要求四个铺铜区均完成重建 |
| `pcb-art` | 若存在 `eda/art.json`，另外应用该文件的标记 |
| `pcb-check.json` | 查看 `d` 的检查状态、失败项目和违规明细，以及 `rats` 的飞线数据、`nets` 的网络差异 |

原理图的首轮回读只有 192 个引脚与目标匹配。部分相接的线段在源数据中分属不同导线组。现版按端点合并连通分量，将每组的所有分支一次写入，再逐脚核对。实际修正后达到 374/374，详见[原理图报告](../reports/sch-check.json)和[原生渲染图](schematic.png)。

原理图如出现未知告警或错误，程序不会导入 PCB。已知的 `ATTRMATCHCODE` 警告限于 J1、J11 和两路指定的 14 个电容。本版回读的立创编号与设计一致，仍需在装配前复查器件库属性、封装和采购编号。程序不修改规则或隐藏告警。

布局核对会分别比较同号焊盘的网名、图层、形状和尺寸。位置误差上限为每轴 0.002 mm，角度误差上限为 0.001°，整周旋转视为同一角度。任一项不符都将停止，避免用旧走线套用新封装。

## 4. 处理差异

- 工程身份或空白检查失败时，重新核对会话和新建工程。脚本不会清空已有工程。
- 若某阶段中断，已完成的改动可能已保存。保留现场用于诊断，重新执行请使用另一个新建空工程。脚本不会自动回滚或从中间继续。
- 若 `getStackup()` 与活动层列表不一致，需核对编辑器层叠设置、逐层制造输出、成品铜厚和制板工艺。不能凭信号层数量认定铜厚。
- 如果 PCB 检查存在违规、失败项、未完成状态、网络差异或飞线，脚本返回非零。通过 EDA 检查仍需完成硬件复核和限流台架测试。两路各 60 A 的峰值为设计目标，未取得实板验证。
