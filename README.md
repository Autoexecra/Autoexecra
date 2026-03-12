# autoexecra

`autoexecra` 是一个面向嵌入式 Linux 的运维 Agent 网关。它把「多模型调用」「工具执行」「会话持久化」「网页控制台」「远程部署」收敛在一个纯 Python 工程里，目标不是堆功能，而是提供一套可以直接落到板卡、工控机、边缘盒子上的可交付方案。

## 当前仓库最值得关注的特点

### 1. 嵌入式优先，而不是云端优先

项目默认假设运行环境是资源受限、维护窗口有限、希望减少外部依赖的 Linux 设备，因此核心设计非常克制：

- 单进程 Flask Gateway
- 不依赖数据库
- 不依赖 Node.js 前端构建链
- 配置、会话、长期记忆全部落盘到文件系统
- 支持 `systemd` 托管、离线自检和远程回归验证

这让它特别适合部署在边缘节点、板卡、测试设备和现场运维环境中。

### 2. 多模型路由不是“配置展示”，而是可实际切换的运行能力

仓库内置完整的模型路由机制：

- 支持 `manual` 手动模式，固定使用指定模型级别
- 支持 `auto` 自动模式，按候选顺序依次尝试
- 单个模型失败时自动切换到后备模型
- Web UI 可直接配置 `provider`、`base_url`、`model`、`api_key`、`thinking`、温度、最大 token
- 可对单个模型做在线连通性测试

这不是静态配置页，而是把“模型编排”真正做成了运行时能力。

### 3. 会话不仅保存聊天记录，还带长期记忆压缩

`autoexecra` 的会话系统不是简单追加消息，而是把长会话拆成两层：

- 最近消息保留原文，保证连续追问体验
- 更早消息自动压缩为检查点摘要，写入 `memory`

这样既能保留上下文，又避免会话越来越长后拖垮推理成本。长期记忆结构和消息记录一起保存在单个 JSON 文件内，便于备份、审计和迁移。

### 4. Web 控制台支持“前端轻量化 + 状态持久化”

Web UI 是当前仓库的一个亮点：

- 内置聊天页、模型配置页、系统配置页
- 提供 20 种主题风格
- 浏览器本地持久化主题、草稿、当前会话、模型编辑状态
- 服务端持久化正式模型配置与系统配置
- 聊天页通过后台任务轮询展示执行过程，而不是傻等最终结果
- 支持会话重命名、删除、导入、导出

也就是说，这个界面不是“演示页”，而是一个可直接用于现场运维的轻量控制台。

### 5. 部署闭环完整，适合交付

仓库已经具备两条可直接使用的部署路径：

1. 源码部署：`deploy.py` 上传源码，远端 `install.sh` 安装并启动
2. RPM 部署：`scripts/build_rpm.sh` 打包，`deploy.py --deployment-mode rpm` 上传并安装 RPM

两条路径都会统一落到：

- 安装目录：`/opt/autoexecra`
- 配置目录：`/etc/autoexecra`
- 服务名：`autoexecra-gateway.service`

并且部署后会自动执行健康检查、服务状态检查与 HTTP 烟雾验证。

## 功能总览

- 嵌入式 Linux Gateway
- CLI、HTTP API、Web UI 三种入口
- 多模型手动/自动路由
- Tool Calling 与本地命令执行
- 板卡运行信息自动注入提示词
- webhook 接入与自动回复
- 会话长期记忆压缩
- 会话 JSON 导入/导出
- 系统运行参数可视化管理
- `doctor` 健康检查
- 源码部署与 RPM 部署

## 适用场景

- 板卡调试与现场运维
- 嵌入式 Linux 设备巡检
- 局域网内部署的轻量 AI 助手
- 需要保留操作痕迹和会话上下文的测试环境
- 希望用最少依赖实现“可对话 + 可执行 + 可部署”的边缘系统

## 快速开始

### 1. 准备配置

```bash
cp config.example.json config.json
```

至少填写一个模型级别，例如：

- `ai.level1.provider`
- `ai.level1.base_url`
- `ai.level1.model`
- `ai.level1.api_key`
- `ai.level1.temperature`
- `ai.level1.max_tokens`

说明：部署命令不会通过命令行传入 API Key，密钥应保存在 `config.json` 或远端 `/etc/autoexecra/config.json`。

### 2. 本地运行

```bash
python3 -m pip install -r requirements.txt
python3 -m autoexecra --config config.json --model-level 1 gateway --host 0.0.0.0 --port 8080
```

启动后可访问：

```text
http://<设备IP>:8080/
```

### 3. 常用命令

```bash
# 离线健康检查
python3 -m autoexecra --config config.json doctor --skip-llm

# 联网健康检查
python3 -m autoexecra --config config.json --model-level 1 doctor

# 单轮问答
python3 -m autoexecra --config config.json --model-level 1 oneshot --prompt "总结当前板卡状态"

# 交互式问答
python3 -m autoexecra --config config.json --model-level 1 chat

# 会话列表
python3 -m autoexecra --config config.json sessions list

# 工具调试
python3 -m autoexecra --config config.json tool get_system_status
```

## 部署方式

### 源码部署

安装部署依赖：

```bash
python3 -m pip install -r requirements-ops.txt
```

一条命令部署：

```bash
python3 deploy.py --host 192.168.0.11 --user root --clean
```

默认动作包括：

- 上传源码
- 远端执行安装脚本
- 生成环境文件与 `systemd` 服务
- 启动服务
- 执行 `doctor --skip-llm`
- 检查 `/healthz` 与 `/api/status`

### RPM 打包与部署

仓库已提供 [scripts/build_rpm.sh](scripts/build_rpm.sh)。默认目录如下：

- 源码目录：`/var/lib/autoexecra/autoexecra-main`
- RPM 输出目录：`/var/lib/autoexecra/rpms`
- 安装目录：`/opt/autoexecra`
- 配置目录：`/etc/autoexecra`

示例：

```bash
sh scripts/build_rpm.sh
python3 deploy.py --host 192.168.0.11 --user root --deployment-mode rpm --clean
```

## Web UI 亮点

- 聊天页展示后台任务执行过程
- 会话列表可查看消息数与记忆数
- 支持会话导出为 JSON 包，再导入到另一台设备
- 模型配置页支持自动切换顺序与单模型测试
- 系统配置页可在线维护超时、轮次、输出长度、鉴权等参数
- 所有页面共享主题选择，并记忆用户偏好

## 目录说明

- [autoexecra](autoexecra)：核心运行代码
- [autoexecra/webui_static](autoexecra/webui_static)：内置前端资源
- [deploy.py](deploy.py)：远程发布入口
- [install.sh](install.sh)：远端安装与服务托管脚本
- [scripts/build_rpm.sh](scripts/build_rpm.sh)：RPM 打包脚本
- [tests](tests)：单元测试与部署相关测试
- [docs](docs)：说明文档与测试报告

## 文档索引

- [docs/设计文档.md](docs/设计文档.md)：架构、模块边界、核心数据流和设计亮点
- [docs/使用说明.md](docs/使用说明.md)：配置、CLI、HTTP API、Web UI 与会话管理
- [docs/部署说明.md](docs/部署说明.md)：源码部署、RPM 部署、安装脚本和服务托管
- [docs/测试报告.md](docs/测试报告.md)：当前测试结论与实际验证结果

## License

本项目采用 Apache-2.0 开源协议，完整文本见 [LICENSE](LICENSE)。

