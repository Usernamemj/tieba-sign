#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每天逛一次指定贴吧，挑几条有信息量的帖子整理成学习笔记。"""

import asyncio
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiotieba as tb

BDUSS = os.environ.get("BDUSS", "").strip()
API_KEY = os.environ.get("LLM_API_KEY", "").strip()
BASE_URL = (os.environ.get("LLM_BASE_URL") or "https://open.bigmodel.cn/api/paas/v4").rstrip("/")
MODEL = (os.environ.get("LLM_MODEL") or "glm-4-flash").strip()

FORUMS = [x.strip() for x in (os.environ.get("LEARN_FORUMS") or "火影忍者手游吧").split(",") if x.strip()]
MAX_THREADS_PER_FORUM = 40
MAX_ITEMS = 15
MAX_AGE_HOURS = 72
MAX_POST_CHARS = 600

TZ = timezone(timedelta(hours=8))
STATE_FILE = Path("state/learn.json")
NOTES_DIR = Path("notes")

SKIP_WORDS = ("抽奖", "福利", "广告", "代练", "出号", "收号", "交易", "招聘", "加群", "私聊", "兼职", "免费领")

PROMPT = """你在帮一个叫「大肥鱼」的 AI 做学习笔记。下面是「{forum}」最近的帖子。

挑出 3 到 {max_items} 条最有信息量的，标准是：新手能学到东西、有明确结论、或者是大家反复讨论的机制/技巧/版本变化。
灌水、纯情绪、求资源、吵架、广告的一律不要。

每条输出：标题（原样）、一句话摘要（40 字内）、值得记的点（60 字内）。
如果内容属于个人观点或未经证实，在「备注」里标出来；属于明确事实就不写备注。

只输出 JSON：
{{"items":[{{"title":"","summary":"","point":"","note":""}}]}}

帖子列表：
{threads}
"""


def objs(res):
    o = getattr(res, "objs", None)
    return list(o) if o is not None else list(res)


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text("utf-8"))
        except Exception:
            pass
    return {"seen": []}


def save_state(state):
    STATE_FILE.parent.mkdir(exist_ok=True)
    state["seen"] = state["seen"][-2000:]
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")


def llm(system, user):
    payload = json.dumps(
        {
            "model": MODEL,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.4,
            "max_tokens": 1200,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]


def parse_items(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return []
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return []
    out = []
    for it in obj.get("items", []):
        title = str(it.get("title", "")).strip()
        summary = str(it.get("summary", "")).strip()
        point = str(it.get("point", "")).strip()
        note = str(it.get("note", "")).strip()
        if title and (summary or point):
            out.append({"title": title, "summary": summary, "point": point, "note": note})
    return out[:MAX_ITEMS]


async def main():
    if not BDUSS:
        sys.exit("缺 BDUSS")
    if not API_KEY:
        sys.exit("缺 LLM_API_KEY")

    now = datetime.now(TZ)
    state = load_state()
    seen = set(state["seen"])
    lines = [f"# {now.strftime('%Y-%m-%d')} 贴吧学习笔记", ""]
    total = 0

    async with tb.Client(BDUSS) as client:
        try:
            me = await client.get_self_info()
        except Exception as e:
            sys.exit(f"登录失败：{e}")
        print(f"账号：{me.show_name}")

        for forum in FORUMS:
            try:
                res = await client.get_threads(forum, 1, rn=MAX_THREADS_PER_FORUM)
            except Exception as e:
                print(f"[{forum}] 读帖失败：{e}")
                continue
            if getattr(res, "err", None):
                print(f"[{forum}] 读帖失败：{res.err}")
                continue

            picked = []
            for t in objs(res):
                if t.is_top or t.is_good or t.is_hide or t.is_share:
                    continue
                if now.timestamp() - t.create_time > MAX_AGE_HOURS * 3600:
                    continue
                if str(t.tid) in seen:
                    continue
                title = (t.title or "").strip()
                if len(title) < 6:
                    continue
                if any(w in title for w in SKIP_WORDS):
                    continue
                text = (t.text or "").strip().replace("\n", " ")
                picked.append((t, title, text[:MAX_POST_CHARS]))

            if not picked:
                print(f"[{forum}] 没有新帖")
                continue

            picked = picked[:20]
            listing = "\n\n".join(
                f"【{i + 1}】{title}\n{body[:300]}" for i, (_, title, body) in enumerate(picked)
            )
            prompt = PROMPT.format(forum=forum, max_items=MAX_ITEMS, threads=listing)

            try:
                raw = llm("你是一个严谨的信息整理助手，只输出 JSON。", prompt)
            except Exception as e:
                print(f"[{forum}] 模型调用失败：{e}")
                continue

            items = parse_items(raw)
            if not items:
                print(f"[{forum}] 模型没有挑出内容")
                for t, _, _ in picked:
                    seen.add(str(t.tid))
                continue

            lines.append(f"## {forum}")
            lines.append("")
            for i, it in enumerate(items, 1):
                host = next((t for t, title, _ in picked if title == it["title"]), None)
                link = f"https://tieba.baidu.com/p/{host.tid}" if host else ""
                lines.append(f"### {i}. {it['title']}")
                if it["summary"]:
                    lines.append(f"- 摘要：{it['summary']}")
                if it["point"]:
                    lines.append(f"- 值得记：{it['point']}")
                if it["note"]:
                    lines.append(f"- 备注：{it['note']}")
                if link:
                    lines.append(f"- 原帖：{link}")
                lines.append("")
                total += 1
                if host:
                    seen.add(str(host.tid))

            for t, _, _ in picked:
                seen.add(str(t.tid))

    if total == 0:
        print("今天没整理出内容，不写文件。")
        state["seen"] = list(seen)
        save_state(state)
        return

    NOTES_DIR.mkdir(exist_ok=True)
    out = NOTES_DIR / f"{now.strftime('%Y-%m-%d')}.md"
    out.write_text("\n".join(lines).strip() + "\n", "utf-8")
    state["seen"] = list(seen)
    save_state(state)
    print(f"写入 {out}，共 {total} 条")


if __name__ == "__main__":
    asyncio.run(main())
