import html
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

from playwright.sync_api import sync_playwright

from .core import WorkflowError, digest, executable, local_path, save_json
from .music import compose

FPS = 30
STYLE_VERSION = 9
WIDTH, HEIGHT = 3840, 2160
H264 = ("-c:v", "libopenh264", "-b:v", "12M", "-maxrate", "20M", "-bufsize", "24M")


def h264(config):
    codec = config.get("video_encoder", "libopenh264")
    if codec == "libx264":
        return ("-c:v", codec, "-preset", "fast", "-crf", "20")
    if codec == "libopenh264":
        return H264
    raise WorkflowError("video_encoder 请选择 libx264 或 libopenh264", "needs_config")


def run_command(args, log=None):
    if log:
        with log.open("a") as stream:
            result = subprocess.run([str(x) for x in args], stdout=stream, stderr=stream)
    else:
        result = subprocess.run([str(x) for x in args], capture_output=True, text=True)
    if result.returncode:
        raise WorkflowError(f"{Path(str(args[0])).name} 执行失败" + (f"，查看 {log.name}" if log else f"：{result.stderr[-1200:]}"))


def probe(config, path):
    result = subprocess.run([executable(config, config["ffprobe"]), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def timestamp(seconds):
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def wrap_subtitle(text, width=24):
    text = re.sub(r"\s+", " ", text).strip()
    lines, line, units = [], "", 0
    for token in re.findall(r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*|.", text):
        maximum = max(1, int(width / 0.55))
        parts = [token[i:i + maximum] for i in range(0, len(token), maximum)] if token.isascii() else [token]
        for part in parts:
            weight = sum(0.55 if char.isascii() else 1 for char in part)
            if line and units + weight > width and part not in "，。！？；：、）】》":
                lines.append(line.rstrip())
                line, units = "", 0
            if not line and part.isspace():
                continue
            line += part
            units += weight
    if line:
        lines.append(line)
    return "\n".join(lines)


def srt(manifest, captions=None):
    blocks = []
    for i, segment in enumerate(captions if captions is not None else manifest):
        blocks.append(f"{i+1}\n{timestamp(segment['speech_start'])} --> {timestamp(segment['speech_end'])}\n{wrap_subtitle(segment['text'])}\n")
    return "\n".join(blocks), math.ceil(manifest[-1]["end"] * FPS) / FPS


def card_html(config, day, heading, points, project=None, footer="", cover=False, names=(), active=0, projects=(), mode="overview"):
    esc = html.escape
    names = list(names) or ([project["name"]] if project else [])
    number = names.index(project["name"]) + 1 if project and project["name"] in names else 0
    entries = list(projects) or ([project] if project else [])
    colors = ["#f46b45", "#25877d", "#7562b5"]
    short = lambda name: name.split("/")[-1]
    tiles = []
    if project:
        accent = colors[(number - 1) % 3]
        title = short(project["name"])
        size = 78 if len(title) < 23 else 58 if len(title) < 36 else 45
        tabs = "".join(f"<span class='tab {'selected' if i == active else ''}'><b>0{i+1}</b>{label}</span>" for i, label in enumerate(["解决什么", "怎样工作", "用在哪儿"]))
        workflow = project.get("workflow", project["features"][:3])
        steps = "".join(f"<div class='step'><small>{label}</small><strong>{esc(text)}</strong></div>{'<span class=arrow>→</span>' if i < len(workflow)-1 else ''}" for i, (label, text) in enumerate(zip(["INPUT / 输入", "PROCESS / 处理", "OUTPUT / 产出"], workflow)))
        detail = [project["summary"], "；".join(project["features"][1:]), project.get("example", project["summary"])][active]
        detail_label = ["定位 / 为什么需要它", "核心能力 / 怎么把事情做成", "场景 / 把能力放进实际任务"][active]
        emphasis = points[active % len(points)] if points else project["summary"]
        support = project.get("takeaway", project["features"][-1]) if active == 2 else project.get("audience", "开发者与创作者")
        content = f"""<div class='project-layout'><section class='identity'><div class='project-meta'><span class='big-no'>0{number}</span><span class='star'>★ {project['stars']:,}<small>GitHub Stars · {esc(project['observed_at'][:10])}</small></span></div><div class='eyebrow'>{esc(project['name'].split('/')[0])} / OPEN SOURCE</div><h1 style='font-size:{size}px'>{esc(title)}</h1><h2>{esc(heading)}</h2><div class='identity-bottom'><span class='mono'>REPOSITORY</span><p>{esc(project['name'])}</p></div></section><section class='story'><div class='tabs'>{tabs}</div><div class='story-body'><span class='eyebrow'>{detail_label}</span><h3>{esc(emphasis)}</h3><p class='detail'>{esc(detail)}</p><div class='workflow'>{steps}</div><div class='takeaway'><span>{'怎么选' if active == 2 else '适合谁'}</span>{esc(support)}</div></div></section></div>"""
        label = f"项目 0{number} / 逐个拆解"
    else:
        accent = colors[0]
        title = "三个项目，三种新可能。" if len(names) == 3 else "今天，有这些新可能。"
        if mode == "recap":
            title = "今天怎么选？看你的任务。"
        if cover:
            title = "GitHub 日报 · 今天值得关注。"
        tiles = []
        for i, p in enumerate(entries):
            description = points[i] if i < len(points) else p["summary"]
            if mode == "recap":
                description = points[i] if i < len(points) else p.get("takeaway", p["summary"])
            tiles.append(f"<article class='tile' style='--tile:{colors[i % 3]}'><div class='tile-top'><span class='tile-no'>0{i+1}</span><span class='tile-star'>★ {p['stars']:,}</span></div><span class='eyebrow'>{esc(p['name'].split('/')[0])}</span><h2>{esc(short(p['name']))}</h2><p>{esc(description)}</p><div class='tile-bottom'><span>{esc(p.get('audience', 'AI · 开发 · 效率'))}</span><b>↗</b></div></article>")
        if not entries:
            tiles = [f"<article class='tile'><h2>{esc(point)}</h2></article>" for point in points]
        content = f"<section class='overview'><div class='overview-kicker'>{'THE TAKEAWAYS / 本期总结' if mode == 'recap' else 'TODAY’S PICKS / 本期总览'}</div><h1>{esc(title)}</h1><p class='overview-sub'>{esc(heading)}</p><div class='tiles'>{''.join(tiles)}</div></section>"
        label = "本期总结 / 把项目用起来" if mode == "recap" else "本期总览 / 先看三个方向"
    nav = "".join(f"<span class='nav {'current' if i+1 == number else ''}'><b>0{i+1}</b>{esc(short(name))}</span>" for i, name in enumerate(names))
    caption = "<div class='cover-line'>发现 → 理解 → 用起来<span>项目链接与资料见简介 ↗</span></div>" if cover else "<span class='subtitle-mark'>VOICE / 讲解</span>"
    return f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><style>
    @font-face{{font-family:Daily;src:url('{local_path(config, config['font']).as_uri()}')}}
    *{{box-sizing:border-box}}body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:#f3f1eb;color:#202320;font-family:Daily,'Noto Sans CJK SC',sans-serif;--accent:{accent}}}
    body:before{{content:'';position:absolute;top:0;left:0;right:0;height:9px;background:linear-gradient(90deg,#f46b45 0 33.33%,#25877d 33.33% 66.66%,#7562b5 66.66%)}}
    header{{position:absolute;left:76px;right:76px;top:42px;height:78px;display:flex;align-items:center;border-bottom:1px solid #242b252a;padding-bottom:24px;gap:18px}}.brand-icon{{background:#202620;color:#f3f1eb;border-radius:9px;width:45px;height:45px;display:grid;place-items:center;font-size:23px;font-weight:700}}.brand{{font-size:34px;font-weight:700;letter-spacing:1px}}.brand small{{display:block;font-size:10px;letter-spacing:3px;font-weight:400;margin-top:3px;color:#73796e}}.edition{{margin-left:auto;font-size:15px;color:#687061;letter-spacing:2px}}.date{{font-size:26px;margin-left:30px;font-variant-numeric:tabular-nums}}
    .eyebrow,.mono{{font-size:16px;letter-spacing:1.5px;color:#738070;line-height:1.5}}.project-layout{{position:absolute;left:76px;right:76px;top:166px;height:646px;display:grid;grid-template-columns:544px 1fr;gap:42px}}.identity{{position:relative;padding:0 16px 0 0}}.project-meta{{height:128px;display:flex;align-items:center;gap:30px;margin-bottom:17px}}.big-no{{font-size:112px;line-height:1;font-weight:700;letter-spacing:-8px;color:var(--accent)}}.star{{font-size:32px;font-weight:500}}.star small{{display:block;margin-top:8px;font-size:11px;font-weight:400;color:#7b8275}}
    h1{{text-wrap:balance;font-size:68px;line-height:1.12;letter-spacing:-2px;margin:20px 0;overflow-wrap:anywhere}}.identity h2{{text-wrap:balance;font-size:36px;line-height:1.4;font-weight:500;margin:28px 0;color:#545d50;max-width:490px}}.identity-bottom{{position:absolute;left:0;right:15px;bottom:12px;border-top:1px solid #b9c1b14d;padding-top:22px}}.identity-bottom p{{font-size:21px;margin:8px 0;color:#747e6e;overflow-wrap:anywhere}}
    .story{{background:#fffef9;border:1px solid #dee3d6;border-radius:6px;box-shadow:0 16px 40px #344b2410;overflow:hidden}}.tabs{{display:flex;height:76px;border-bottom:1px solid #e4e7df}}.tab{{flex:1;display:flex;align-items:center;justify-content:center;gap:13px;color:#949c8d;font-size:23px;border-bottom:3px solid transparent}}.tab b{{font-size:13px}}.tab.selected{{color:var(--accent);border-color:var(--accent);background:#f4f4ed}}.story-body{{padding:24px 32px}}h3{{margin:12px 0 16px;font-size:38px;line-height:1.35;letter-spacing:-.4px;max-width:1020px}}.detail{{font-size:30px;line-height:1.5;color:#626b5b;margin:0;height:150px;overflow:hidden}}
    .workflow{{display:flex;align-items:stretch;gap:15px;margin-top:18px}}.step{{flex:1;background:#f1f3ed;border:1px solid #dfe5d7;border-radius:5px;padding:14px 16px;min-height:108px}}.step small{{display:block;font-size:10px;letter-spacing:1px;color:#86917e}}.step strong{{display:block;font-size:23px;line-height:1.4;margin-top:7px;font-weight:500;overflow-wrap:anywhere}}.arrow{{align-self:center;font-size:22px;color:var(--accent)}}.takeaway{{display:flex;gap:18px;align-items:center;border-top:1px dashed #c8d0c1;margin-top:18px;padding-top:16px;font-size:25px;line-height:1.4;color:#4e5c47}}.takeaway span{{font-size:15px;background:#e7eddf;padding:5px 10px;white-space:nowrap;border-radius:3px}}
    .overview{{position:absolute;left:76px;right:76px;top:162px}}.overview-kicker{{font-size:14px;letter-spacing:4px;color:#6f7e64}}.overview h1{{font-size:72px;line-height:1.2;margin:15px 0}}.overview-sub{{font-size:26px;line-height:1.4;color:#7a8372;margin:0 0 24px;max-width:1650px}}.tiles{{display:grid;grid-template-columns:repeat({max(1,len(tiles) if not project else 3)},1fr);gap:25px}}.tile{{height:440px;background:#fffef9;border:1px solid #dee3d6;border-top:5px solid var(--tile,#f46b45);padding:23px 28px;position:relative;box-shadow:0 16px 30px #4b582009;border-radius:3px}}.tile-top{{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}}.tile-no{{font-size:43px;font-weight:700;letter-spacing:-2px;color:var(--tile)}}.tile-star{{font-size:17px;color:#757e6d}}.tile h2{{font-size:38px;line-height:1.2;overflow-wrap:anywhere;margin:11px 0 12px;height:92px;display:flex;align-items:center}}.tile p{{font-size:30px;line-height:1.45;color:#626f56;margin:0}}.tile-bottom{{position:absolute;bottom:23px;left:28px;right:28px;display:flex;align-items:center;gap:20px;font-size:18px;color:#818c75;border-top:1px solid #dce4d4;padding-top:17px}}.tile-bottom b{{margin-left:auto;color:var(--tile);font-size:25px}}
    .caption-band{{position:absolute;left:76px;right:76px;top:850px;height:166px;border-radius:5px;background:#202820;box-shadow:0 10px 24px #222c2210}}.subtitle-mark{{position:absolute;left:25px;top:15px;color:#84977a;font-size:10px;letter-spacing:2px}}.cover-line{{font-size:40px;padding:52px 40px;color:#e9efdf;display:flex;justify-content:space-between;align-items:center}}.cover-line span{{font-size:20px;color:#9aaa8c}}
    footer{{position:absolute;left:76px;right:76px;bottom:20px;display:flex;align-items:center;gap:26px;font-size:12px;color:#7d8972}}.label{{color:var(--accent);font-size:12px;margin-right:auto}}.nav{{display:flex;gap:9px;align-items:center}}.nav b{{font-size:10px;color:#9ba790}}.nav.current{{color:var(--accent)}}
    </style><header><div class='brand-icon'>/↗</div><div class='brand'>{esc(config['channel'])}<small>GOOD TOOLS. CLEAR IDEAS.</small></div><span class='edition'>GITHUB DAILY / 每日精选</span><span class='date'>{esc(day)}</span></header>{content}<div class='caption-band'>{caption}</div><footer><span class='label'>{label}</span>{nav}</footer></html>"""

def render_cards(config, run, directory, script_value, projects):
    card_dir = directory / "cards"
    card_dir.mkdir(exist_ok=True)
    by_name = {p["name"]: p for p in projects}
    names = [p["name"] for p in projects]
    counts = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=WIDTH / 1920)
            page.route("http://**/*", lambda route: route.abort())
            page.route("https://**/*", lambda route: route.abort())
            for i, section in enumerate(script_value["sections"]):
                project = by_name.get(section["project"])
                heading = section["heading"]
                points = section["points"] or [p["summary"] for p in projects]
                counts[i] = 3 if project else 1
                for j in range(counts[i]):
                    value = card_html(config, run["date"], heading, points, project, project["github_url"] if project else "项目链接见视频简介", names=names, active=j, projects=projects, mode="recap" if i == len(script_value["sections"]) - 1 else "overview")
                    path = card_dir / f"{i}-{j}.html"
                    path.write_text(value)
                    page.goto(path.as_uri())
                    page.evaluate("document.fonts.ready")
                    page.screenshot(path=str(path.with_suffix(".png")), omit_background=True)
            value = card_html(config, run["date"], script_value.get("title", "近期值得关注的开源项目"), script_value["sections"][0]["points"], cover=True, names=names, projects=projects)
            (directory / "cover.html").write_text(value)
            page.goto((directory / "cover.html").as_uri())
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(directory / "cover.png"))
        finally:
            browser.close()
    return counts


def concat_file(path, files):
    path.write_text("".join("file '" + str(p.resolve()).replace("'", "'\\''") + "'\n" for p in files))


def filter_path(path):
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "'\\''")


def render(config, run, directory, script_value, projects):
    manifest = json.loads((directory / "audio.json").read_text())
    caption_file = directory / "captions.json"
    captions = json.loads(caption_file.read_text()) if caption_file.exists() else None
    subtitle, duration = srt(manifest, captions)
    (directory / "subtitles.srt").write_text(subtitle)
    card_counts = render_cards(config, run, directory, script_value, projects)
    ffmpeg = executable(config, config["ffmpeg"])
    log = directory / "render.log"
    clip_dir = directory / "clips"
    clip_dir.mkdir(exist_ok=True)
    videos, timeline, section_counts = [], [], {}
    start_frame = 0
    padding, bar_y, bar_height = round(WIDTH * 76 / 1920), round(HEIGHT * 1030 / 1080), round(HEIGHT * 4 / 1080)
    bar_width = WIDTH - 2 * padding
    for i, segment in enumerate(manifest):
        section = segment["section"]
        number = section_counts.get(section, 0)
        section_counts[section] = number + 1
        step = min(card_counts[section] - 1, number)
        image = directory / "cards" / f"{section}-{step}.png"
        end_frame = round(segment["end"] * FPS) if i < len(manifest) - 1 else math.ceil(segment["end"] * FPS)
        frames = end_frame - start_frame
        if frames <= 0:
            raise WorkflowError("字幕边界无法形成有效视频帧，请检查对齐结果")
        seconds = frames / FPS
        signature = digest({"style": STYLE_VERSION, "card": hashlib.sha256(image.read_bytes()).hexdigest(), "duration": duration, "start": start_frame, "frames": frames, "encoding": h264(config)})
        video = clip_dir / f"{signature}.mp4"
        if not video.exists():
            composition = f"[0:v]format=yuv420p,drawbox=x={padding}:y={bar_y}:w={bar_width}:h={bar_height}:color=0xd9dfd1:t=fill[base];color=c=0xf46b45:s={bar_width}x{bar_height}:r=30[bar];[base][bar]overlay=x='{padding}-{bar_width}+{bar_width}*(t+{start_frame / FPS})/{duration}':y={bar_y}:eval=frame,drawbox=x=0:y={bar_y}:w={padding}:h={bar_height}:color=0xf3f1eb:t=fill[v]"
            temp = video.with_suffix(".tmp.mp4")
            run_command([ffmpeg, "-hide_banner", "-y", "-framerate", FPS, "-loop", "1", "-i", image, "-filter_complex", composition, "-map", "[v]", "-frames:v", frames, "-r", FPS, "-an", *h264(config), "-pix_fmt", "yuv420p", "-threads", "4", temp], log)
            temp.replace(video)
        videos.append(video)
        timeline.append({"start": start_frame / FPS, "duration": seconds, "text": segment["text"], "card": str(image), "speech_start": segment["speech_start"], "speech_end": segment["speech_end"]})
        start_frame = end_frame
    concat_file(directory / "video.concat", videos)
    run_command([ffmpeg, "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", directory / "video.concat", "-c", "copy", directory / "picture.mp4"], log)
    audio_files = {segment["file"] for segment in manifest}
    if len(audio_files) != 1:
        raise WorkflowError("新版视频需要整期连续配音，请重新生成 audio 阶段")
    font_dir = local_path(config, config["font"]).parent
    subtitles = f"subtitles=filename='{filter_path(directory / 'subtitles.srt')}':fontsdir='{filter_path(font_dir)}':force_style='FontName=Noto Sans CJK SC,FontSize=18,Outline=0.8,Shadow=0,MarginV=25'"
    output = directory / "video.tmp.mp4"
    inputs = ["-i", directory / "picture.mp4", "-i", next(iter(audio_files))]
    mixing = "[1:a]loudnorm=I=-16:TP=-2:LRA=9,aresample=48000,aformat=channel_layouts=stereo,apad[voice]"
    if config.get("music", True):
        music_file = local_path(config, config["music_file"]) if config.get("music_file") else compose(directory, duration)
        inputs += ["-stream_loop", "-1", "-i", music_file]
        mixing += f";[voice]asplit[main][key];[2:a]loudnorm=I=-18:TP=-3:LRA=7,aresample=48000,aformat=channel_layouts=stereo,volume={config.get('music_db', -14)}dB,afade=t=in:d=1.8,afade=t=out:st={max(0, duration - 3)}:d=3[bed];[bed][key]sidechaincompress=threshold=0.06:ratio=3:attack=20:release=450[ducked];[main][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.891[a]"
    else:
        mixing += ";[voice]anull[a]"
    run_command([ffmpeg, "-hide_banner", "-y", *inputs, "-map", "0:v:0", "-map", "[a]", "-vf", subtitles, "-filter_complex", mixing, *h264(config), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-threads", "4", "-t", f"{duration:.9f}", output], log)
    output.replace(directory / "video.mp4")
    save_json(directory / "timeline.json", timeline)
    return check(config, directory)

def check(config, directory):
    info = probe(config, directory / "video.mp4")
    videos = [s for s in info["streams"] if s["codec_type"] == "video"]
    audios = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not videos or not audios:
        raise WorkflowError("成片缺少视频或音轨")
    video, audio = videos[0], audios[0]
    if (video["width"], video["height"], video["pix_fmt"], video["codec_name"]) != (WIDTH, HEIGHT, "yuv420p", "h264"):
        raise WorkflowError("成片画面格式不符合 3840×2160 H.264 约定")
    if video["r_frame_rate"] != "30/1" or audio["codec_name"] != "aac" or audio["sample_rate"] != "48000":
        raise WorkflowError("成片帧率或音频格式不正确")
    if abs(float(video["duration"]) - float(audio["duration"])) > 0.25:
        raise WorkflowError("音视频时长差超过 0.25 秒")
    timeline = json.loads((directory / "timeline.json").read_text())
    expected = timeline[-1]["start"] + timeline[-1]["duration"]
    if abs(float(info["format"]["duration"]) - expected) > 0.25:
        raise WorkflowError("成片时长与字幕时间轴不一致")
    result = {"duration": float(info["format"]["duration"]), "target_duration_met": 120 <= expected <= 240, "width": WIDTH, "height": HEIGHT, "audio_video_delta": abs(float(video["duration"]) - float(audio["duration"]))}
    save_json(directory / "validation.json", result)
    return result

