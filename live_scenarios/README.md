# Infron 公开站点评测 1.1

本模块只含 Infron 的历史公开站批次。在 [JourneyBench](../ux_bench/README.md) 中可查看 [批次记录](http://127.0.0.1:8788/batches.html) 和 [跨产品的任务实录](http://127.0.0.1:8788/#compare)。如需启动完整入口，在项目根目录运行 `python3.11 -B -m ux_bench serve --port 8788`。下方示例将单独的历史服务放在另一端口。

该模块覆盖 7 个产品模块、20 个场景、99 条断言和 17 项 UX 检查。运行要求 Python 3.11 以上。使用本机浏览器时需要可运行的 ego-browser、FFmpeg（带 libx264）及 ffprobe。离线测试中的 JS 样例需要 Node.js。

## 运行

```sh
python3.11 -m live_scenarios validate
python3.11 -m live_scenarios list --scenarios all
python3.11 -m live_scenarios prompt --scenarios L09,L10,L14,L16,L20
python3.11 -m live_scenarios run --scenarios L09,L10,L14,L16,L20 --db work/live_infron/live_results.sqlite
python3.11 -m live_scenarios summary
python3.11 -m live_scenarios report
python3.11 -m live_scenarios serve --port 8789
```

安装 wheel 后还可直接运行 `infron-live validate`。默认数据库位于 `work/live_infron/live_results.sqlite`，报告位于 `work/live_infron/report/index.html`。`run --scenarios all` 会触发真实公开页面操作。指定 `--space` 时仅使用专门为本次巡检创建的任务空间，其中的 p1 会被导航。L09 真实点击复制按钮，会将模型 ID 写入剪贴板。L13–L15 操作访客偏好，不发送推理请求。

## 登录与采集边界

独立注册和充值在公共场景之外处理。录屏前用公开市场的可见登录链接确认访客状态，无法确认时终止该批。录制期间检查站点来源、敏感页面、登录表单与验证提示。检测到上述边界时舍弃该场附件，剩余场景标记为阻塞。不要把账号登录、支付、API 密钥或验证码放进提交文件。防护基于可见页面和导航信号，使用没有私人资料的专用访客环境，导出前仍应复核视频内容。

每场从空白标签页开始连续录制，包含导航、动作、页面响应和结束画面。L20 在启动录像前切换视口，最后读完抽屉状态、关闭并录完画面再恢复。原始帧短暂保存在独立临时目录，按时间戳编码为 24 fps 无声 H.264 MP4。检查帧流、首尾锚点、超过 2.5 秒的缺口、步骤时钟和解码结果。录像、截图、输出和步骤摘要随单场结果写入 SQLite。下载整个报告目录可离线查看步骤、画面、CSV 和 JSON。

## 评分口径

- `status` 表示按题目规则判定的答案结果。`BLOCKED` 单列，答案通过率以有效场次为分母。无有效场次时显示空值。缺失时钟不补造。
- `evidence.verified` 需要本地录制、截图和时间轴验证。`verified_pass` 还要求答案通过并按顺序出现关键动作。报告以全部有效场次为分母。摘要用于检查附件与记录的一致性，无法证明模型身份或抵御整库替换。
- L10 按当次观测的行序、提供方名称、折扣和有效价格判分。当次采集和转录共用页面来源，尚无独立计费回执。外部提交的 L10 仅校验格式和字段关系，`pricing_checked` 为假。`pricing_snapshot` 不能由外部提交自证。
- UX 信号分别记录未测、无命中、类型无效、缺少证据、有证据的线索。仅布尔真且有具体记录的信号计入待复核线索。用户影响尚需独立验证。
- 历史 1.0 的任务说明、结果和时间原值保留。原批次缺少完整录像，不计入已验证操作。按题库摘要匹配重合场景，只对比字段原值。

## 外部 Agent

```sh
python3.11 -m live_scenarios grade-agent --input work/agent/answers.json --model my-web-agent
```

文件为对象数组。每项含 `scenario_id` 与 `output`。补充实际的 `started_utc`、`ended_utc`（带时区的 ISO 8601）、`elapsed_ms` 和 `steps`。步骤中 `seq` 从 1 开始，`ms` 为相对开始的累计毫秒，另有 `action`、`url` 和 `detail`。`screenshot_path` 和 `video_path` 以提交文件目录为根，分别指向 JPEG 与单路无声 H.264 MP4。可选 `ux_signals` 和 `ux_evidence` 使用对应探针字段名。全程录像应来自真实操作，禁止事后按步骤拼接。外部附件仅供人工复核，提交者声明的身份、隔离环境与录像不能自行升级为可信采集。

## 离线复核

```sh
python3.11 -B -m unittest discover -s tests -v
node tests/probe_pairs.mjs .
```

后者只运行合成的页面状态和交互对象。测试用视频由 FFmpeg 测试图生成，在临时目录中验证编码、校验和导出，不作为真实站点交互证据。
