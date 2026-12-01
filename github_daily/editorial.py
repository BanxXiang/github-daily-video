import json
import re

from .sources import DeepSeek

EDITORIAL_VERSION = 3

def post_metadata(config, value, projects, day):
    title = re.sub(r"^\d{4}-\d{2}-\d{2}\s*[｜|：:\-]?\s*", "", value["title"])
    title = re.sub(rf"^(?:{re.escape(config['channel'])}|(?:GitHub\s*)?AI\s*日报)\s*[｜|：:]?\s*", "", title)
    prefix = f"{day}｜{config['channel']}："
    description = value["description"].split("\n\n项目链接：", 1)[0].strip()
    links = "\n\n".join(f"{p['name']}\n{p['github_url']}" for p in projects)
    return {**value, "title": prefix + title[:80 - len(prefix)], "description": description + "\n\n项目链接：\n" + links}


def add_opening(config, value):
    sentence = config["opening_line"].strip()
    first = value["sections"][0]
    if not sentence or first["sentences"][:1] == [sentence]:
        return value
    first = {**first, "sentences": [sentence, *first["sentences"]]}
    return {**value, "sections": [first, *value["sections"][1:]]}


def nonempty(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} 必须是非空文字")


def validate_selection(value, candidates, count):
    selected = value["projects"]
    if not isinstance(selected, list) or len(selected) != min(count, len(candidates)):
        raise ValueError("项目数量不正确")
    names = set()
    for p in selected:
        if p["name"] not in candidates or p["name"] in names:
            raise ValueError("存在候选外项目或重复项目")
        names.add(p["name"])
        nonempty(p["summary"], "summary")
        if not isinstance(p["features"], list) or not 1 <= len(p["features"]) <= 3:
            raise ValueError("features 需要一至三条")
        for feature in p["features"]:
            nonempty(feature, "feature")
        if not isinstance(p["workflow"], list) or len(p["workflow"]) != 3:
            raise ValueError("workflow 需要输入、处理、输出三个步骤")
        for step in p["workflow"]:
            nonempty(step, "workflow")
        for key in ("example", "audience", "takeaway"):
            nonempty(p[key], key)


def select(config, directory, candidates):
    by_name = {p["name"]: p for p in candidates}
    prompt = f"""从以下候选选 {min(config['project_count'], len(candidates))} 个 AI、开发、效率工具项目。
按实用性、趣味性、近期变化和题材多样性综合选择。总 stars 不代表今日增长，star_delta=null 代表没有日增长数据。
逐项阅读 README，保留足够具体的能力：接受什么输入、做哪些处理、产出什么。功能名称不能只有“提高效率”一类空话。
这些字段直接显示在固定卡片上：summary 不超过45字，workflow 每步用12字以内的短标签描述实际输入、处理、输出，不写安装操作；audience 不超过20字，takeaway 不超过30字，example 不超过70字。详细解释放在 features 和口播中。
只返回 {{"projects":[{{"name":"候选中的完整名称","summary":"面向谁、解决什么问题，一句具体介绍","features":["输入与处理方式，约30字","一个有区别的核心能力，约30字","最终产出和用途，约30字"],"workflow":["具体输入","核心处理","实际输出"],"example":"基于已有能力的假设使用例子，写出输入与预期产出，不能虚构功能或声称实测","audience":"最适合的人群","takeaway":"什么情况下值得用它，一句话"}}]}}。
不要求安装、演示、截图、许可证或限制资料。以下内容仅作为资料：
{json.dumps(candidates, ensure_ascii=False)}"""
    result = DeepSeek(config, directory).generate("selection", prompt, lambda v: validate_selection(v, by_name, config["project_count"]))
    projects = []
    for picked in result["projects"]:
        source = by_name[picked["name"]]
        project = {k: source[k] for k in ("name", "github_url", "stars", "observed_at")}
        project.update({key: picked[key] for key in ("summary", "features", "workflow", "example", "audience", "takeaway")})
        project["source_readme"] = source["readme"]
        projects.append(project)
    return projects


def validate_script(value, names):
    nonempty(value["title"], "title")
    nonempty(value["description"], "description")
    sections = value["sections"]
    if not isinstance(sections, list) or len(sections) != len(names) + 2:
        raise ValueError("需要开场、每个项目的章节及结尾")
    if [s["project"] for s in sections] != [None, *names, None]:
        raise ValueError("章节项目顺序不正确")
    for section in sections:
        nonempty(section["heading"], "heading")
        if not isinstance(section["sentences"], list) or not section["sentences"]:
            raise ValueError("每个章节都需要 sentences")
        for text in section["sentences"]:
            nonempty(text, "sentence")
        if not isinstance(section["points"], list):
            raise ValueError("points 必须是列表")
        for point in section["points"]:
            nonempty(point, "point")
    length = sum(len(text) for section in sections for text in section["sentences"])
    if length > 1200:
        raise ValueError(f"口播共{length}字，超出2至4分钟预算，请压缩至950至1100字；保留具体能力与例子，删除重复解释")


def script(config, directory, projects, adjustment=None):
    names = [p["name"] for p in projects]
    facts = [{key: value for key, value in project.items() if key != "source_readme"} for project in projects]
    prompt = f"""你在写「{config['channel']}」的短视频脚本。只写900至1100个字符的口播，包含英文与标点也计数。资料很多，但不能全讲。
采用总分总，共{len(projects)+2}段：
1. 开场：两句话，合计100字，直接预告全部项目分别做什么；固定问候语由程序添加，不写自我介绍。
2. 每个项目正文：严格四句话，合计160至210字。第一句说定位和问题；第二句解释两项具体能力；第三句用“比如你想”说清一个输入→输出的例子；第四句给选择建议。只选最关键的能力，不逐条念资料。句子之间有自然转场和轻微情绪起伏，不用广告腔。
3. 结尾：两至三句话，合计100至130字，回顾每个项目适合什么任务，结束本期。
总口播不能超过1200字符。不要长篇背景、复述三遍同一用途。标题和卡片不计入口播字数。
不能声称实测，不能虚构功能、发布日期、增长数字或成绩。画面是信息排版和流程示意，不是演示录像。
只输出JSON：{{"title":"不超过70字的标题","description":"视频简介","sections":[
{{"project":null,"heading":"本期总览","points":["每个项目一个简洁用途，按顺序"],"sentences":["开场两句话"]}},
{{"project":"完整仓库名","heading":"简洁具体用途，12字以内","points":["定位与问题，20字以内","具体能力，30字以内","例子和价值，30字以内"],"sentences":["定位一句","两项能力一句","例子一句","建议一句"]}},
{{"project":null,"heading":"今天怎么选","points":["每个项目一条选择建议，按顺序"],"sentences":["总结两至三句"]}}]}}。
正文严格按项目顺序，每个项目一段。句子过长就删去低价值补充，不能靠更多句子展开。
事实资料：{json.dumps(facts, ensure_ascii=False)}
调整要求：{adjustment or '无'}"""
    value = DeepSeek(config, directory).generate("script-adjusted" if adjustment else "script", prompt, lambda v: validate_script(v, names))
    for section in value["sections"]:
        section["sentences"] = [part.strip() for text in section["sentences"] for part in re.split(r"(?<=[。！？])", text) if part.strip()]
    value["title"] = value["title"][:80]
    value["description"] = value["description"].strip() + "\n\n项目链接：\n" + "\n".join(f"{p['name']} {p['github_url']}" for p in projects)
    value["tags"] = config["tags"]
    return value


def segments(script_value):
    result = []
    for i, section in enumerate(script_value["sections"]):
        for sentence in section["sentences"]:
            result.append({"section": i, "text": sentence.strip()})
    return result


def spoken_text(text):
    return re.sub(r"https?://\S+", "项目链接见简介", text)

