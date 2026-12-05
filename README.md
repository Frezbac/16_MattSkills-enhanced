# MattSkills-enhanced

从已有实施工单派工，逐票审核与返修，最后把批次材料送达指定位置。调用名为 `mattskills-enhanced`。使用 Python 3.9 或更新版本。

克隆本仓库，在仓库根目录安装当前宿主的技能入口。按需选择一条命令。

```console
python install_skill.py codex
python install_skill.py claude
python install_skill.py deepseek
```

安装后的入口读取本机克隆中的维护源，请保留克隆的位置。在目标项目调用技能，给出已有实施票和本批组账。技能首次运行时只准备当前宿主的交接检查。

| 宿主 | 当前实现 |
| --- | --- |
| Windows Codex | 在用户配置中注册缺少的 hook，保留其他处理程序。按宿主提示完成加载和信任后，登记参与会话，读回实际事件。支持自然结束检查、手停取消、五分钟独立检查及桌面提醒。 |
| Claude Code | 使用原执行会话、组账及人工送达读回。当前适配器无法可靠取得手停事件来取消后台检查。 |
| DeepSeek Harness | 安装用户级技能入口，使用手动交接。当前支持的兼容桥缺少本流程所需的手停与接手状态组合。 |

同一批次使用同一种宿主。组长的操作步骤、自动模式的启用条件及手动交接步骤见[技能说明](skills/mattskills-enhanced/SKILL.md)。
