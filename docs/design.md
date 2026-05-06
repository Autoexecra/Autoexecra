# 设计文档

## 1. 目标重述

本项目的目标不是做一个“什么都能聊”的 Agent，而是做一个适合嵌入式 Linux 环境、测试优先、具备多 Agent 协同能力的工程化工具。

核心要求分解如下：

- 在嵌入式 Linux 或板卡侧部署成本低
- 支持测试步骤 JSON 和 skills
- skill 与 teststeps 必须明确分层，skill 负责知识与模板，teststeps 负责执行细节
- 支持多模型平台接入与动态路由
- 优先保障功能测试、回归测试和问题定位
- 支持 CLI 和 Web 两种入口
- 能把测试经验沉淀为 skill 和报告
- Web 页面需要能够覆盖主要执行入口和配置入口，而不是只暴露裸 API

## 2. 需求审查结论

### 2.1 从 CowAgent 借什么

对本项目最有价值的 CowAgent 能力：

- 事件与插件式生命周期管理
- OpenAI 兼容模型封装思路
- 通过可扩展模块组织工具能力

### 2.2 不借什么

以下能力会显著拉高复杂度，却不提升嵌入式测试价值：

- IM 渠道适配
- 语音与图像主导交互
- 大而全的社交机器人能力
- 与板卡测试无关的办公自动化流程

## 3. 多 Agent 设计

### 3.1 RoutingAgent

输入：

- `complexity_score`
- 最近失败历史
- 免费模型优先策略

输出：

- planner / tester / validator / reporter / skill 五个阶段的模型选择结果

### 3.2 PlannerAgent

职责：

- 合并 `auto_skills` 和用户显式 skills
- 根据历史失败热点补充执行重点
- 输出中文执行策略

### 3.3 TesterAgent

职责：

- 按步骤执行测试
- 支持 `retry`、`cwd`、`env`
- 在失败时触发插件和诊断 skill

### 3.4 ValidatorAgent

职责：

- 对失败步骤做二次归因
- 把 stdout/stderr 与断言失败原因转换成更易读的诊断结论

### 3.5 ReporterAgent

职责：

- 输出中文测试总结
- 总结关键失败点和后续建议

### 3.6 SkillGeneratorAgent

职责：

- 把当前测试经验沉淀成下一轮可复用 skill
- 对失败 case 自动加入环境采集和日志采集步骤

### 3.7 TestStepGeneratorAgent

职责：

- 读取 skill 的说明、模板和 sidecar 资产
- 调用 `models.skill` 对应模型生成具体 teststeps JSON
- 当模型返回非 JSON 时回退到 skill 自带模板
- 让 skill 和 teststeps 在工作流上真正分开

## 4. 事件与插件系统

本项目实现了一个嵌入式化的轻量插件系统，参考 CowAgent 的事件模型，但只保留测试生命周期相关事件：

- `BEFORE_ROUTE`
- `AFTER_ROUTE`
- `BEFORE_PLAN`
- `AFTER_PLAN`
- `BEFORE_STEP`
- `AFTER_STEP`
- `STEP_FAILED`
- `BEFORE_REPORT`
- `AFTER_REPORT`
- `BEFORE_SKILL_GENERATION`
- `AFTER_SKILL_GENERATION`
- `BEFORE_SUITE`
- `AFTER_SUITE`

当前内置插件：

- `failure_diagnostics`

它会在失败步骤出现时自动注入：

- `failure_diagnostics`
- 如果步骤带 `network` tag，则额外注入 `network_snapshot`

## 5. 模型网关设计

### 5.1 目标

- 兼容 OpenAI 风格接口
- 支持 GitHub Models 与 SiliconFlow
- 优先免费模型
- 支持模型探测命令

### 5.2 当前默认路由策略

优先级：

1. `github_models_gpt5mini`
2. `siliconflow_qwen_free`
3. `siliconflow_deepseek_v3`

路由考虑因素：

- 是否免费
- 能力评分
- 历史失败情况下的可靠性评分
- 是否存在可用凭证

## 6. 测试执行模型

### 6.1 步骤语义

每个步骤支持：

- `executor` (`local` / `ssh`)
- `target_profile`
- shell command
- timeout
- cwd
- env
- retry
- allow_failure
- tags
- on_failure_skills

### 6.2 断言语义

每个步骤支持：

- `exit_code`
- `contains`
- `not_contains`
- `regex`
- `stderr_contains`
- `file_exists`

### 6.3 嵌入式适配原则

默认诊断命令只使用通用 Linux 能力：

- `uname -a`
- `cat /etc/os-release`
- `dmesg | tail`
- `cat /proc/meminfo`
- `df -h`
- `cat /proc/net/dev`

避免要求板卡必须额外安装重型依赖。

### 6.4 Target Profile 设计

当前执行目标通过 `targets.entries.*` 配置：

- `local`：板卡本机执行
- `helper_ssh`：通过 SSH 调用辅助服务器

这样可以在一个 teststeps JSON 中同时表达：

- 板卡本地步骤
- 辅助服务器步骤
- 例如 iperf 这种一端在 helper server、一端在开发板上的测试前置检查

## 7. Web 控制台设计

### 7.1 页面分层

Web UI 不再把所有动作塞进一个大页，而是拆成七个页面：

- `/`：工作台总览，只保留总览指标、工作流入口、就绪状态和最近摘要
- `/cases`：Case 搜索、筛选、手工结论对照和一键执行
- `/runs`：plan / suite / case 执行中心和 skill 生成 teststeps
- `/reports`：历史报告、suite 报告和手工回归摘要查看
- `/chat`：agent 会话窗口，显示模型路由、建议 case、快捷提问和会话历史
- `/models`：模型 / provider 管理
- `/settings`：系统、skills、targets 配置

这样做的原因是嵌入式现场通常需要：

- 先从总览判断当前环境是否就绪
- 再在 Case / 执行中心 / 报告中心之间按任务切换，而不是在一个长页面来回滚动
- 需要时再进入 chat、模型配置和系统配置页做辅助操作

### 7.2 API 设计

当前 Web 层包含：

- `GET /health`
- `GET /api/overview`
- `GET /api/manual-results`
- `POST /api/run`

其中 `POST /api/run` 通过 `action` 分发到 CLI 控制平面，包括：

- `run`
- `run-case`
- `run-suite`
- `generate-test-steps`
- `probe-models`
- `config-show`
- `config-batch-set`
- `validate-steps`
- `agent-chat`

前端层另外约束了两件事情：

- 主题数与 `~/luminChat/Autoexecra` 对齐，当前为 20 套
- 首页每个回归 case 都有直接执行按钮，避免必须先切回 CLI

## 8. 回归测试设计

回归套件 `catalogs/embedded_regression_suite.json` 覆盖了：

- 正常成功路径
- 文件系统验证
- 重试与隔离目录验证
- 网络标签路径
- 权限 mode / 不可执行文件验证
- 轻量性能冒烟与短时稳定性验证
- GPIO / I2C / UART 能力盘点
- 预期失败路径

其中预期失败路径并不是“没测通过”，而是明确验证：

- 失败能被识别
- 诊断技能会被注入
- suite 能正确把“预期失败”判为套件通过

另外，仓库还新增了不进入 50 case 主回归的远端样例资产：

- `examples/teststeps/remote_iperf.json`
- `skills/remote-iperf/`
- `skills/ssh-helper.skill.md`

这些资产用于辅助服务器场景，不强行纳入默认回归，避免在没有 helper server 的环境里造成误报。

## 9. 为什么这版更适合嵌入式

相比通用 Copilot 风格终端助手，这版更偏工程测试：

- 更强调结构化测试步骤而非自然语言随手执行
- 更强调失败后的可追踪性
- 更强调低依赖、低部署成本
- 更强调 test suite 与 report 资产沉淀

## 10. 当前落地状态与后续强化方向

已落地：

- SSH target profile 执行器
- Markdown / CowAgent / JSON 三种 skill 兼容层
- 从 skill 生成 teststeps JSON 的 CLI / Web 入口
- 基于 Autoexecra 主题语言迁移的四页式 Web 控制台和 20 主题对齐
- 带本地会话缓存、模型路由展示和建议 case 执行入口的 agent chat 页面
- 权限、性能、稳定性、GPIO、I2C、UART 的内置样例与 50 case 覆盖
- systemd 部署和当前服务器实机验证

建议的下一阶段增强：

1. 增加串口执行器，与 SSH helper 并列
2. 增加 GPIO / I2C / SPI / UART 专项技能库
3. 引入对历史失败相似性的检索
4. 让 ValidatorAgent 生成更具体的修复命令候选