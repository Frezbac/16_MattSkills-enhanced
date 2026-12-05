# MattSkills-enhanced

MattSkills-enhanced 配合 Matt Pocock 的工程工作流，把需要多个 agent 集群协作的复杂目标拆成可独立验收的实施工单（ticket），再按组、按批推进。每批由一个主会话担任组长，负责自动派工、逐票审查、组织返修和交付。调用名为 `mattskills-enhanced`。

## 工作模式

```mermaid
flowchart TD
    goal["复杂目标"] --> plan["主会话写规格、拆工单"]
    plan --> lead["组长按依赖派工"]
    existing["已有实施工单"] --> lead
    lead --> a["工单 A · 执行会话 A"]
    lead --> b["工单 B · 执行会话 B"]
    a --> review{"组长逐票审核：这张票通过了吗？"}
    b --> review
    review -->|发现实现本批目标还缺工作| lookup{"组长查重：已有工单负责吗？"}
    lookup -->|有| owner["交原负责人接续"]
    owner --> review
    lookup -->|无，可独立验收| ticket["组长创建 issue，写明依赖与验收条件"]
    ticket --> lead
    review -->|需返修| repair["原执行会话修正并提交新版本"]
    repair --> review
    review -->|通过| batch{"本批如何送审？"}
    batch -->|分批| partial["先交付已签收的工单"]
    batch -->|整批| whole["全批签收后验证同一集成版本"]
    partial --> receipt["组长送达指定位置，读回并记入组账"]
    whole --> receipt
```

图中 A、B 是两张可以并行的工单，各自在独立工作树中执行。组长逐票审核，一张票返修时，另一张仍可推进。

1. **把目标拆成工单。** 主会话可以先用 `to-spec` 明确目标和验收条件，再用 `to-tickets` 拆成实施工单，记录每票的交付物及依赖。已有工单的项目可以直接进入派工阶段。
2. **组长派工，执行会话并行工作。** 主会话调用本技能，为本批每张新票分配一个执行 agent、一个专属会话和一棵从指定 Git 版本建立的工作树。组长在组账中记录工单与会话、工作树的对应关系，读回首个实际操作后确认开工。无依赖的票可以同时推进。
3. **组长主动找遗漏，查重后建票派工。** 派工时对照本批目标与工单覆盖范围，推进和复审时再查阻塞、接口及组合验证结果。例如，两张票都需要同一个解析器，组长先查谁在负责；已有工单就交原执行者。若尚未有人负责且能独立验收，组长就在目标项目创建 issue、关联受影响的票，并派新的执行 agent。解析器通过审核后，原调用方接入同一版本并复验。
4. **逐票审查，返修回原会话。** 执行者提交确切版本、逐项验收结果和复跑方法。组长独立核对；发现缺口时，把失败证据及待补项派回原票、原人、原会话，收到新提交后复审。组账保留每轮裁决。
5. **按约定交付批次。** 分批送审时，已签收的票可先交付；整批送审时，等全批签收，再在同一集成提交上检验组合结果。组长把工单清单、版本、验收证据和签收记录送到指定位置，确认送达并记入组账，本批完成。

每批在同一种宿主内运行。交接 hook 辅助组长检查“任务送到了吗、对方开工了吗”；代码和交付物仍由组长按工单验收条件审核。

## 安装与配置

安装技能入口和运行交接 hook 需要 Python 3.9 或更新版本。

克隆本仓库，在仓库根目录执行当前宿主对应的安装命令。安装后的入口会读取本机克隆中的维护源，请保留克隆的位置。

| 宿主 | 安装技能入口 | 交接模式 |
| --- | --- | --- |
| Windows Codex | `python install_skill.py codex` | [配置交接 hook](#配置交接-hook)，支持自然结束检查、手停取消和五分钟桌面提醒 |
| Claude Code | `python install_skill.py claude` | [手动交接](#claude-code-和-deepseek-harness)，当前适配器无法可靠取得手停事件来取消后台检查 |
| DeepSeek Harness | `python install_skill.py deepseek` | [手动交接](#claude-code-和-deepseek-harness)，当前兼容桥缺少所需的手停与接手状态组合 |

安装后，在目标项目调用 `mattskills-enhanced`，给出已有实施票和本批组账。技能首次运行时只准备当前宿主的交接检查。组长的操作步骤见[技能说明](skills/mattskills-enhanced/SKILL.md)。

### 配置交接 hook

Windows Codex 用户可在仓库根目录运行以下 PowerShell 命令，立即为当前用户注册或检查 hook。[hook 源码和安装器](skills/mattskills-enhanced/scripts/handoff.py)

```powershell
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

#### 确认当前会话已加载

按 Codex 提示加载或信任 hook。将示例值替换为实际组长会话 ID、项目根目录、批次和该会话的工作目录。执行者也用同样的命令登记，使用自己的会话 ID 和工作树目录。

```powershell
python -I $hook register '组长会话ID' 'D:\work\project' 'batch-01' 'D:\work\project'
python -I $hook status '组长会话ID'
```

在已登记的会话提交下一条正常提示后，再查 `status`。`session.seen` 会记录最近收到的实际事件，如 `UserPromptSubmit`。如果它一直为空，核对会话 ID、实际工作目录及宿主的加载状态，期间采用手动交接。五分钟检查从确认送达并执行 `delivered` 后开始，具体用法见[登记与回执](skills/mattskills-enhanced/SKILL.md#codex-登记与回执)。

### Claude Code 和 DeepSeek Harness

安装对应入口后，在仓库根目录运行当前宿主的检查命令：

- Claude Code 用 `python -I skills/mattskills-enhanced/scripts/handoff.py ensure --host claude`
- DeepSeek Harness 用 `python -I skills/mattskills-enhanced/scripts/handoff.py ensure --host deepseek`

当前版本返回 `mode: manual` 和降级原因。组长在组账记录交接编号、版本和收件人，读回送达，五分钟后核对首个实际操作。用户手停时暂停续办。[手动交接步骤](skills/mattskills-enhanced/SKILL.md#手动交接)
