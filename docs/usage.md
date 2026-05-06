# 使用文档

## 1. 安装

```bash
cd embedded-agent
cp config.json.example config.json
python3 -m pip install -r requirements.txt
```

## 2. 模型配置

### 2.1 GitHub Models，优先 gpt-5-mini

支持三种凭证来源，按实际配置自动选择：

方式一：环境变量

```bash
export GITHUB_TOKEN=your_github_token
```

方式二：GitHub CLI

```bash
gh auth login
```

方式三：自动发现本机 Copilot 配置

如果当前用户目录下存在 `~/.copilot/config.json`，系统会尝试读取可用 token，并在 `list-models` / `config-show` 中显示 `credential_source`。输出默认脱敏。

探测命令：

```bash
python3 main.py --config config.json probe-models
python3 main.py --config config.json list-models
python3 main.py --config config.json config-show
```

### 2.2 SiliconFlow

```bash
export EMBEDDED_AGENT_SILICONFLOW_API_KEY=your_siliconflow_key
python3 main.py --config config.json probe-models
```

## 3. 常用 CLI

查看配置：

```bash
python3 main.py --config config.json config-show
python3 main.py --config config.json config-show --raw
python3 main.py --config config.json config-get providers.github_models_gpt5mini.credential_source
```

修改配置：

```bash
python3 main.py --config config.json config-set routing.default_role_models.planner '["github_models_gpt5mini"]'
python3 main.py --config config.json set-role-models planner github_models_gpt5mini siliconflow_qwen_free
```

查看与切换 skills：

```bash
python3 main.py --config config.json list-skills --details
python3 main.py --config config.json enable-skill basic_env
python3 main.py --config config.json disable-skill basic_env
```

查看执行 target：

```bash
python3 main.py --config config.json list-targets
```

说明：

- `local` 表示在板卡本机执行
- `helper_ssh` 表示通过 SSH 调用辅助服务器执行
- 在步骤 JSON 中使用 `executor: "ssh"` 和 `target_profile: "helper_ssh"` 即可切到远端执行

查看回归 case：

```bash
python3 main.py --config config.json list-cases --suite catalogs/embedded_regression_suite.json
```

校验步骤文件：

```bash
python3 main.py --config config.json validate-steps --test-steps examples/teststeps/smoke_gpio.json
```

探测模型：

```bash
python3 main.py --config config.json probe-models
```

执行单个测试计划：

```bash
python3 main.py --config config.json run --test-steps examples/teststeps/smoke_gpio.json --task "板卡冒烟测试" --skills basic_env
```

从 skill 生成 teststeps：

```bash
python3 main.py --config config.json generate-test-steps \
  --skills remote-iperf,ssh-helper \
  --task "为开发板生成 helper server iperf 预检查步骤" \
  --output runtime/generated-remote-iperf.json \
  --target embedded-linux-with-helper \
  --target-profile helper_ssh
```

这个命令会优先使用 skill 模板和 `models.skill` 对应模型生成 JSON；如果模型返回非 JSON，则自动回退到 skill 自带模板，保证输出文件仍然可执行。

逐条执行单个 case：

```bash
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_50_failure_diag
```

执行整套回归：

```bash
python3 main.py --config config.json run-suite --suite catalogs/embedded_regression_suite.json
```

## 4. Web 模式

启动：

```bash
python3 main.py --config config.json web --host 0.0.0.0 --port 8080
```

健康检查：

```bash
curl http://127.0.0.1:8080/health
```

Agent 会话：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"agent-chat","message":"帮我推荐一个适合当前环境的回归 case","history":[]}'
```

运行测试：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"test_steps":"examples/teststeps/smoke_gpio.json","task":"web 冒烟测试","skills":["basic_env"]}'
```

运行单个 case：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"run-case","suite":"catalogs/embedded_regression_suite.json","case":"case_01_smoke_basic"}'
```

列出 target 与生成 teststeps：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"list-targets"}'

curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"generate-test-steps","skills":["remote-iperf","ssh-helper"],"task":"为开发板生成 helper server iperf 预检查步骤","output":"runtime/generated-remote-iperf-web.json","target":"embedded-linux-with-helper","target_profile":"helper_ssh"}'
```

运行套件：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"run-suite","suite":"catalogs/embedded_regression_suite.json"}'
```

探测模型与查看配置：

```bash
curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"probe-models"}'

curl -X POST http://127.0.0.1:8080/api/run \
  -H 'Content-Type: application/json' \
  -d '{"action":"config-show"}'

获取总览与手工回归摘要：

```bash
curl http://127.0.0.1:8080/api/overview
curl http://127.0.0.1:8080/api/manual-results
```

Web 页面入口：

```bash
xdg-open http://127.0.0.1:8080/
xdg-open http://127.0.0.1:8080/cases
xdg-open http://127.0.0.1:8080/runs
xdg-open http://127.0.0.1:8080/reports
xdg-open http://127.0.0.1:8080/chat
xdg-open http://127.0.0.1:8080/models
xdg-open http://127.0.0.1:8080/settings
```

页面职责：

- `/`：工作台总览，只保留系统概览、工作流入口、就绪状态和手工回归摘要
- `/cases`：搜索和筛选 50 个回归 case，并直接点击执行单个 case
- `/runs`：集中执行 plan / suite / case，校验 teststeps，并从 skills 生成新的 teststeps
- `/reports`：查看历史报告、suite 报告和手工 50 项回归摘要
- `/chat`：和 agent 进行会话，查看模型路由、建议 case，并可直接触发 case 执行
- `/models`：配置 provider、角色模型顺序、探测模型可用性
- `/settings`：快速开关 skills / targets，编辑 `agent` / `execution` / `routing` / `plugins.entries` / `skills.entries` / `targets.entries`

主题说明：

- Web 七个页面共用 20 套主题，数量与 `~/luminChat/Autoexecra` 保持一致
- 主题选择通过右上角下拉框切换，保存在浏览器本地

live 验收：

```bash
python3 scripts/verify_live_web.py --base-url http://127.0.0.1:8080
```
```

## 5. 输出文件

- 单次报告：`reports/*.md`
- 单次元数据：`reports/*.json`
- 套件报告：`reports/suite-*.md`
- 50 case 手工执行摘要：`reports/manual-50-case-summary.md`
- 50 case 手工执行明细：`reports/manual-50-case-results.json`
- 生成 skill：`skills/generated-*.skill.json`
- 生成 teststeps：`runtime/*.json`
- Web 静态页面：`webui_static/*`

## 6. systemd 部署

```bash
sudo mkdir -p /opt/embedded-agent /etc/embedded-agent
sudo cp -r ./* /opt/embedded-agent/
sudo cp config.json /etc/embedded-agent/config.json
sudo cp system/embedded-agent.service /etc/systemd/system/embedded-agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now embedded-agent
sudo systemctl status embedded-agent --no-pager --lines=20
```

## 7. 注意事项

- `probe-models` 返回 `missing api key` 时，表示当前没有可用模型凭证，系统会退回本地 fallback 逻辑。
- GitHub Models 可达但返回 `429 RateLimitReached` 时，表示凭证有效但当前速率受限，不等于接入失败。
- `config-show` 会自动脱敏 `api_key`、`token`、`secret` 等敏感字段。
- skill 现在支持 `*.skill.json`、`*.skill.md`、`<skill>/SKILL.md` 三种格式。