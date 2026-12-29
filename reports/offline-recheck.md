# 公开仓库离线复验记录

2026 年 12 月 29 日，从 GitHub 匿名克隆 [Melody-ly/DRV8701E-Dual-EDA 的提交 6797d66](https://github.com/Melody-ly/DRV8701E-Dual-EDA/tree/6797d667aa8f5865b90b70f9b0f2138895ddd37b)。在 Windows 上使用 Python 3.14.0a1 按 README 执行，再用 Python 3.12.16 加 `-S -B` 复验，禁用 site 初始化和字节码写入。两轮各 9 条命令的退出码和关键输出均符合预期。复验后 Git 工作区保持干净。

## 复现步骤

安装 Git 和 Python 3.10 或更高版本。以下离线案例只需 Python 标准库。用 PowerShell 执行以下命令，进入仓库后依次运行下表中的各项命令。每项运行后可用 `$LASTEXITCODE` 查看退出码。

```powershell
git clone https://github.com/Melody-ly/DRV8701E-Dual-EDA.git
cd DRV8701E-Dual-EDA
git checkout --detach 6797d667aa8f5865b90b70f9b0f2138895ddd37b
$env:PYTHONUTF8 = "1"
```

| 命令 | 预期状态、退出码 | 实际结果 |
| --- | --- | --- |
| `python agent/check.py nominal` | READY / 0 | READY / 0。两路各 60 A 峰值，每分钟 1 s。每路有效值 30.74 A，分流器单次峰值热量 3.60 J |
| `python agent/check.py pulse` | REVIEW / 3 | REVIEW / 3。改为 3000 ms 后，每路有效值 32.17 A，热量 10.80 J，要求重新评估热设计和保护 |
| `python agent/check.py pin` | BLOCK / 2 | BLOCK / 2。指出 13 脚为 nSLEEP，PWM 应接 14 脚，已拦截 |
| `python agent/check.py verify` | 3 例符合预期 / 0 | 3 / 3 符合预期，退出 0 |
| `python -m unittest agent.test_check -v` | 4 组通过 / 0 | 4 组全部通过，退出 0 |
| `python eda/replay.py --dry-run` | READY / 0 | READY / 0。94 个器件、374 个引脚、390 个器件焊盘，未启动 CLI |
| `python eda/replay.py --dry-run --request agent/records/pulse.json` | REVIEW / 3 | REVIEW / 3，暂停写入 |
| `python eda/replay.py --dry-run --request agent/records/pin.json` | BLOCK / 2 | BLOCK / 2，阻止写入 |
| `python verify_release.py` | 离线校验通过 / 0 | 退出 0。16 种物料、94 个位号、5 个工程文件、四铜层、钻孔、坐标和飞针数据通过核对 |

## 复验边界

退出 3 和 2 是预期的异常保护行为。交付校验读取已保存的 PCB DRC 报告，报告内违规、未能检查、飞线和焊盘网络差异均为 0。另有 1 组原理图库属性警告 `ATTRMATCHCODE`，涉及 16 件器件，装配前仍需核对。

本次使用已保存的模型输出，没有重新调用模型、连接 EDA 或重跑原生 DRC。持续各 30 A、整板合计峰值 120 A 仍是设计目标，载流与温升待实板验证。
