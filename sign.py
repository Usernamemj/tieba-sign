import asyncio, os, sys
import aiotieba as tb

BDUSS = os.environ.get("BDUSS", "").strip()

def items(res):
    objs = getattr(res, "objs", None)
    return list(objs) if objs is not None else list(res)

async def main():
    if not BDUSS:
        sys.exit("没有读取到 BDUSS，检查 Secrets 里有没有配置")
    ok = fail = 0
    async with tb.Client(BDUSS) as client:
        me = await client.get_self_info()
        print(f"账号：{me.show_name}（{me.user_name}）等级 {me.level}\n")
        followed = items(await client.get_self_follow_forums())
        print(f"关注了 {len(followed)} 个吧\n")
        for f in followed:
            fname = getattr(f, "fname", None) or getattr(f, "forum_name", "")
            if not fname:
                continue
            try:
                res = await client.sign_forum(fname)
                good = bool(res) and getattr(res, "err", 0) in (0, None)
            except Exception as e:
                good = False
                print(f"  {fname}：异常 {e}")
            else:
                print(f"  {fname}：{'签到成功' if good else '失败'}")
            ok += 1 if good else 0
            fail += 0 if good else 1
            await asyncio.sleep(2.5)
    print(f"\n完成：成功 {ok}，失败 {fail}")
    if ok == 0 and fail > 0:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
