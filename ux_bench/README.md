# UX benchmark runtime

`ux_bench` 提供当前 JourneyBench 使用的协议、媒体校验、打包和离线评分模块。网关报告由 `gateway_bench` 构建。

```bash
python3.11 -B -m gateway_bench build
python3.11 -B -m gateway_bench verify
```

该包不再维护旧报告重建命令。
