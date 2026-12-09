---
name: lbj-goat-pcb
description: 用嘉立创 EDA 专业版 Gateway 导入 KiCad 或专业版工程、排查 DRC 与飞线，在空白原生工程重绘并核对旧版连线，或用 Gerber、钻孔和连接器尺寸检查手焊装配。适用于 PCB 迁移、EDA 专用券设计流程和打样前复核。
---

# 嘉立创专业版 PCB 迁移与打样复核

先确认目标板、要保留的版本和“相同”的含义。电气相同看每个针脚实际连接到哪里；要求走线也相同时，加查位置、层、线宽、路径、过孔和板框。以原工程或验收针脚表为基准，保留原文件，用新的工程名工作。操作采用终端、文件和应用公开 API。遇到必须在界面完成的一步，说明具体操作交给用户，同时继续可离线进行的核查。

| 用户的任务 | 执行方法 |
|---|---|
| 连上 Gateway、导入文件、检查 DRC 或消除飞线 | [连接、导入与排线](references/gateway-routing.md)。先探测已有桥和窗口，再按工程及文档 UUID 工作。 |
| 从 KiCad 迁移，或希望用 EDA 专用券并保留连线 | [普通导入、原生重绘与等价验证](references/native-rebuild.md)。先明确交付的是可编辑的导入工程，还是从空白建立的专业版原理图和 PCB。 |
| 判断排针、排母、SMA 等能否实际插入、焊接及装配 | [焊接与装配复核](references/assembly.md)。用本次导出的 CAM 和实际采购料号的机械图量尺寸。 |

脚本位于本技能的 `scripts/`，以下命令从技能目录执行。Python 3.10 或更高版本即可运行 Gateway 和 JSON/CSV 比对。直接读取 KiCad PCB 需 `sexpdata`，解析制造图层需 `gerbonara`。按使用场景在项目虚拟环境安装相应依赖。

```sh
python scripts/gateway.py status
python scripts/compare_pins.py schematic.json pcb.json
python scripts/cam.py --help
```

交付时指明工程名、所依据的版本、执行过的检查及尚未验证的项目。分别说明设计规则结果、实际铜层连通性和机械适配情况。免费券抵扣取决于嘉立创当前规则、账号和订单；设计任务完成于工程交付，下单由用户决定。
