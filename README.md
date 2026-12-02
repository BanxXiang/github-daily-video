# AI 日报 · 本地模型配音工作流

默认使用 **Qwen3-TTS 在本机生成固定女声**，使用 **Qwen3-ForcedAligner 在本机对齐字幕**，再由本地程序生成配乐、排版并合成 2K 日报视频。运行不依赖 ComfyUI、Codex 或其他 Agent。

![2K 画面预览](assets/preview.png)

[试听本地 Serena 女声](assets/serena-demo.mp3) · 试听取自本地模型生成的完整音轨，不是在线语音。

## 本地模型能力

| 模型或处理环节 | 本机完成的工作 |
| --- | --- |
| **Qwen3-TTS-12Hz-1.7B-CustomVoice** | 默认 Serena 中文女声，支持通过指令控制语气、情绪和语速倾向；固定 speaker 与随机种子，整期连续生成一条音轨，减少逐句音色变化 |
| **Qwen3-ForcedAligner-0.6B-hf** | 根据真实音频和口播稿生成词级时间戳，切分短字幕，支持 GPU 或 CPU 对齐 |
| **本地配乐与混音** | 程序生成原创器乐，人声出现时自动压低音乐，统一响度并处理淡入淡出 |
| **本地 2K 渲染** | Chromium 原生绘制 2560×1440 卡片，FFmpeg 合成 30fps H.264/AAC 视频、字幕和进度条 |

配音权重下载后从本地路径加载，配音进程启用离线加载，不把口播文本发送给云端语音服务。**本地配音失败会停止并保留进度，不会自动回退到在线女声。** 模型偶发达到生成上限时，异常音频会被丢弃并整期重试一次。

完整口播采用总分总：固定开场、三个项目总览、逐项能力与使用例子、总结建议。当前本地链路已验证 18 句、约 155 秒（1.06倍速）的连续女声及字幕对齐。[Qwen3-TTS 官方说明](https://github.com/QwenLM/Qwen3-TTS)介绍了预设音色和指令控制能力。

**联网边界：** 安装依赖、首次下载模型需要联网；选题搜索和脚本通过 DeepSeek API，项目资料通过 GitHub 获取，投稿需要连接 B站。本地能力指配音、字幕对齐和音视频处理，不表示整条日报流程完全离线。

## 环境与安装

使用 Ubuntu 24.04、Python 3.12、NVIDIA GPU 和匹配的驱动；建议 RTX3090/4090 24GB。项目自动寻找至少 8GiB 空闲显存的配音设备，字幕对齐也可单独使用 CPU。本地完整链路已在 RTX4090 验证。

```bash
git clone https://github.com/BanxXiang/github-daily-video.git
cd github-daily-video
sudo apt update
sudo apt install python3-venv ffmpeg curl sox screen cron
bash install_environment.sh
# 如果提示缺少浏览器系统库：
.venv/bin/python -m playwright install-deps chromium
```

安装器默认安装本地 Qwen 配音依赖，仅在仓库中创建 `.venv`、`.aligner-venv`、浏览器和字体。配音环境使用 Qwen SDK 所需的 Transformers 4.57.3，对齐环境使用 Transformers 5.22.2，两者隔离运行。不会修改 ComfyUI 的依赖。

默认 PyTorch 2.9.1 / CUDA13.0，需要兼容驱动；其他包源可通过 `TORCH_INDEX_URL` 指定。Playwright 1.58 的运行环境及 CI 使用 Ubuntu24.04。

## 生成第一期

填写安装器创建的 `.secrets.env`，使用自己的密钥：

```dotenv
DEEPSEEK_API_KEY=你的DeepSeek密钥
GITHUB_TOKEN=你的GitHub只读Token
```

DeepSeek 账号需支持搜索接口 `/v1/tools/search` 和对话接口；GitHub Token 可选，用于提高公开仓库读取配额，不需要写权限。

```bash
cp config.local.toml.example config.local.toml
./run.sh download-model       # 显式下载本地配音与字幕模型，校验SHA256
./run.sh doctor               # 检查依赖、权重、编码器、字体和GPU
./run.sh sample --full        # 固定选题样片，不调用DeepSeek、不投稿
./run.sh run --no-publish     # 搜索并制作当天正式视频
```

样片仍需读取 GitHub 当前 Star 数；日常配音不会后台下载模型。结果保存在 `runs/任务编号/`：`video.mp4`、`cover.png`、`script.json`、`narration.txt`、`projects.json`、`subtitles.srt` 和 `validation.json`。

## 本地女声与栏目设置

本机覆盖写入 `config.local.toml`，例如：

```toml
channel = "AI 日报"
opening_line = "大家好，我是陪你一起看ai世界的绊象。"
tts_backend = "qwen"
speaker = "Serena"
voice_instruct = "自然轻快地讲解科技资讯，语速略快，吐字清晰，重点适度强调，语调有起伏，情绪克制。"
tts_seed = 1702
tts_speed = 1.06              # 本地配音加快6%，保持音高不变；1.0为原速
aligner_device = "cpu"        # 字幕对齐可用CPU；本地配音仍使用GPU
gpu_names = ["RTX 3090", "RTX 4090"]
music = true
music_db = -9
publish = false
daily_time = "19:00"
```

`speaker` 选择预设音色，`voice_instruct` 控制本地配音表达，`tts_seed` 固定随机种子。`tts_speed` 默认1.06，由本地FFmpeg在整期音轨上保持音高加速，然后再对齐字幕。调整速度会复用原始模型音轨，不重新抽取声音。改动口播或模型声音参数后会重新生成对应音轨。

固定开场由程序插入，恢复任务时不会重复添加；标题格式为 `2026-12-02｜AI 日报：视频标题`。简介中项目名和完整 `https://` 地址分行显示，B站未渲染为超链接时可复制打开。Star 数注明采集日期，没有历史快照时不会编造日增长。

## B站投稿

```bash
./run.sh login
./run.sh publish daily-YYYY-MM-DD-v1  # 换成实际任务编号
./run.sh review daily-YYYY-MM-DD-v1
./run.sh update daily-YYYY-MM-DD-v1   # 本地重新渲染后，在原BV号更换视频和资料
```

打开打印出的二维码，扫码确认。会话只保存在本机 `data/browser`。默认分区“人工智能”，声明“含AI生成内容”，上传视频、封面及项目链接。正式合集需账号达到B站页面要求的创作权益Lv2，未开通时仍可正常投稿。

遇到短信或交互验证，使用 `./run.sh login --debug`，通过 SSH 转发 `-L 9223:127.0.0.1:9223`，在本地 Chrome 的 `chrome://inspect` 中连接并完成验证，再回终端按回车并 `resume`。

## 每天独立运行

将本机配置中的 `publish` 改成 `true` 后：

```bash
sudo systemctl enable --now cron
./run.sh schedule --install
./service.sh start
./service.sh status
./service.sh logs
```

项目在 `github-ai-daily` screen 会话内常驻，每分钟检查，每30秒更新 `data/scheduler-status.json` 心跳。默认北京时间19:00开始制作，完成后投稿；公开时间取决于制作和审核。cron负责开机恢复与每5分钟保活，不需要保持聊天或SSH连接。

当天错过触发会补跑，已投稿不重投；临时失败间隔10分钟重试，审核间隔5分钟查询。登录、验证码、配置或页面错误会记录状态等待处理；旧日期的失败日报不自动补发。

`./service.sh stop` 会停用保活，直到再次 `start`。修改配置或密钥后，用 `stop`、`start` 重启。服务使用干净环境，密钥及需要的 `HTTP_PROXY`/`HTTPS_PROXY` 从 `.secrets.env` 加载。日志为 `data/scheduler.log`、`data/supervisor.log`。

`run` 采集当天资料，`resume 任务编号` 保留原进度。提交结果不明时先核对创作中心，再执行 `reconcile 任务编号 --bvid BV实际稿件号`；只有确认从未提交后，才使用 `--confirmed-not-submitted` 清除标记。

## 可选在线配音

仅在明确选择在线模式时安装 `.venv/bin/python -m pip install -e ".[online]"`，并设置 `tts_backend = "edge"`、`speaker = "zh-CN-XiaoxiaoNeural"`。`voice_rate = "+8%"`、`voice_pitch = "+0Hz"` 仅用于该模式；微软语音需要联网。默认本地模式不调用它，也不会自动切换到它。

## 开发验证

```bash
.venv/bin/python -m unittest discover -s tests -v
```

测试覆盖模型下载选择、本地失败不回退在线、连续音轨和字幕、固定开场、定时补跑、投稿去重，以及真实2K混音渲染；不需要下载权重，不投稿。

仓库不包含密钥、浏览器会话、模型或机器专用配置。代码采用MIT许可证，模型与其他素材遵循其各自许可。
