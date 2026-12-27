# JourneyBench 工程说明

[使用说明](OFFLINE.md) · [评测协议](../PROTOCOL.md)

## 数据与验证

- `build.py` 校验原始材料。`experiment_media.py` 按题号、对象和录像开始时间选取最近一条有明确建议的有效录像，只打包这条记录使用的媒体和日志。
- `questions.json` 维护用户问题及分类。`question_bank.py` 关联原有角色、任务和执行计划，读取 `realtime_zdr.json` 与 `additional_questions.json` 中没有历史结果的新用例。调整验收条件时将新判据放进对应的问题定义，保留录制时的题号和判定依据。
- `faq_run.py` 校验 `studies/gateway-infron/faq/` 的逐题核验数据、目录摘要、回执关联、费用与参数对照。发布时复制同名 JSON 和工作簿。`faq_run.js` 在测试记录和问题详情显示核验范围与后续事项。登录态录像保留录制时的归属。
- `records.js` 按问题分类、测试项和实验组织对象。`records-export.mjs` 使用同一序列化函数生成 `gw/records.json`。Compare、场景手册及下载包使用相同记录。
- `catalog.json` 保留实测时的任务目录和摘要。`gw/questions.json` 是现行问题目录。工作簿首表是用户问题，功能核验和录制信息仍按原口径单列。
- `intentions.json` 按题号定义问题。`exploration.py` 加入场景追问并生成 `gw/missions.json`。构建时核对 `studies/gateway-infron/explorations/` 中每题的原速单段录像、时长、去重路径、有效点击、回访、步骤、原帧和建议，写入对应 `records.json` 记录的 `media.exploration`。缺少走查的题保留为待录制。探索步数不并入功能核验。
- `flows.py` 按场景设置后台路径和核验字段，`journeys.py` 将每题操作、对照、复测和量化目标展开为 17 个动作。扩展检查单列在 `feature_paths.json`。
- `studies/gateway-infron/dashboard/` 保存前次功能核验的脱敏录像、原帧和逐项审核结果。`results/` 保存核验与计费工作簿、对应 JSON 和文件摘要。构建会比对任务定义、记录、计费和录像，缺失的证据不能由旧批次补入。
- `trace_audit.py` 检查逐笔费用和对账时间窗。共享账户余额差额单列。`branch_checks.py` 复算回执中的计时和用量，按本地样本检查容量与上下文边界。`fault_check.py` 只对隔离样本注入故障。以上检查不发起外部调用。
- `serve_report.py` 仅在本机报告上提供 `/_local/settings`。`local_settings.py` 管理角色与服务商配置，`local_vault.py` 通过 macOS 钥匙串保存密钥。浏览器只访问同源服务。
- `connection_tests.py` 识别模型服务基础路径、Chat Completions、Responses 或 Messages 地址。接口检查通过后优先选择免费文本模型，免费标识模型输出上限为 128 个 token，其他模型为 16 个 token。初次失败后最多换 6 个不同模型，成功或候选耗尽即停止。收到余额不足响应后只尝试标明免费的模型。SMTP 使用端口 465 的 TLS 或 587 的 STARTTLS。Gmail 通过加密 IMAP 只读匹配自测主题、发件人和收件人，其他服务使用本机「邮件」。
- `work/private-evidence/` 保留校验来源所需的清单与原始回执。该目录、私有配置和本地开发工具不进入报告或离线包。

## 构建和检查

依赖 Python 3.11 与 Node.js。工作簿额外需要项目的 `catalog` 依赖。对外发布使用 `package`，同时生成网页、表格和离线包。

```bash
python3.11 -B -m gateway_bench verify
python3.11 -B -m gateway_bench catalog --task F09
python3.11 -B -m gateway_bench build
python3.11 -B -m unittest discover -s tests -p 'test*.py'
python3.11 -m pip install '.[catalog]'
python3.11 -B -m gateway_bench package
python3.11 -B -m tests.gateway_catalog_delivery
node tests/gateway_render_checks.mjs
```

启动本机服务后用 `python3.11 -B -m tests.gateway_published` 核对入口、公开材料和录像分段读取。`python3.11 -B -m tests.gateway_media` 使用 FFmpeg 与 Pillow 核对录像和原帧。

DOM 检查用本地 jsdom 执行，无需真实账号。运行 `node tests/gateway_dom_checks.mjs work/dom-lib`。配置的自动化测试只使用隔离目录、模拟凭据和模拟回复。

## 独立复跑本地实验

`lab-observations.json` 保留各程序、依赖版本、请求计数、观察和脚本摘要。重复实验输出到临时目录，不覆盖已归档的记录。本地命令用模拟回复，不能证明任意平台支持相同功能。进行离线试验前先准备依赖，准备完成后可断开外网。

下列命令在项目根目录执行，示例适用于本次使用的 macOS。使用独立虚拟环境、空工作目录和回环地址。运行外部客户端前请关闭不需要的临时代理和外部观测插件。示例中的沙盒限制只针对当前进程。

```bash
root="$PWD"
lab="$(mktemp -d)"
mkdir "$lab/work"
python3.11 -m venv "$lab/py"
"$lab/py/bin/python" -m pip install '.[lab]'
fixture_only='(version 1)(allow default)(deny network-outbound)(allow network-outbound (remote ip "localhost:*") (remote unix-socket))'
run_journeybench_fixture() (
  cd "$lab/work" || exit 1
  env -i PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" LANG=en_US.UTF-8 \
    HOME="$lab/work" TMPDIR="$lab/work" XDG_CONFIG_HOME="$lab/work/config" \
    OPENAI_AGENTS_DISABLE_TRACING=1 LANGSMITH_TRACING=false \
    TIKTOKEN_CACHE_DIR="$lab/tokens" /usr/bin/sandbox-exec -p "$fixture_only" "$@"
)
run_journeybench_fixture "$lab/py/bin/python" -IB "$root/gateway_bench/adapter_probe.py"
run_journeybench_fixture "$lab/py/bin/python" -IB "$root/gateway_bench/model_drills.py"
```

Codex CLI 和 Claude Code 走各自的 Responses 和 Messages 协议。第一条命令验证工具往返，第二条注入 400、401、403、429 并记录重试间隔。故障注入中，退出码 2 表示至少一组达到 40 秒时间上限，须结合 JSON 中的时间线判断。第三方 CLI 探针使用受限的临时项目。每次执行只在临时目录内读取或修改合成材料。

```bash
python3.11 -B -m gateway_bench.client_probe
python3.11 -B -m gateway_bench.client_probe --errors
npm install --prefix "$lab/cli" --no-save --ignore-scripts --no-fund --no-audit \
  opencode-darwin-arm64@1.19.6 @cline/cli-darwin-arm64@3.0.77
python3.11 -m venv "$lab/aider"
"$lab/aider/bin/python" -m pip install aider-chat==0.86.2
python3.11 -B -m gateway_bench.command_probe aider --exe "$lab/aider/bin/aider"
python3.11 -B -m gateway_bench.command_probe opencode --exe "$lab/cli/node_modules/opencode-darwin-arm64/bin/opencode"
python3.11 -B -m gateway_bench.cline_probe --exe "$lab/cli/node_modules/@cline/cli-darwin-arm64/bin/cline"
```

四个客户端对照三站的接入配置共 12 组。以下命令沿用前两段的目录和依赖，另需本机已有的 Codex CLI 和 Claude Code。检查器只能连回环地址，使用独立临时项目和固定回复。每次核对路径前缀、模型标识、模拟认证和返回值。真实价格、模型权限和站点行为单独核验。

```bash
python3.11 -B -m gateway_bench.connection_probe \
  --opencode "$lab/cli/node_modules/opencode-darwin-arm64/bin/opencode" \
  --python "$lab/py/bin/python"
python3.11 -B -m gateway_bench.route_recovery \
  --opencode "$lab/cli/node_modules/opencode-darwin-arm64/bin/opencode" \
  --python "$lab/py/bin/python"
python3.11 -B -m unittest tests.test_gateway_connections
```

[404 纠错对照](http://127.0.0.1:8788/#records/all/F03/path)在本机为每个客户端准备短错误、含修复信息的错误与修改地址后的确认。Claude Code 有一组附加的模型名对照。模拟服务会拒绝不符合预设的路径、模型或测试凭据。只记录请求数、相对时间、退出状态和关键文字是否匹配。五项提示匹配结果用于定位信息丢失的层级，报错友好性仍须结合任务与证据独立评定。

接入配置的原始依据可在每个客户端面板直接打开，包含 [Infron](https://infron.ai/docs/frameworks-and-integrations/openai-codex-cli)、[OpenRouter](https://openrouter.ai/docs/cookbook/coding-agents/codex-cli)、[Requesty](https://docs.requesty.ai/integrations/openai-codex) 的 Codex 说明与 [Codex 配置字段](https://learn.chatgpt.com/docs/config-file/config-reference)。Claude Code 的地址按 [Infron](https://infron.ai/docs/frameworks-and-integrations/claude-code-integration-guide)、[OpenRouter](https://openrouter.ai/docs/cookbook/coding-agents/claude-code-integration)、[Requesty](https://docs.requesty.ai/integrations/claude-code) 的客户端说明分列。

Continue 适配器导入时可能读取当前目录的环境文件，须使用上面的独立空目录。n8n 只验证节点出错信息与恢复所需的上下文。Dify 插件需要独立解释器，安装后先预取分词表，再用模拟向量和文本检查检索链。

```bash
npm install --prefix "$lab/adapter" --no-save --ignore-scripts --no-fund --no-audit \
  @continuedev/openai-adapters@1.37.0 @continuedev/config-yaml@1.42.0 typescript@5.9.3 yaml@2.9.1
npm install --prefix "$lab/nodes" --no-save --ignore-scripts --no-fund --no-audit n8n-workflow@3.6.2
run_journeybench_fixture "$(command -v node)" "$root/gateway_bench/integration_probe.mjs" "$lab/adapter" "$lab/nodes"
python3.11 -m venv "$lab/dify"
"$lab/dify/bin/python" -m pip install dify-plugin==0.7.4 greenlet==3.2.4 gevent==25.5.1 tiktoken==0.8.0
TIKTOKEN_CACHE_DIR="$lab/tokens" "$lab/dify/bin/python" -IB -c 'import tiktoken; tiktoken.encoding_for_model("gpt2")'
run_journeybench_fixture "$lab/dify/bin/python" -IB "$root/gateway_bench/dify_probe.py"
```
