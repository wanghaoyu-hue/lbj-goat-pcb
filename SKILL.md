---
name: lbj-goat-pcb
description: 从照片、透明 PNG 或插画绘制嘉立创彩色 PCB 艺术板、异形钥匙扣和无源 NFC 挂件。用嘉立创 EDA 专业版 Gateway 导入 KiCad 或专业版工程、排查 DRC 与飞线、清理直角和阶梯走线，在空白原生工程重绘并核对旧版连线，或用 Gerber、钻孔和连接器尺寸检查手焊装配。适用于 PCB 迁移、EDA 专用券设计流程和打样前复核。
---

# 嘉立创专业版 PCB 迁移与打样复核

先确认目标板、要保留的版本和“相同”的含义。电气相同看每个针脚实际连接到哪里；要求走线也相同时，加查位置、层、线宽、路径、过孔和板框。以原工程或验收针脚表为基准。先做完整备份。需要保留协作关系时在指定工程修改，迁移或独立重绘时使用新工程名。操作采用终端、文件和应用公开 API。遇到必须在界面完成的一步，说明具体操作交给用户，同时继续可离线进行的核查。

| 用户的任务 | 执行方法 |
|---|---|
| 照片转 PCB、双面彩印、异形艺术板、钥匙孔、NFC 或盖片 | [彩色艺术板](references/art-board.md)。先读这一页，用 `scripts/art_board.py` 生成图层或专业版副本。保留天线几何，分别核验机械孔、表面开窗和电气过孔。 |
| 连上 Gateway、导入文件、检查 DRC 或消除飞线 | [连接、导入与排线](references/gateway-routing.md)。先探测已有桥和窗口，再按工程及文档 UUID 工作。 |
| 从 KiCad 迁移，或希望用 EDA 专用券并保留连线 | [普通导入、原生重绘与等价验证](references/native-rebuild.md)。先明确交付的是可编辑的导入工程，还是从空白建立的专业版原理图和 PCB。 |
| 新画、重绘、布线或优化现有 PCB | [走线转角与阶梯清理](references/routing-quality.md)。先固定端点和中途焊盘，优先直连及 45° 转向，检查重叠、折返和无意义直角。保留必要的电气结构。 |
| 修改完成、准备交付，或下单助手显示「非 EDA」 | [下单来源验收](references/order-verification.md)。每次修改都检查最终版，记录下单助手实测结果；订单由用户确认。 |
| 判断排针、排母、SMA 等能否实际插入、焊接及装配 | [焊接与装配复核](references/assembly.md)。用本次导出的 CAM 和实际采购料号的机械图量尺寸。 |

脚本位于本技能的 `scripts/`，以下命令从技能目录执行。Python 3.10 或更高版本即可运行 Gateway 和 JSON/CSV 比对。直接读取 KiCad PCB 需 `sexpdata`，解析制造图层需 `gerbonara`。按使用场景在项目虚拟环境安装相应依赖。

```sh
python scripts/gateway.py status
python scripts/compare_pins.py schematic.json pcb.json
python scripts/route_audit.py after.txt --out angles.json
python scripts/cam.py --help
```

每次 PCB 新画、修改、重布线或重新导出后，按最终保存的工程和目标 PCB 回读实际走线，核对转角和残留例外，复查 DRC、网表、铜层连通性，并通过嘉立创官方下单预览确认来源识别。交付记录分别列出「原生 EDA 已确认」「非 EDA」「未验证」之一及证据。下单预览仅供核验，提交订单由用户决定。若识别只能通过界面完成，告知用户从哪块板打开预览，保留「未验证」状态，继续完成可用 API 验证的工作。
