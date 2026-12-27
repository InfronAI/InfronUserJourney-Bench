# JourneyBench

面向 AI 网关和 API 聚合平台的用户旅程评测。按 14 类用户问题组织 153 个测试用例。在仓库根目录使用 Python 3.11 或更高版本运行 `python3 -B -m gateway_bench catalog --task A01`，即可查看第一个用例。项目采用 [MIT 许可证](LICENSE)。

公开仓库包含源码、测试、基准配置和模型目录。下文的历史结果、录像和本机账号配置保存在原测试环境中。复核历史结果及运行完整测试套件需要相应的 `studies/` 实测数据。报告入口需要先在本机生成 `work/live_infron/report/index.html`。

生成报告后，双击 [打开测试报告.html](打开测试报告.html) 可离线浏览，或运行 `python3.11 -B serve_report.py` 后访问 [本地报告](http://127.0.0.1:8788/)。

## 测试用例与记录

[场景分类](http://127.0.0.1:8788/#scenes) 和 [角色分类](http://127.0.0.1:8788/#scenes/roles) 提供两种查看方式。153 个用户问题覆盖 14 类场景、54 个角色。切换分类保留行业和模型筛选。使用旁边的下拉框可以切换到 Dashboard、产品与 API、网关报错或文档一致性。每个问题有角色、场景、七步流程、三条验收条件和相应的操作边界。

可按行业、功能、模型能力和具体型号交叉筛选。[漫画漫剧](http://127.0.0.1:8788/#scenes/industry/comics)、[软件开发](http://127.0.0.1:8788/#scenes/industry/coding) 和 [科研](http://127.0.0.1:8788/#scenes/industry/research) 各有五项专属用例，逐环节列出候选型号、最低数量和验收标准。搜索框也支持完整模型 ID。

场景手册中的「模型需求」按用例、任务环节和候选型号逐行列出。「模型目录核对」记录公开目录中的收录情况和核对时间。收录不能证明模型可调用或已通过验收。历史账单、路由等回执核对使用原请求的实际型号。回放或不涉及模型的用例会明确说明。

用例与型号的对应关系维护在 `gateway_bench/model_requirements.json`。更新候选清单后，将 [Infron 模型目录](https://infron.ai/models) 保存为本地 HTML，运行 `python3.11 -B -m gateway_bench.model_plans 文件路径` 更新目录快照，再重新打包。

[合规、条款与数据安全](http://127.0.0.1:8788/#focus/compliance) 的 12 个问题逐项链接官网、Terms、Privacy、ZDR 与日志文档。验收时分别核对条款版本、适用主体、配置和实际履行证据。尚未完成验收的题目不会自动产生测试记录。

[测试记录](http://127.0.0.1:8788/#records/faq) 只收录有录像、逐条实测值、证据与建议的结果。三条全部符合记为「没问题」。任一条有明确偏差且其他条件也都已查完，记为「有问题」。可以[只看有问题的记录](http://127.0.0.1:8788/#records/faq/issues)。没有结论的用例仍保留在场景目录。录像、日志回查和本地故障回放的对象与时间分别标注。

问题详情先列出场景、角色、约束和操作流程，再展示录像与实际结果。选择右侧步骤可以跳转到对应片段。多段录像可切换查看。单项复测只有通过验收和媒体校验后才能替换本机记录。G03、B01、B02、M09 和 ZDR11 的计费步骤需要处于有效期内、已核对归属的团队临时密钥。预设变更与团队管理在专用测试环境中执行。缺少条件时保留已有结果，未完成的项目不进入测试记录。

R01 至 R12 和 T04 的目标是测试本地策略。打开[熔断与恢复](http://127.0.0.1:8788/#task/R10/check)等对应场景，可查看执行轨迹并重新回放。回放只用本地样本，单独计数。

[请求与账单](http://127.0.0.1:8788/#records/requests) 默认展示团队的 37 笔用量。点击用例编号可查看验收依据和对应日志录像。文本接入对照单独展示。跨题引用同一笔请求时按摘要去重。文档专用的[操作指南](http://127.0.0.1:8788/#scenes/dashboard)、[网关报错](http://127.0.0.1:8788/#scenes/errors) 和[文档一致性](http://127.0.0.1:8788/#scenes/consistency) 里可以查原文和操作证据。

[黑盒验收](http://127.0.0.1:8788/#records/blackbox) 收录 19 项历史回执复核、9 项官网查证。每项列出可见事实、未满足条件与复查方法。证据不足时判定该项未通过，不能推断产品内部实际发生了什么。官网审查共用一段按时间定位的录像。

[逐项复查表](export/Infron-review.xlsx) 和 [复查数据](export/Infron-review.json) 另列可自行推进的 11 项、需要特定触发条件的 17 项及新增的 12 项合规检查。

## 导出

- [完整验收表](export/Infron-results.xlsx) 与 [详细 JSON](export/Infron-results.json) 对应发布时同一组结果。`records.json` 提供精简行数据。
- [场景手册](export/JourneyBench-catalog.xlsx) 和 [用例 JSON](export/questions.json) 保留全部用例。结论空白的行不计入完成数。
- [离线包](export/JourneyBench-catalog.zip) 含媒体和步骤，解压后打开 `index.html`。本机接入设置与本机新复测不写入离线包。

## 运行与验证

构建使用 Python 3.11 和 Node.js。在 macOS 上可双击 [启动本地报告.command](启动本地报告.command)。[评测协议](PROTOCOL.md) 和 [工程说明](gateway_bench/README.md) 介绍材料、复核和本地实验。

如果启用了代理，先确认 `127.0.0.1` 可以直连。用 `curl --noproxy '*' -I http://127.0.0.1:8788/` 可单独检查本机服务。上述命令不会修改系统代理设置。

```bash
python3.11 -B -m gateway_bench verify
python3.11 -B -m gateway_bench catalog --find 429
python3.11 -B -m gateway_bench catalog --task A01
python3.11 -B -m gateway_bench drill
python3.11 -B -m gateway_bench build
python3.11 -B -m unittest discover -s tests -p 'test*.py' -v
```

如需生成工作簿和完整离线包，在项目虚拟环境中执行以下命令，产物写入 `export/`。只需在线浏览时运行上面的 `build` 即可。

```bash
python3.11 -m pip install '.[catalog]'
python3.11 -B -m gateway_bench package-catalog
python3.11 -B -m tests.gateway_catalog_delivery
```

本地服务可以直接指向 `work/live_infron/report`。报告只包含脱敏后的任务、截图、录像、判定和方法数据，不包含账号、验证码、密钥、SMTP 配置或真实请求正文。

## 本机接入配置

Infron 计费前先核对指定测试身份、团队和本机钥匙串中仍有效的专用密钥。只有邮箱或个人余额，无法确认密钥的团队归属。密钥撤销后，自动付费测试会在调用前停止。后续联调按 [项目账号约定](AGENTS.md) 在 `Infron_R&D Team` 新建当轮专用 API Key 与 Management Key。前者用于模型，后者只查本轮管理数据。两把密钥分开保管，用后撤销。使用同一批次的 `session_id` 关联请求和 [管理查询](https://infron.ai/docs/billing-apis/analytics-api/query-analytics-data)。`api_key` 筛选未接受显示名或费用页编号，不能用密钥明文作筛选值。

启动服务后打开 [服务商](http://127.0.0.1:8788/#connect)。选择服务商，填写 HTTPS Endpoint 和 API Key。点击「保存并测试」或「重新测试」后，本机服务先查询模型列表，优先选择免费文本模型。初次调用失败后最多再换 6 个模型，收到有效文本即停。最多发起 7 次调用，可能计费。余额不足时只尝试剩余免费模型。页面分开显示接口与模型结果。

在 [邮箱](http://127.0.0.1:8788/#connect/mail) 选择主账号、测试账号或成员账号。输入地址、SMTP 服务器、端口和应用密码。每次测试只向该地址发一封测试信。Gmail 用应用密码通过 IMAP 只读核对本次测试信，其他邮箱通过本机「邮件」核对。未确认送达时页面保留待确认状态。

端点、角色、测试状态与凭据引用保存在本机 `work/private-access/` 和 `work/private-mail/`。API Key 和应用密码写入 macOS 钥匙串。打开页面不会触发测试。使用离线文件时可浏览报告，修改配置须打开本机服务。

## 真实环境边界

真实站点验证默认只读。登录后的页面只查看工作区、模型、文档、活动、账单和权限信息。模型调用仅在指定计费团队使用本轮密钥。团队管理、成员、预算和支付设置测试使用独立临时团队。任务开始前固定模型、预算、输入和停止条件。

后续测试按 `work/private-mail/defaults.json` 选择主账号、测试账号及成员账号。角色与注册邮件的处理方式见 [项目账号约定](AGENTS.md)。运行 `work/private-mail/configure.command roles` 可检查本机角色映射和凭据是否已存。

本机维护说明位于 `work/private-mail/README.md`。邮箱参数只保存在本机，登录口令和应用专用密码分开存放在 macOS 钥匙串。这个目录由 Git 忽略，不随交付包分发。
