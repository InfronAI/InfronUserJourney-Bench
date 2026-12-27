# JourneyBench 0.9 · 可复用任务包

包里有一套面向模型服务网站的公共题面、两个产品的入口配置、两份 D2 实录和 Python 复核工具。解压到新目录后，在该目录使用 Python 3.11 或以上版本，无需安装依赖、登录产品或设置密钥。

## 先看一个能复算的例子

D2 要求开发者为离线任务找出 Flex 档位的 Python 和 TypeScript 示例。打开 `infron/records/D2.mp4` 与 `openrouter/records/D2.mp4`。步骤和判据位于同目录上一级的 `example-D2.json`。每个 `judgments` 项都指出所依据的步骤序号。

```sh
python3 -B -m ux_bench validate infron/benchmark.json
python3 -B -m ux_bench score infron/benchmark.json infron/example-D2.json
python3 -B -m ux_bench score openrouter/benchmark.json openrouter/example-D2.json
python3 -B -m ux_bench compare infron/benchmark.json infron/example-D2.json openrouter/benchmark.json openrouter/example-D2.json
```

两边各有一项可比，D2 均完成。这里的输入仅含 D2，其余题目没有随包提供录像，不能用来计算整站完成率。工具会重新校验附件哈希和条件引用，再按审阅者记录的判断计算结果。它无法代替观看录像、理解动作和判断证据是否充分。

## 把同一套任务交给新产品

1. 先看 `suite.json`。9 个场景、12 个模拟角色和 42 个任务共享同一套编号。每个任务有角色、阶段、设备、目标、必要的前序任务和逐项验收条件。公共题面移除了旧页面路径、上次观察和答案。两个历史产品的配置保留了各自入口，部分回访题有当时的前情。需要独立盲测时从公共题面开始。
2. 在 `entries.example.json` 的副本中为新产品填入口。键为任务 ID，值只允许 `path` 和 `via`。未映射的任务从首页开始。保留角色和判据。缺少同等型号或必要权限的任务要单独记下。
3. 使用下面的命令附加新产品和入口。示例域名仅用于生成本地配置。`--out` 只创建新文件，重复执行时请换文件名。

```sh
python3 -B -m ux_bench bind suite.json --product Demo --origin https://example.org --entries entries.example.json --out demo.json
python3 -B -m ux_bench prepare demo.json D2 --out demo-D2.json
```

4. 依照 `demo.json` 的题面完成真实交互，保留实际录像、截图或步骤日志。在 `demo-D2.json` 填写本次运行。不要把用于示例的影片当作新产品的证据。完成后运行 `python3 -B -m ux_bench score demo.json demo-D2.json`。

## 怎样记录一次操作

| 字段 | 应填写的内容 |
| --- | --- |
| `id`、`session_id` | 唯一运行编号、同一评测会话的批次编号。跨会话不沿用旧编号 |
| `operator` | `human`、`ai` 或 `script`，AI 操作必须填 Agent、模型和标识来源 |
| `agent`、`model` | 操作网站的工具和推理模型。不要填网站上正在挑选的业务模型 |
| `agent_version`、`model_version`、`version_source` | 已确认的版本和来源。未知版本保留 `null` |
| `started`、`duration_ms`、`environment` | 带时区的实际开始时间、持续毫秒数、浏览器与视口等受控条件 |
| `steps` | 从 1 开始的序号、相对毫秒、动作、预期、实际反馈及附件编号 |
| `attachments` | 唯一编号、相对路径和 SHA-256。相对路径从该次 JSON 所在目录开始，不得引用目录外文件 |
| `judgments` | 逐条记录 `criterion`、`met` 与 `step`。已判断的条件必须指向本次步骤。无法判断的条件同时填两个 `null` |
| `blocked_reason`、`detour_reason` | 前提受限或完成时绕路的实际原因。两者不能并存 |
| `comparison_exclusion` | 单站可以评分但跨站条件不一致时，写明差异。可比时留空 |

所有条件满足才算完成。关键条件明确失败，或全部条件明确不满足，判未完成。部分满足或仍有未核实条件时判部分完成。阻塞单列。无录像、无操作的任务不会当作执行过的样本写进随包的复算数据。

## 只改变一个变量

`compare` 默认比较产品。`--axis agent` 在相同产品与模型下比较 Agent，`--axis model` 在相同产品与 Agent 下比较模型。需要同一题面、同一环境描述和每组每题一条记录。多轮先分组。`score` 可同时接受多个单条 JSON 和 `ux-attempts-1` 运行集，按产品、执行者类型、Agent、模型及其版本分组。

这批资料来自同一 Codex 会话，环境仅标明 GPT-6 系列。两站分别编写了操作脚本，录制时已了解页面。结果适合核查产品路径，不适合给模型能力排名。`--strict` 要求固定维度有确切版本，应用到本例应拒绝比较。非严格模式只在缺少的固定版本字段同为未知且批次相同时接受，并在 `unverified_fixed_versions` 中列出限制。

运行材料只保留脱敏后的记录。登录、验证码、邀请链接、密钥和支付信息都不进入公开附件。影片含阅读和页面等待，不用总时长给产品排名。
