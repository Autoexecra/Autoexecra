# autoexecra

`autoexecra` 是专为嵌入式 Linux 设备设计的 **Python Gateway**。
它把本地 LLM 调用、会话管理、工具调用和 web 界面封装为一个可远程部署的微服务，
同时提供了面向板级设备的一整套自动化发布流程。

## 🔑 主要功能与亮点

- **嵌入式就绪**：整个应用可安装到 `/opt/autoexecra`，配置文件在 `/etc/autoexecra`，
  并由 systemd 管理。为低资源设备量身定制。
- **智能模型管理**：Web UI 内置动态模型配置页面。
  - 添加/编辑任意提供商的 `provider`、`model`、`base_url`、`api_key` 等。
  - 自动/手动切换，多模型顺序候选、失败自动切换。
  - 20 种主题；页面记忆编辑状态。
- **会话与记忆**：持久化对话会话，可导入/导出，自动截断过长消息。
- **工具调用 & Webhook 支持**：可在会话中触发本地工具或 webhook。
- **自动化部署脚本**：
  - 本地 `deploy.py` 支持 `source` 与 `rpm` 两种模式。
  - 读取 `~/.ssh/config`，支持别名、端口、IdentityFile 及 ProxyCommand 跳板。
  - 自动排除开发目录，转 LF，远端执行 `install.sh`，并进行烟雾测试。
- **RPM 打包**：
  - `scripts/build_rpm.sh` 能从源码目录生成 `noarch` RPM，
    安装时执行 `%post` 逻辑自动调用 `install.sh`。
  - 方便在没有互联网的目标板（如 `tl3588`）上通过包管理器部署。
- **健壮性**：
  - 细粒度命令行参数（端口、目录、排除项、刷新配置等）。
  - 保留远端配置文件；仅在显式请求时覆盖。
  - 集成系统自检：`/healthz`、`/api/status`、`doctor` CLI。
- **开源友好**：
  - Apache-2.0 许可证，源代码已移除敏感配置。
  - 所有脚本和测试均含 SPDX 头。

这些功能结合，使 `autoexecra` 在嵌入式/板卡场景下既易用又方便维护。

## License

本项目采用 Apache-2.0 开源协议，完整文本见 [LICENSE](LICENSE)。

## 最简单的部署方式

先安装本地部署依赖：

```bash
python3 -m pip install -r requirements-ops.txt
```

建议先准备本地配置文件：

```bash
cp config.example.json config.json
```

然后在 `config.json` 里填写不同厂商模型对应的 `api_key`、`base_url`、`model`。

> 部署脚本不会通过命令行传入 LLM API Key。API Key 只放在配置文件里。

部署到 `root@192.168.0.11` 的最简单命令：

```bash
python3 deploy.py --host 192.168.0.11 --user root --clean
```

默认就会执行：

- 源码上传
- 远端安装
- `systemd` 启动
- 烟雾测试

## RPM 打包与部署

仓库已提供 [scripts/build_rpm.sh](scripts/build_rpm.sh)，默认行为如下：

- 源码目录：`/var/lib/autoexecra/openclaw-main`
- RPM 输出目录：`/var/lib/autoexecra/rpms`
- 包安装目录：`/opt/autoexecra`
- 配置目录：`/etc/autoexecra`

示例：

```bash
sh scripts/build_rpm.sh
python3 deploy.py --host 192.168.0.11 --user root --deployment-mode rpm --clean
```

当使用 `--deployment-mode rpm` 时，`deploy.py` 会先在本地调用 RPM 打包脚本，再把生成的 RPM 上传到目标主机并执行安装、启动和状态检查。

## `deploy.py` 会做什么

`deploy.py` 会通过 SSH 连接远端主机，然后：

1. 把本地整个工程复制到远端目录，默认是 `/opt/autoexecra`
2. 自动排除本地开发目录和缓存，例如 `.git`、`.vscode`、`.venv`、`__pycache__`
3. 自动把 Windows 文本换行转换为 Linux `LF`，避免远端 `install.sh` 因 `CRLF` 失败
4. 在远端执行 `install.sh`
5. 检查 `systemd` 服务状态
6. 检查 `/healthz` 和 `/api/status`

## 模型配置界面

Web UI 已内置模型配置界面：

- 可新增模型
- 可修改 `provider`、`model`、`base_url`、`api_key`、`temperature`、`max_tokens`
- 可选择手动模式固定使用某个模型
- 可选择自动模式，并按顺序设置候选模型
- 当前模型连接失败时，自动模式会切换到下一个模型
- 主题风格支持 20 种，且页面会记住你的主题和编辑状态
- 会话支持导入、导出和长期记忆基础能力
- 模型之外的运行参数可在“系统配置页”中直接配置

浏览器打开首页后，点击“模型配置”即可进入。

系统配置页当前支持：

- `max_tool_rounds`
- `command_timeout_seconds`
- `max_output_chars`
- `append_board_info`
- `default_model_level`
- `gateway.host` / `gateway.port` / `gateway.auth_token` / `gateway.session_id`
- 调试日志相关开关

说明：`web_title` 使用代码内默认值 `Autoexecra Embedded Gateway`，不再要求写入 `config.json`。

### 常用参数

```bash
# 仅上传源码，不安装
python3 deploy.py --host 192.168.0.11 --user root --clean --skip-install --skip-test

# 上传后安装，但不跑烟雾测试
python3 deploy.py --host 192.168.0.11 --user root --clean --skip-test

# 覆盖远端持久化配置文件
python3 deploy.py --host 192.168.0.11 --user root --clean --refresh-config

# 自定义端口和目录
python3 deploy.py --host 192.168.0.11 --user root --port 22 --remote-dir /opt/autoexecra --install-dir /opt/autoexecra --config-dir /etc/autoexecra

# 额外排除目录
python3 deploy.py --host 192.168.0.11 --user root --clean --exclude-dir .idea --exclude-dir dist
```

## `install.sh` 的行为

远端 `install.sh` 在源码目录内执行，负责：

- 检查并安装 `python3` / `pip`
- 安装 `requirements.txt`
- 准备 `/etc/autoexecra/config.json`
- 生成 `/opt/autoexecra/deploy/autoexecra.env`
- 生成并启用 `autoexecra-gateway.service`
- 启动服务并执行本机自检

### 配置文件规则

远端安装时按以下规则处理配置：

1. 如果远端已存在 `/etc/autoexecra/config.json`，默认保留
2. 如果本地工程里有 `config.json`，首次部署时会用它初始化远端配置
3. 如果没有本地 `config.json`，则用 `config.example.json` 生成远端配置
4. 只有在使用 `--refresh-config` 时，才会强制覆盖远端现有配置

这意味着：

- API Key 可以稳定保存在配置文件中
- 部署命令不需要携带密钥
- 再次发布代码时不会误覆盖远端生产配置

## 本地开发

安装运行依赖：

```bash
python3 -m pip install -r requirements.txt
```

启动网关：

```bash
python3 -m autoexecra --config config.json --model-level 1 gateway --host 0.0.0.0 --port 8080
```

浏览器访问：

```text
http://<设备IP>:8080/
```

## 常用命令

```bash
# 离线健康检查
python3 -m autoexecra --config config.json doctor --skip-llm

# 联网健康检查
python3 -m autoexecra --config config.json --model-level 1 doctor

# 单轮提问
python3 -m autoexecra --config config.json --model-level 1 oneshot --prompt "总结当前板卡状态"

# 交互式对话
python3 -m autoexecra --config config.json --model-level 1 chat

# 查看会话
python3 -m autoexecra --config config.json sessions list

# 调试工具
python3 -m autoexecra --config config.json tool get_system_status
```

## 文档索引

- `docs/部署说明.md`：部署脚本、安装脚本、目录布局、服务托管和故障排查
- `docs/使用说明.md`：配置、CLI、HTTP API、会话与运行方式
- `docs/设计文档.md`：模块、数据流、部署设计与架构说明
- `docs/测试报告.md`：本地测试与 `192.168.0.11` 的实际部署结果

