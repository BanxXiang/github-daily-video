# AI 日报 · GitHub Daily Video

把 GitHub 项目做成有内容的 2～4 分钟中文视频：**DeepSeek 搜索 → GitHub 核实与 README → 总分总脚本 → 固定女声 → 字幕对齐 → 配乐与画面 → 可选 B站投稿**。

![画面预览](assets/preview.png)

每期三个项目。开场逐个预告用途，正文解释具体能力、输入输出和一个使用例子，结尾回顾并给出选择建议。Star 数注明采集日期，没有历史快照时不会编造日增长。不依赖项目演示、网页截图、安装资料或许可证整理。

- **声音**：默认微软晓晓（`zh-CN-XiaoxiaoNeural`），语速+8%、自然音调，通过 Edge 在线语音生成同一条连续音轨，不需要额外API Key。Qwen3-ForcedAligner 在本地根据实际语音对齐短字幕。可选本地Qwen配音。
- **音乐**：内置原创轻电子器乐，人声出现时自动压低；支持替换自己的音乐文件或关闭。
- **画面**：原生2560×1440、30fps，大字体统一栏目排版；总览、逐项拆解、总结分别布局，含进度条和内嵌字幕。示意图不冒充真实操作演示。
- **运行**：自动选择空闲 NVIDIA GPU，阶段缓存和任务恢复；可以每天北京时间19:00运行。
- **发布**：默认关闭。开启后使用本机持久化浏览器会话投稿，支持二维码登录，遇到短信验证或页面变化会停止等待处理。

## 环境

Ubuntu 24.04（或 Playwright 1.58 支持的 Linux）、Python 3.12，以及带 `libx264`、`libass/subtitles` 的 FFmpeg。Playwright 1.58 不支持 Ubuntu 26.04；自动测试固定使用24.04。GPU模式需要NVIDIA驱动；字幕对齐至少要求4GiB空闲显存，本地Qwen配音要求8GiB。当前完整链路在 RTX4090 24GB 验证。`gpu_names` 默认接受3090/4090，其他显卡可在本机配置中指定，也可选择CPU字幕对齐。

默认主环境只负责采集、在线配音、排版和投稿；字幕对齐在独立环境使用 Transformers 5.22.2，默认使用本地GPU，可配置为CPU。无需安装ComfyUI，也无需下载Qwen语音模型。在线配音需要访问微软Edge语音服务；服务不可用时会停止并保留任务供恢复。

## 从克隆到第一条视频

```bash
git clone https://github.com/BanxXiang/github-daily-video.git
cd github-daily-video
# Ubuntu / Debian；Python 3.12需已安装
sudo apt install python3-venv ffmpeg curl
bash install_environment.sh
# 如果 Playwright 提示缺少系统库：
.venv/bin/python -m playwright install-deps chromium
```

安装器只在仓库下创建 `.venv`、`.aligner-venv`、浏览器和字体。默认 PyTorch CUDA13.0；其他兼容驱动可按 PyTorch 官方说明设置 `TORCH_INDEX_URL`。网络需要访问软件源、DeepSeek、GitHub及模型下载站；使用标准 `HTTPS_PROXY`/`HTTP_PROXY` 环境变量配置自己的网络。

编辑安装器生成的 `.secrets.env`：

```dotenv
DEEPSEEK_API_KEY=你的DeepSeek密钥
GITHUB_TOKEN=你的GitHub只读Token
```

GitHub Token 用于读取公开仓库并增加 API 配额，可选；不需要仓库写入权限。DeepSeek 账号需要支持搜索接口 `/v1/tools/search` 和对话接口。可在 `config.local.toml` 覆盖 `deepseek_url`、`deepseek_model`。

```bash
./run.sh download-model        # 显式下载字幕对齐模型，逐个校验SHA256；本地配音模式才额外下载TTS
./run.sh doctor                # 检查密钥是否配置、模型、字体、编码器、浏览器和GPU
./run.sh sample --full         # 固定示例，实际合成与渲染；不调用DeepSeek、不投稿
./run.sh run --no-publish      # 搜索并制作当期正式视频
./run.sh status
```

`sample` 仍需要网络读取示例项目当前 Star 数、访问在线配音和字幕对齐模型；GPU对齐模式需要空闲显卡。模型不会在日常配音过程中偷偷下载。

结果保存在 `runs/任务编号/`：`video.mp4`（2560×1440/30fps/H.264/AAC）、`cover.png`、`script.json`、`narration.txt`、`projects.json`、`subtitles.srt` 和 `validation.json`。API 原始响应及执行日志也保留在该目录，便于检查信息来源。

默认栏目名“AI 日报”，标题格式为 `2026-12-01｜AI 日报：视频标题`。简介中的项目名和完整 `https://` 地址分行显示；B站网页端未渲染为超链接时，可复制完整地址打开。

每期先说固定开场白“大家好，我是陪你一起看ai世界的绊象。”，再进入项目总览。程序直接插入开场白，生成、恢复和样片均生效；整期使用同一条连续配音。可在 `config.local.toml` 修改 `opening_line`。

## 配置自己的栏目

```bash
cp config.local.toml.example config.local.toml
```

`config.toml` 是可提交的默认值；`config.local.toml` 只保存本机覆盖并被Git忽略。密钥保存在 `.secrets.env`，不放配置文件。命令始终相对当前仓库解析路径。

```toml
channel = "我的开源发现"
gpu_names = ["RTX 3090"]
music = true
music_db = -9                 # 越小越轻；默认人声出现时还会自动压低
# music_file = "assets/my-music.wav"  # 不填则生成原创器乐，可用自己的有权使用的音轨
publish = false
```

默认 `tts_backend = "edge"`、`speaker = "zh-CN-XiaoxiaoNeural"`、`voice_rate = "+8%"`、`voice_pitch = "+0Hz"`。修改稿件或声音参数会重新生成整期音轨，保持全片同一女声。

字幕对齐默认使用空闲GPU；如需在CPU上运行，在 `config.local.toml` 设置 `aligner_device = "cpu"`。在线配音搭配CPU对齐时，整个流程不需要等待GPU，CPU对齐最多使用8个线程。

如需离线配音，先用 `LOCAL_TTS=1 bash install_environment.sh` 安装可选依赖，再在本机配置中设置 `tts_backend = "qwen"`、`speaker = "Serena"`，运行 `download-model`。Qwen配音与字幕对齐隔离运行，避免两者的Transformers版本冲突。`voice_instruct` 和 `tts_seed` 只作用于本地模式。模型偶发不结束时会丢弃异常音频并整期重试一次，不拼接失败结果。

## B站登录与投稿

```bash
./run.sh login
```

打开终端打印的最新二维码文件，扫码并在手机确认。二维码仅在服务端确认过期后重建，已扫码时保持不变。会话和绑定账号只保存在本机 `data/browser`、`data/account.json`。

先检查成片、标题、分区与封面，再手动投稿：

```bash
./run.sh publish daily-YYYY-MM-DD-v1
./run.sh review daily-YYYY-MM-DD-v1
# 已重新渲染本地成片时，在原BV号上更换视频、封面和资料：
./run.sh update daily-YYYY-MM-DD-v1
```

默认分区“人工智能”，声明“含AI生成内容”，会清理网站自动推荐的无关标签，并上传两种展示比例的封面。

若B站要求短信或交互验证，运行 `./run.sh login --debug`。SSH 转发 `-L 9223:127.0.0.1:9223` 后，在本地Chrome的 `chrome://inspect` 配置 `localhost:9223`，进入远程页面选择待投稿视频并完成验证，再回终端按回车，随后 `resume`。不要把调试端口开放到公网。

浏览器自动化依赖B站实际页面。已验证二维码、短信验证、视频与封面上传、表单填写及公开投稿；长期无人值守仍可能遇到验证码。

B站正式合集需要账号开通相应创作权益。未达到页面要求的Lv2时，视频可以正常投稿，正式合集需开通后再创建。

## 定时与恢复

在本机配置中设置 `publish = true` 才启用自动发布，然后：

```bash
./run.sh schedule              # 预览cron行
./run.sh schedule --install    # 安装screen开机启动、每5分钟保活，保留其他任务
./service.sh start             # 立即启动常驻调度
./service.sh status            # 查看screen会话、心跳和最近任务
./service.sh logs              # 最近执行日志
./service.sh attach            # 进入screen；Ctrl+A再按D退出查看
./run.sh resume daily-YYYY-MM-DD-v1
```

需要 `screen`（Ubuntu可用 `sudo apt install screen`）。项目在 `github-ai-daily` screen会话内常驻运行，每分钟检查任务，每30秒更新 `data/scheduler-status.json` 心跳；与Codex、其他Agent和SSH连接无关。cron仅负责开机恢复和检查进程是否退出。`./service.sh stop` 会停止进程并停用自动保活，直到再次执行 `start`。

修改配置或密钥后，依次执行 `./service.sh stop` 和 `./service.sh start` 重启服务。

常驻进程使用干净环境，不依赖终端中的临时代理或API Key；密钥从项目的 `.secrets.env` 加载。需要代理时，也将 `HTTPS_PROXY`/`HTTP_PROXY` 保存到该文件。

默认北京时间19:00**开始制作**，完成后投稿；实际公开时间取决于制作和B站审核。可在本机配置设置 `daily_time = "19:00"`。错过触发或任务锁被占用时，会在当天后续检查中补跑；已发布不会重复投稿。网络、配音、对齐等临时失败间隔10分钟重试，审核间隔5分钟查询。登录、验证码、配置错误和页面变化会记录状态等待处理；无法确认是否已提交时只查稿件，不重新提交。旧日期的失败日报不自动补发。

执行日志为 `data/scheduler.log`，保活日志为 `data/supervisor.log`。主机需要开机；screen不能让关机中的机器执行任务。

`run`采集当天资料；`resume`保留原选题窗口和发布意图。同日重复运行复用任务，要做另一版可用 `run --version v2 --no-publish`。最近14天已介绍的项目默认去重，一天范围不足时扩大至一周。

提交前持久化“提交中”状态，超时不直接再投。无法确认时先在创作中心核对：

```bash
./run.sh reconcile 任务编号 --bvid BV实际稿件号
# 仅在确认创作中心没有该稿件后：
./run.sh reconcile 任务编号 --confirmed-not-submitted
./run.sh publish 任务编号
```

## 开发与验证

```bash
# 默认Edge主环境没有PyTorch；开发测试需要安装以下额外依赖：
.venv/bin/python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.9.1
.venv/bin/python -m pip install "transformers>=4.57.3"
.venv/bin/python -m unittest discover -s tests -v
```

测试覆盖项目事实与选择边界、脚本结构、字幕时间轴、连续音频、二维码状态、GPU锁、缓存、投稿去重及真实FFmpeg混音渲染。成片集成测试不投稿，也不需要下载模型；需要安装浏览器、字体和FFmpeg。

仓库不包含密钥、浏览器会话、模型、运行资料或机器专用配置。代码采用MIT许可证；各模型、字体及用户自备媒体保留其各自许可。
