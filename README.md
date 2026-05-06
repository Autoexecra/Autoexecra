# Embedded Agent

面向嵌入式 Linux 的测试优先多 Agent 智能体。它不是把 Copilot、Codex、Claude Code 的能力原样搬过来，而是先筛掉不适合开发板环境的部分，再把真正有用的能力做成一个更适合板卡测试、脚本生成和问题定位的工具。

当前版本已经实现：多 Agent 协同、技能系统、测试步骤 JSON、失败后诊断、50 case 回归套件、CLI、带 20 套 Autoexecra 同级主题的分页式 Web 控制台（总览、Case、执行中心、报告查看、Agent 会话、模型配置、系统配置）、systemd 服务文件、多模型接入框架，以及围绕嵌入式功能测试的报告与 skill 生成。

## 1. 设计原则

- 功能测试优先：先确保板卡能跑、能测、能追踪，再谈泛化 Agent 能力。
- 嵌入式优先：保留轻量、可离线、低耦合、易部署的能力，避免把桌面/IM/多媒体能力塞进板卡环境。
- 多 Agent 真正落地：不是一个 orchestrator 调几个函数，而是独立的路由、规划、执行、校验、报告、skill 生成角色。
- 借鉴 CowAgent，但不照搬重量级部分：复用其事件/插件与 OpenAI 兼容思路，裁掉 IM 渠道、语音图像和社交机器人能力。

## 2. 从 CowAgent / Copilot / Codex / Claude Code 保留了什么

保留的能力：

- 任务规划与步骤分解
- OpenAI 兼容模型接入和多模型切换
- Skills / 工具扩展思路
- 面向执行链路的 CLI 工作流
- 失败后继续采集信息并沉淀可复用资产

明确裁掉的能力：

- 微信、飞书、钉钉、QQ 等 IM 渠道
- 语音、图像、办公流程自动化
- 面向社交机器人的长期对话机制
- 与嵌入式测试无关的重型功能

## 3. 已实现的多 Agent

当前主链路包含以下角色：

1. RoutingAgent
   根据复杂度、历史失败、免费模型优先策略选择每个阶段的模型。
2. PlannerAgent
   结合测试计划、历史失败与 skills 生成执行策略。
3. TesterAgent
   负责逐步执行测试、触发重试、执行失败诊断技能。
4. ValidatorAgent
   在步骤失败时对 stdout/stderr 和断言失败原因做二次归因。
5. ReporterAgent
   输出中文测试总结、结论和后续建议。
6. SkillGeneratorAgent
   根据本轮结果生成新的复用 skill。
7. PluginManager
   参考 CowAgent 的事件/插件思路，在关键生命周期注入诊断逻辑。

## 4. 架构图

```mermaid
flowchart LR
    User --> CLI[CLI]
    User --> WEB[Web API]
    CLI --> ORCH[Orchestrator]
    WEB --> ORCH
    ORCH --> ROUTE[RoutingAgent]
    ORCH --> PLAN[PlannerAgent]
    ORCH --> TEST[TesterAgent]
    ORCH --> VALID[ValidatorAgent]
    ORCH --> REPORT[ReporterAgent]
    ORCH --> SKILL[SkillGeneratorAgent]
    ORCH --> PLUGINS[PluginManager]
    TEST --> RUNNER[EmbeddedTestRunner]
    ORCH --> HISTORY[HistoryStore]
    ORCH --> MODELS[OpenAI-Compatible Model Gateway]
```

## 5. CowAgent 的具体借鉴点

本项目不是简单“参考一下”，而是明确继承了 CowAgent 中对本场景真正有用的设计思想：

- 事件上下文和事件动作模型：参考了 CowAgent 的 `plugins/event.py`
- 插件/钩子式能力注入：参考了 CowAgent 的 `plugins/plugin_manager.py`
- OpenAI 兼容模型接入思路：参考了 CowAgent 的 `models/openai_compatible_bot.py`

在这个基础上做了嵌入式化裁剪：

- 插件系统只围绕测试生命周期，不再围绕聊天消息生命周期
- 模型网关只保留 OpenAI 兼容调用，不引入多余的聊天渠道依赖
- 失败诊断插件只注入板卡相关技能，例如 dmesg、meminfo、df、/proc/net/dev

## 6. 目录说明

```text
embedded-agent/
  main.py
  config.json.example
  requirements.txt
  README.md
  catalogs/
    embedded_regression_suite.json
  docs/
    design.md
    usage.md
    testing.md
  examples/
    skills/
    teststeps/
      smoke_gpio.json
      filesystem_sanity.json
      retry_cwd.json
      network_inventory.json
      intentional_failure.json
      procfs_core.json
      memory_cpu.json
      user_identity.json
      text_tools.json
      python_json.json
      archive_roundtrip.json
      symlink_stat.json
      env_injection.json
      process_inventory.json
      remote_iperf.json
      workspace_cleanup.json
  plugins/
    failure_diagnostics/
  skills/
    basic_env.skill.json
    failure_diagnostics.skill.json
    network_snapshot.skill.json
    filesystem_prep.skill.json
    process_snapshot.skill.json
    procfs_snapshot.skill.json
    python_runtime.skill.json
    shell_tools.skill.json
    ssh-helper.skill.md
    ssh-helper.pre_steps.json
    ssh-helper.test_steps.template.json
    archive_tools.skill.json
    remote-iperf/
      SKILL.md
      pre_steps.json
      failure_steps.json
      test_steps.template.json
    workspace_cleanup.skill.json
  src/
    agents.py
    cli.py
    config.py
    events.py
    history.py
    llm_router.py
    models.py
    orchestrator.py
    plugin_manager.py
    skills.py
    test_runner.py
    validators.py
    web.py
  webui_static/
    base.css
    index.html
    index.js
    models.html
    models.js
    settings.html
    settings.js
    shared.js
  system/
    embedded-agent.service
  tests/
    test_config.py
    test_llm_router.py
    test_orchestrator.py
    test_plugin_manager.py
    test_runner.py
    test_skill_manager.py
```

## 7. 配置重点

### 7.1 模型优先级

默认优先使用：

- `github_models_gpt5mini`，模型名 `gpt-5-mini`

然后才是：

- `siliconflow_qwen_free`
- `siliconflow_deepseek_v3`

### 7.2 GitHub 模型接入

推荐三种方式：

1. 通过环境变量

```bash
export GITHUB_TOKEN=your_github_token
```

2. 通过 GitHub CLI

```bash
gh auth login
python3 main.py --config config.json probe-models
```

3. 复用本机 Copilot 登录态

如果当前机器已经存在 `~/.copilot/config.json`，系统会自动尝试读取其中可用的 token，并在 `list-models` / `config-show` 中以 `credential_source` 展示来源。输出会自动脱敏，不会回显明文 token。

配置样例已支持：

- `api_key_env: GITHUB_TOKEN`
- `api_key_command: gh auth token`
- `copilot_config_path: ~/.copilot/config.json`

说明：当前实现不会抓取 VS Code 私有会话上下文；它只读取本机可见的 Copilot 配置文件或显式凭证，并在配置展示时统一脱敏。

## 8. 快速开始

```bash
cd embedded-agent
cp config.json.example config.json
python3 -m pip install -r requirements.txt
python3 main.py --config config.json config-show
python3 main.py --config config.json list-skills
python3 main.py --config config.json list-models
python3 main.py --config config.json list-targets
python3 main.py --config config.json list-cases --suite catalogs/embedded_regression_suite.json
python3 main.py --config config.json validate-steps --test-steps examples/teststeps/smoke_gpio.json
python3 main.py --config config.json validate-steps --test-steps examples/teststeps/remote_iperf.json
python3 main.py --config config.json probe-models
python3 main.py --config config.json generate-test-steps --skills remote-iperf,ssh-helper --task "为开发板生成 helper server iperf 预检查步骤" --output runtime/generated-remote-iperf.json --target embedded-linux-with-helper --target-profile helper_ssh
python3 main.py --config config.json run --test-steps examples/teststeps/smoke_gpio.json --task "板卡冒烟测试" --skills basic_env
python3 main.py --config config.json run --test-steps examples/teststeps/permissions_sanity.json --task "权限检查" --skills permissions-audit
python3 main.py --config config.json run --test-steps examples/teststeps/performance_smoke.json --task "性能冒烟" --skills performance-probe
python3 main.py --config config.json run --test-steps examples/teststeps/gpio_inventory.json --task "GPIO 能力盘点" --skills gpio-probe
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic
python3 main.py --config config.json run-suite --suite catalogs/embedded_regression_suite.json
python3 main.py --config config.json web --host 0.0.0.0 --port 8080
```

Web 控制台页面：

- `/`：只保留工作台总览、工作流入口、就绪状态和手工回归摘要
- `/cases`：50 个回归 case 的搜索、筛选、手工结论对照和一键执行
- `/runs`：plan 校验、plan 执行、suite/case 运行、skill 生成 teststeps
- `/reports`：历史报告列表、suite 报告和手工回归摘要查看
- `/chat`：agent 会话窗口，显示模型路由、建议 case，并可直接触发 `run-case`
- `/models`：provider 与角色模型顺序配置
- `/settings`：skills / targets 快速开关和完整 JSON 配置编辑

所有页面共用 20 套主题，主题数量与 `~/luminChat/Autoexecra` 当前主题数量保持一致。

## 9. Skills 与 Test Steps 的区分

当前实现明确区分了两类资产：

- `teststeps/*.json`：具体执行步骤和断言，是 runner 直接执行的对象
- `skills/*`：知识、模板、前置步骤、失败诊断和 teststeps 生成上下文

当前 skill 支持三种格式：

- 传统 JSON：`*.skill.json`
- openclaw 风格单文件 Markdown：`*.skill.md`
- CowAgent 风格目录技能：`<skill>/SKILL.md` 加 sidecar JSON

其中 Markdown / CowAgent skill 可附带：

- `pre_steps.json`
- `failure_steps.json`
- `test_steps.template.json`

这使得 skill 既可以表达说明性知识，也可以产出具体的 teststeps JSON。

## 10. 覆盖的测试能力

当前内置样例和 50 case 已覆盖：

- 冒烟与基础环境
- 文件系统、归档、符号链接、环境变量、cwd / retry
- procfs、进程、用户身份
- 权限 mode 与不可执行数据文件检查
- 轻量性能冒烟与短时稳定性循环
- 网络信息与预期失败链路
- GPIO / I2C / UART 能力盘点
- 辅助服务器 SSH / iperf 预检查模板

## 11. 支持的测试步骤能力

当前 `teststeps.json` 已支持：

- `executor` (`local` / `ssh`)
- `target_profile`
- `contains`
- `not_contains`
- `regex`
- `stderr_contains`
- `file_exists`
- `exit_code`
- `retry`
- `cwd`
- `env`

## 12. 本次已验证结果

已实际完成并确认：

- `python3 -m pytest -q` 通过，当前为 `15 passed`
- `python3 -m pytest -q tests/test_web.py` 通过
- `python3 scripts/verify_live_web.py --base-url http://127.0.0.1:8080` 通过
- 新增 `permissions_sanity`、`performance_smoke`、`stability_loop`、`gpio_inventory`、`i2c_inventory`、`uart_inventory` 已逐个执行成功
- 更新后的 `catalogs/embedded_regression_suite.json` 已按 `run-case` 串行逐条执行 50 次，`matched_expectation = 50/50`
- live Web 已验证 `/`、`/cases`、`/runs`、`/reports`、`/chat`、`/models`、`/settings`、`/health`、`/api/overview`
- `action=agent-chat` 已返回模型路由信息和建议 case
- 浏览器已实测 `Case` 搜索页、`执行中心`、`报告查看` 和 `Agent 会话` 的核心交互
- 20 主题、多页面导航和新页面资产已进入自动化测试
- `tags`
- `on_failure_skills`

示例：

```json
{
  "id": "retry_01",
  "name": "Retry once in cwd",
  "command": "if [ -f marker.txt ]; then echo recovered; else touch marker.txt; echo first-run; exit 1; fi",
  "cwd": "runtime/retry-case",
  "retry": 1,
  "timeout": 20,
  "expect": {
    "contains": "recovered",
    "file_exists": "marker.txt",
    "exit_code": 0
  }
}
```

SSH helper 示例：

```json
{
  "id": "helper_01",
  "name": "Check helper iperf",
  "executor": "ssh",
  "target_profile": "helper_ssh",
  "command": "command -v iperf3 || command -v iperf",
  "timeout": 20,
  "expect": {
    "exit_code": 0
  }
}
```

## 11. SSH Helper 与远端执行

现在已经实现 target profile 机制，可让开发板本机通过 SSH 调用辅助服务器执行命令，例如 iperf 前置检查、远端日志采集或构建辅助动作。

示例配置在 `config.json.example` 中已经给出：

- `targets.entries.local`
- `targets.entries.helper_ssh`

查看当前 target：

```bash
python3 main.py --config config.json list-targets
```

生成 helper server 测试步骤：

```bash
python3 main.py --config config.json generate-test-steps \
  --skills remote-iperf,ssh-helper \
  --task "为开发板生成 helper server iperf 预检查步骤" \
  --output runtime/generated-remote-iperf.json \
  --target embedded-linux-with-helper \
  --target-profile helper_ssh
```

内置的 [skills/remote-iperf](skills/remote-iperf) 和 [skills/ssh-helper.skill.md](skills/ssh-helper.skill.md) 就是这个工作流的参考实现。

## 12. 回归测试套件

项目内置了详细回归套件 `catalogs/embedded_regression_suite.json`，当前包含 50 个 case，覆盖：

- 冒烟与基础环境
- 文件系统、归档、符号链接、工作区清理
- procfs、进程、内存、CPU、用户身份
- shell 文本工具与 Python 运行时
- 网络采集与失败诊断链路

建议先列出 case，再逐个执行：

```bash
python3 main.py --config config.json list-cases --suite catalogs/embedded_regression_suite.json
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_50_failure_diag
```

运行命令：

```bash
python3 main.py --config config.json run-suite --suite catalogs/embedded_regression_suite.json
```

本次开发过程中，已经按 `run-case` 逐条人工执行 50 个 case，结果保存在：

- `reports/manual-50-case-summary.md`
- `reports/manual-50-case-results.json`

## 13. Web API

启动：

```bash
python3 main.py --config config.json web --host 0.0.0.0 --port 8080
```

接口：

- `GET /health`
- `GET /api/overview`
- `GET /api/manual-results`
- `POST /api/run`

运行测试：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"test_steps":"examples/teststeps/smoke_gpio.json","task":"web 冒烟测试","skills":["basic_env"]}'
```

模型探测：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"probe-models"}'
```

套件执行：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"run-suite","suite":"catalogs/embedded_regression_suite.json"}'
```

单个 case：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"run-case","suite":"catalogs/embedded_regression_suite.json","case":"case_01_smoke_basic"}'
```

agent 会话：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"agent-chat","message":"给我推荐一个适合当前环境的回归 case","history":[]}'
```

查看配置与模型：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"config-show"}'

curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"list-models"}'
```

查看 target 与生成 teststeps：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"list-targets"}'

curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"generate-test-steps","skills":["remote-iperf","ssh-helper"],"task":"为开发板生成 helper server iperf 预检查步骤","output":"runtime/generated-remote-iperf-web.json","target":"embedded-linux-with-helper","target_profile":"helper_ssh"}'
```

## 14. 输出产物

- 单次运行报告：`reports/*.md`
- 单次运行元数据：`reports/*.json`
- 回归套件报告：`reports/suite-*.md`
- 50 case 手工执行摘要：`reports/manual-50-case-summary.md`
- 50 case 手工执行明细：`reports/manual-50-case-results.json`
- 自动生成 skill：`skills/generated-*.skill.json`
- skill 生成的 teststeps：`runtime/*.json`

## 15. systemd 部署

服务文件已经放在 `system/embedded-agent.service`。

```bash
sudo mkdir -p /opt/embedded-agent /etc/embedded-agent
sudo cp -r ./* /opt/embedded-agent/
sudo cp config.json /etc/embedded-agent/config.json
sudo cp system/embedded-agent.service /etc/systemd/system/embedded-agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now embedded-agent
```

## 16. 当前验证状态

当前版本已经完成以下验证：

- `pytest` 单元测试通过，目前为 `15 passed`
- CLI `list-skills` 通过
- CLI `config-show` / `list-models` / `list-targets` / `list-cases` / `run-case` / `generate-test-steps` 通过
- 50 个回归 case 已按 `run-case` 逐条执行，并全部匹配预期
- Web `/health` 通过
- Web `/api/run` 通过，包含 `run-case` / `generate-test-steps` / `agent-chat`
- Web `/` / `/chat` / `/models` / `/settings` 路径可访问
- Web 主题数量与 Autoexecra 保持 20 套一致，首页提供 case 一键执行入口
- 失败路径 case 在单 case 和 suite 两种入口中都按预期失败并匹配期望

如果你下一步要继续强化，这个版本最自然的方向是：

1. 增加串口执行器，与当前 SSH helper profile 并列
2. 增加更多板卡专项 skills，例如 GPIO/I2C/SPI/UART
3. 把 ValidatorAgent 扩展成真正的修复建议 Agent