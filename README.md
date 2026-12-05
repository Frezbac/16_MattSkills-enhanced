# MattSkills-enhanced

MattSkills-enhanced 配合 Matt Pocock 的工程工作流，把需要多个 agent 集群协作的复杂目标拆成一张张可独立验收的实施工单（ticket）。主会话可以用 `to-tickets` 将规格拆成工单，也可以直接从项目已有的工单开始。

进入执行阶段，主会话调用 `mattskills-enhanced` 担任组长，自动为每张新票分配执行 agent 和独立工作树，逐票审查提交与验收证据。需要返修时，组长把问题派回原执行会话；多张票依赖同一项工作时，组长先查已有工单，必要时创建新的 issue 并派工。各票通过审核后，组长按批次将交付材料送到指定位置，确认送达并记入组账。

安装技能入口和运行交接 hook 需要 Python 3.9 或更新版本。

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

## 配置交接 hook

[hook 源码和安装器](skills/mattskills-enhanced/scripts/handoff.py)随仓库发布。以下示例用于 Windows PowerShell。从本仓库根目录执行，先安装 Codex 技能入口，再为当前用户注册 hook。

```powershell
python install_skill.py codex
$hook = (Resolve-Path 'skills/mattskills-enhanced/scripts/handoff.py').Path
python -I $hook ensure --host codex
```

| 配置项 | 位置或行为 |
| --- | --- |
| Codex 注册文件 | 默认是用户目录下的 `.codex/hooks.json`。设置了 `CODEX_HOME` 时使用该目录中的 `hooks.json`。 |
| 注册事件 | `UserPromptSubmit` 记录会话忙碌，`Stop` 检查自然结束，`Interrupt` 处理用户手动停止。安装器保留其他 hook。 |
| 本机运行文件 | 安装器将处理程序复制到用户目录的 `.mattskills-enhanced/mattskills_handoff.py`。更新仓库后重跑 `ensure` 即可同步。 |
| 注册结果 | `installed/repaired` 表示已安装或修复；已有可用注册和相同程序时返回 `skipped`。已有配置需要变更时，其原始内容备份在用户目录的 `.mattskills-enhanced/`。 |
| 交接状态 | 登记参与会话后，状态保存在同一目录的 `handoffs.sqlite3`。数据库、回执和本机配置均由使用者本地维护。 |

### 确认当前会话已加载

按 Codex 提示加载或信任 hook。将示例值替换为实际组长会话 ID、项目根目录、批次和该会话的工作目录。执行者也用同样的命令登记，使用自己的会话 ID 和工作树目录。

```powershell
python -I $hook register '组长会话ID' 'D:\work\project' 'batch-01' 'D:\work\project'
python -I $hook status '组长会话ID'
```

在已登记的会话提交下一条正常提示后，再查 `status`。`session.seen` 会记录最近收到的实际事件，如 `UserPromptSubmit`。如果它一直为空，核对会话 ID、实际工作目录及宿主的加载状态，期间采用手动交接。五分钟检查从确认送达并执行 `delivered` 后开始，具体用法见[登记与回执](skills/mattskills-enhanced/SKILL.md#codex-登记与回执)。

### Claude Code 和 DeepSeek Harness

为对应宿主运行上方的技能入口安装命令。在 PowerShell 中沿用同一个 `$hook` 路径，按当前宿主执行 `python -I $hook ensure --host claude` 或 `python -I $hook ensure --host deepseek`。当前版本返回 `mode: manual` 和降级原因。组长在组账记录交接编号、版本和收件人，读回送达，五分钟后核对首个实际操作；用户手停时暂停续办。[手动交接步骤](skills/mattskills-enhanced/SKILL.md#手动交接)
