# 测试文档

## 1. 目标

本项目测试分四层：

- 单元测试
- CLI 集成测试
- Web 集成测试
- 50 case 逐条手工回归
- systemd 部署后页面实机验证

## 2. 自动化测试列表

| ID | 类别 | 测试内容 | 命令 / 资产 | 期望结果 |
|---|---|---|---|---|
| T01 | Loader | 解析 `contains` / `regex` / `file_exists` | `tests/test_runner.py` | 通过 |
| T02 | Runner | 验证 `retry` 与 `cwd` | `tests/test_runner.py` | 通过 |
| T03 | Router | 免费模型优先策略 | `tests/test_llm_router.py` | 通过 |
| T04 | Plugin | 失败时自动注入诊断 skill | `tests/test_plugin_manager.py` | 通过 |
| T05 | Orchestrator | 单次运行会生成报告和 skill | `tests/test_orchestrator.py` | 通过 |
| T06 | Suite | 预期失败 case 能正确匹配 | `tests/test_orchestrator.py` | 通过 |
| T07 | Run Case | 单 case 返回 `matched_expectation` | `tests/test_orchestrator.py` | 通过 |
| T08 | Config | Copilot 配置解析与脱敏 | `tests/test_config.py` | 通过 |
| T09 | Config | `config-get` / `config-set` 路径写入 | `tests/test_config.py` | 通过 |
| T10 | Skill | `skills.entries.*.enabled` 生效 | `tests/test_skill_manager.py` | 通过 |
| T11 | Skill | `*.skill.md` 与 `SKILL.md` 目录格式可加载 | `tests/test_skill_manager.py` | 通过 |
| T12 | Runner | SSH target profile 与远端 `file_exists` 生效 | `tests/test_runner.py` | 通过 |
| T13 | Generator | skill 模板可回退生成有效 teststeps JSON | `tests/test_orchestrator.py` | 通过 |
| T14 | CLI | 列出技能 | `python3 main.py --config config.json list-skills --details` | 返回 skills 列表与启用状态 |
| T15 | CLI | 列出 target | `python3 main.py --config config.json list-targets` | 返回 local/helper target |
| T16 | CLI | 模型探测 | `python3 main.py --config config.json probe-models` | 输出每个 provider 状态 |
| T17 | CLI | 查看 case 列表 | `python3 main.py --config config.json list-cases --suite catalogs/embedded_regression_suite.json` | 返回 50 个 case |
| T18 | CLI | 执行单 case | `python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic` | 单 case 成功并生成报告 |
| T19 | CLI | 从 skill 生成 teststeps | `python3 main.py --config config.json generate-test-steps --skills remote-iperf,ssh-helper ...` | 输出有效 JSON 文件 |
| T20 | Web | 健康检查 | `GET /health` | 返回 `{"ok": true}` |
| T21 | Web | 运行单个测试计划 | `POST /api/run` | 返回 success/report/skill 信息 |
| T22 | Web | 运行单 case | `POST /api/run` with `action=run-case` | 返回 case 结果 |
| T23 | Web | 生成 teststeps | `POST /api/run` with `action=generate-test-steps` | 返回生成文件与 plan |
| T24 | Web | 总览接口 | `GET /api/overview` | 返回 config / skills / targets / recent_runs / manual_results |
| T25 | Web | 页面静态资源 | `GET /`, `GET /cases`, `GET /runs`, `GET /reports`, `GET /chat`, `GET /models`, `GET /settings` | 返回 HTML 并完成前端渲染 |
| T26 | Web | Agent 会话接口 | `POST /api/run` with `action=agent-chat` | 返回回复、模型路由和建议 case |
| T27 | Web Asset | 主题数和新页面资产 | `tests/test_web.py` | 20 个主题、Dashboard / Cases / Runs / Reports / Chat 页面存在 |
| T28 | Web Live | live 页面与 API 验收 | `python3 scripts/verify_live_web.py --base-url http://127.0.0.1:8080` | 页面、API、配置写回、chat、报告、case 执行通过 |
| T29 | CLI | 权限测试样例 | `examples/teststeps/permissions_sanity.json` | 通过 |
| T30 | CLI | 性能测试样例 | `examples/teststeps/performance_smoke.json` | 通过 |
| T31 | CLI | 稳定性样例 | `examples/teststeps/stability_loop.json` | 通过 |
| T32 | CLI | GPIO/I2C/UART 盘点样例 | `gpio_inventory.json` / `i2c_inventory.json` / `uart_inventory.json` | 通过 |
| T33 | Deploy | systemd 开机自启 | `systemctl enable --now embedded-agent` | 服务处于 active (running) |

## 3. 50 Case 回归矩阵

`catalogs/embedded_regression_suite.json` 当前包含 50 个 case，按主题分组如下：

- 01-05：冒烟与基础环境
- 06-10：文件系统、归档、符号链接、环境变量
- 11-15：procfs、进程、身份与清理链路
- 16-21：权限、性能、稳定性
- 22-30：文本工具、Python、内存 CPU
- 31-37：网络、归档
- 38-41：GPIO、I2C、UART 能力盘点
- 42-50：用户、环境变量、进程权限组合、失败诊断链路

逐条人工测试时使用的入口不是 `run-suite`，而是逐个调用 `run-case`。

## 4. 推荐执行顺序

```bash
python3 -m pytest -q
python3 main.py --config config.json list-models
python3 main.py --config config.json list-targets
python3 main.py --config config.json probe-models
python3 main.py --config config.json list-cases --suite catalogs/embedded_regression_suite.json
python3 main.py --config config.json generate-test-steps --skills remote-iperf,ssh-helper --task "helper iperf precheck" --output runtime/generated-remote-iperf.json --target embedded-linux-with-helper --target-profile helper_ssh
python3 main.py --config config.json run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic
python3 main.py --config config.json run-suite --suite catalogs/embedded_regression_suite.json
python3 main.py --config config.json web --host 127.0.0.1 --port 8080
```

## 5. 模型可用性测试命令

只测试模型接入是否可用：

```bash
python3 main.py --config config.json probe-models
```

如果你使用 GitHub CLI：

```bash
gh auth login
python3 main.py --config config.json probe-models
```

如果你使用环境变量：

```bash
export GITHUB_TOKEN=your_github_token
python3 main.py --config config.json probe-models
```

如果你已经在本机登录过 Copilot，则可以直接检查：

```bash
python3 main.py --config config.json list-models
python3 main.py --config config.json config-get providers.github_models_gpt5mini.credential_source
```

## 6. 已执行验证

本次开发过程中，已实际执行：

- `python3 -m pytest -q tests/test_config.py tests/test_skill_manager.py tests/test_orchestrator.py`
- `python3 -m pytest -q tests/test_runner.py`
- `python3 -m pytest -q tests/test_web.py`
- `python3 -m pytest -q`
- `python3 main.py --config config.json.example list-cases --suite catalogs/embedded_regression_suite.json`
- `python3 main.py --config config.json.example list-targets`
- `python3 main.py --config config.json.example validate-steps --test-steps examples/teststeps/remote_iperf.json`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/permissions_sanity.json --task 'permissions check'`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/performance_smoke.json --task 'performance check'`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/stability_loop.json --task 'stability check'`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/gpio_inventory.json --task 'gpio inventory'`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/i2c_inventory.json --task 'i2c inventory'`
- `python3 main.py --config config.json.example run --test-steps examples/teststeps/uart_inventory.json --task 'uart inventory'`
- `python3 main.py --config config.json.example generate-test-steps --skills remote-iperf,ssh-helper --task '为开发板生成 helper server iperf 预检查步骤' --output runtime/generated-remote-iperf.json --target embedded-linux-with-helper --target-profile helper_ssh`
- `python3 main.py --config config.json.example run-case --suite catalogs/embedded_regression_suite.json --case case_01_smoke_basic`
- `python3 main.py --config config.json.example run-case --suite catalogs/embedded_regression_suite.json --case case_50_failure_diag`
- 对 `catalogs/embedded_regression_suite.json` 中 50 个 case 逐条执行 `run-case`
- `curl http://127.0.0.1:8080/health`
- `curl http://127.0.0.1:8080/api/overview`
- `curl -X POST http://127.0.0.1:8080/api/run -H 'Content-Type: application/json' -d '{"action":"agent-chat","message":"帮我推荐一个适合当前环境的回归 case","history":[]}'`
- `python3 scripts/verify_live_web.py --base-url http://127.0.0.1:8080`
- 浏览器验证 `/`、`/cases`、`/runs`、`/reports`、`/chat`，并确认分页导航、case 搜索、一键执行、报告查看和 chat 回复正常
- `systemctl enable --now embedded-agent`

实际结果：

- 聚焦自动化测试通过，完整 `pytest` 为 `15 passed`
- 50 个 case 全部完成执行
- 50 个 case 全部 `matched_expectation = true`
- 其中 `case_35_network_expected_failure` 和 `case_50_failure_diag` 为预期失败路径，实际失败但匹配期望，因此整体验证通过
- `generate-test-steps` 成功输出 `runtime/generated-remote-iperf.json`
- Web 工作台、Case 页、执行中心、报告查看页、agent 会话页、模型配置页、系统配置页均可访问
- `agent-chat` 能返回模型路由和建议 case
- 20 个主题、多页面导航和新页面资产已进入自动化检查
- live 验收脚本已验证页面 DOM、路由、配置写回、case 执行和报告读取
- systemd 服务状态为 `active (running)`

手工执行明细保存在：

- `reports/manual-50-case-summary.md`
- `reports/manual-50-case-results.json`