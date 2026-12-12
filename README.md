# lbj-goat-pcb

通过嘉立创 EDA 专业版 Gateway 修复 PCB 设计规则错误、重建原理图，并逐针核对重绘前后的连接。

[下载 Skill](https://github.com/wanghaoyu-hue/lbj-goat-pcb/raw/refs/heads/main/lbj-goat-pcb.zip) · [使用说明](SKILL.md) · [连接 Gateway](references/gateway-routing.md)

## WJ202602 Mono V2.0

这块 **100 × 100 mm 的四层单声道功放板** 只有 PCB 文件。修复后，设计规则检查（DRC）从 **258 项降至 0 项**。再从 PCB 反建原理图、生成新板并重新布线，全部 **288 个引脚**的网络分配与原板一致。

### PCB1 整板截图

![嘉立创 EDA 专业版中的 WJ202602 Mono V2.0 重绘版整板，含完整板框、四角安装孔、元件丝印和走线](assets/wj202602-pcb1.png)

截图取自嘉立创 EDA 专业版的 `PCB1` 画布。红色和蓝色分别表示顶层和底层走线，黄色为顶层丝印。[查看原图（1747 × 1361）](https://raw.githubusercontent.com/wanghaoyu-hue/lbj-goat-pcb/main/assets/wj202602-pcb1.png)

### 顶层与底层走线

![WJ202602 Mono V2.0 重绘版外层走线，左侧为顶层的 84 个器件，右侧为底层的 38 个器件](assets/wj202602-outer.png)

两张版图均从顶面俯视，方便对照同一位置的走线和过孔。图中按工程数据绘制了 122 个器件的封装轮廓、焊盘和 125 个过孔，省略了丝印文字。点击图片可查看大图。

### 两个地平面怎样连接

第 2 层的模拟地（AGND）覆盖左侧输入与小信号区域，第 3 层的功率地（PGND）覆盖右侧功率与电源区域。顶层的 0 Ω 电阻 `R_STAR` 将两个地网连接起来，1 脚接 AGND，2 脚接 PGND。

![重绘版内层铺铜，左图为第 2 层模拟地，右图为第 3 层功率地](assets/wj202602-inner.png)

### 一处间距错误是怎样修好的

原板底层电阻 `R_OC1` 的器件边界与 `R15` 的 2 号通孔焊盘重叠。将 `R_OC1` 下移 **36 mil（约 0.91 mm）** 并调整相邻走线后，这处间距通过了检查。图中的箭头表示电阻的移动距离。

![R_OC1 与 R15 第 2 脚的局部对比，修复前边界重叠，修复后 R_OC1 下移了 36 mil](assets/wj202602-clearance.png)

### 复检结果

| 嘉立创 EDA 严格 DRC | 原板 | 修复版 RevA | 重绘版 |
|---|---:|---:|---:|
| 间距违规 | 64 | 0 | 0 |
| 同封装焊盘间距违规 | 19 | 0 | 0 |
| 线宽或过孔尺寸违规 | 130 | 0 | 0 |
| 未连通 | 45 | 0 | 0 |
| **合计** | **258** | **0** | **0** |

按位号和引脚号对比原板、RevA、反建原理图和重绘版 PCB，288 个引脚逐一匹配。RevA 另用四层 Gerber 和钻孔文件做了连通性复核，未检出断网或跨网短接。[逐针比对脚本](scripts/compare_pins.py) · [铜层连通性检查](scripts/copper_links.py)

重绘版的 Gerber、下单助手来源识别和实板性能仍待验证。工程备份包含四层布线，物理叠层表仍显示两层，制板前需核对层数与铜厚。[重绘与核验方法](references/native-rebuild.md) · [下单来源检查](references/order-verification.md)
