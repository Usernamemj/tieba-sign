#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""贴吧每日签到。BDUSS 从环境变量读取，绝不写进代码。"""

import asyncio
import os
import sys

import aiotieba as tb

BDUSS = os.environ.get("BDUSS", "").strip()


def objs(res):
    o = getattr(res, "objs", None)
    return list(o) if o is not None else list(res)


async def fetch_followed(client):
    """翻页取回全部关注的吧"""
    found = {}
    pn = 1
    while True:
        res = await client.get_self_follow_forums(pn, rn=200)
        err = getattr(res, "err", None)
        if err:
            print(f"读取关注列表失败（第 {pn} 页）：{err}")
            break
        page = objs(res)
        for f in page:
            found[f.fid] = f
        if not getattr(res, "has_more", False) or not page:
            break
        pn += 1
        await asyncio.sleep(1)
    return list(found.values())


async def main():
    if not BDUSS:
        sys.exit("没有读取到 BDUSS，检查仓库 Secrets 里有没有配置")

    ok = fail = skip = 0
    async with tb.Client(BDUSS) as client:
        try:
            me = await client.get_self_info()
        except Exception as e:
            sys.exit(f"取账号信息失败，BDUSS 可能已失效：{e}")
        if getattr(me, "err", None):
            sys.exit(f"登录失败，BDUSS 可能已失效：{me.err}")
        print(f"账号：{me.show_name}（{me.user_name}）成长等级 {me.glevel}\n")

        followed = await fetch_followed(client)
        print(f"关注了 {len(followed)} 个吧\n")

        for f in followed:
            fname = f.fname
            if f.is_signed:
                print(f"  {fname}：今天已签过，跳过")
                skip += 1
                continue
            res = await client.sign_forum(fname)
            if res:
                print(f"  {fname}：签到成功")
                ok += 1
            else:
                print(f"  {fname}：失败 {getattr(res, 'err', '') or ''}")
                fail += 1
            await asyncio.sleep(2)  # 别猛刷，慢一点像人

    print(f"\n完成：成功 {ok}，跳过 {skip}，失败 {fail}")
    if fail and ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
