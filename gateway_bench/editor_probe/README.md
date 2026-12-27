# 复核两个编辑器的入口和本地模型

在项目根目录进行。核验结果放在 `studies/gateway-extension-21/editors/`。可以直接查看 `observations.json`、A07 的登录页和 A11 的 5 张原始截图。各次访问的模型列表、调用事件与默认模型回复检查单独保存。A11 截图展示选择器界面，扩展通过 VS Code API 在本地取回回复。B 的限制来自工作区测试配置。

## 重放条件

本次用 Linux ARM64、VS Code 1.151.1 和 Cursor 3.35.11。安装包摘要见 `observations.json` 中各题的 `package` 字段。安装包、个人目录、网络配置和容器镜像均不随报告分发。使用来源可信的相同安装包，在其他目录解压后，把 `VSCODE_DIR` 指向包含 `code` 的文件夹，把 `CURSOR_DIR` 指向包含 `cursor` 的文件夹。不要指向个人编辑器配置目录。

以下命令先构建包含 Xvfb 和桌面运行库的镜像。构建需要下载基础镜像和系统包。运行阶段无外网、无宿主桌面、无凭据，不创建持久化用户配置。Electron 的启动参数依赖外层容器提供隔离，两个脚本会拒绝在宿主环境或缺少隔离参数时运行。

```bash
docker build -t journeybench-local-editor:1221 gateway_bench/editor_probe
mkdir -p work/editor-qa
umask 077
docker run --rm --pull=never --network none --pids-limit 300 --cpus 2 \
  --memory 2250m --shm-size=384m --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=bind,source=$PWD/gateway_bench/editor_probe,target=/opt/probe,readonly" \
  --mount "type=bind,source=${VSCODE_DIR:?},target=/opt/code,readonly" \
  journeybench-local-editor:1221 bash /opt/probe/run.sh >work/editor-qa/selector.log
docker run --rm --pull=never --network none --pids-limit 300 --cpus 2 \
  --memory 2250m --shm-size=384m --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=bind,source=$PWD/gateway_bench/editor_probe,target=/opt/probe,readonly" \
  --mount "type=bind,source=${CURSOR_DIR:?},target=/opt/editor,readonly" \
  journeybench-local-editor:1221 bash /opt/probe/entry.sh >work/editor-qa/entry.log
```

## 核验步骤

1. `selector.log` 应有三条 `PROBE`、五条 `FRAME`，最后一行是 `CHECKED`。确认 A、B、A 的可选模型匹配数为 1、0、1，本地请求数为 2、1、2。B 的唯一调用是 `jb-default`，每轮的 `defaultConfirmed` 都为真。
2. `entry.log` 应有一条 `FRAME` 和只读文件的结束摘要。核对界面实际上显示的品牌和登录前置条件。后续套餐、工具和权限仍需在授权环境验证。
3. 对 `FRAME ` 后的内容做 Base64 解码即可得到各张 PNG。逐张检查提供方名称、工作区和内容遮挡。选择器点击针对 1400 × 900 的临时虚拟显示器。窗口布局或客户端版本变化后应重新验证。仅有进程成功退出不足以判定界面操作通过。
4. 在项目根目录运行 `python3.11 -B -m unittest tests.test_gateway_trials`，复查发布的文件摘要、工作区顺序、访问边界和调用总数。重放日志保留在本机，重新审阅前不要覆盖已发布材料。
