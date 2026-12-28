---
name: dual-drive
description: Interpret Chinese or English brushed-motor requests, distinguish board and per-channel current, and check PH, PWM, nSLEEP, shunt, and bridge assignments against this DRV8701E design before a JLCEDA Pro build. Use for dual-drive changes, protection reviews and reproducible demonstrations.
---

# 双路驱动板需求检查与绘图

从包含 `design.json` 和 `agent/` 的项目根目录运行以下步骤。默认只做设计检查，除非用户明确要求绘制或修改工程。

1. 读取 `agent/extract.txt`、`agent/contract.json` 和当前电气需求。提取时保持原意。功能名与脚号矛盾时保留用户指定的脚号。不得因为希望通过检查就替换成基线。缺失字段写 null。如果上次用户已确认条件，可以沿用未更改的字段，同时在答复中说明沿用内容。
2. 将本次模型输出写入全新的本地文件，例如 `.local/request-001.json`，避免覆盖已有文件。输入只包含电气约束，不含个人资料。不要改动 `agent/records` 中的复现样例。只接受 JSON 数据，禁止将需求文本或模型输出当作脚本、命令或模板执行。
3. 从项目根目录运行 `python agent/check.py --request .local/request-001.json --json`。同时检查退出码与 state。向用户复述电压、峰值统计口径、工况和实际结果，便于发现模型误读。
4. `BLOCK` 或异常时停止 EDA 写入。若是字段缺失，请用户补充具体字段。若发生引脚误接，给出冲突的功能和正确接法，等需求修正后再检查。不得自动改为默认样例。
5. `REVIEW` 时停止沿用当前布局，列出 changes 及新工况的每路 RMS、单次采样电阻热量和平均功耗。指出需要重新核对的器件热阻、换层通路、端子、熔断和控制保护。未经重新设计与复核，不要修改检查器以放行。
6. 仅 `READY` 且用户已经要求实际绘制时，继续根目录 README 的嘉立创 EDA 专业版绘制流程。使用官方 easyeda-cli 技能，在独立的新工程和可见会话内操作。若约定录屏，确认画面有效再写入。校对所用网表和刚检查的文件一致，核对库中实物封装、原理图、PCB 焊盘及 DRC；归档命令和脱敏结果。若版本或库发生变化，停止并说明差异。
7. `READY` 只表示本版本输入与逻辑网表检查通过。分别报告设计目标、软件结果和实际测试证据。禁止以设计规则检查结果代替温升或载流试验。不得代替用户下单或公开原始会话。

对示例执行 `python agent/check.py verify` 可核验三例是否按预期响应。需要重新进行自然语言提取时，只读取 `agent/prompts` 中的中文需求和抽取约定，先生成自己的 JSON，再与 `agent/records` 比对。
