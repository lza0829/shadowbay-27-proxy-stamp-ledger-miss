"""代理戳核证与直连对照端点（nn27）。

只读核证：设备键、网关实例、豁免票有无、valid。
写端点只做演示/运维动作：有效期策略、删戳、网关实例下线、连全流程。
"""

import threading
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import 连接
from app.modules import 代理戳账 as _戳
from app.routers.核心 import 上报入, 写上报, 写期望, 期望入, 行, 写设备, 下发指令, 指令入, 设备入, 落指令
from app.seed import 现在

api = APIRouter()


class 策略入(BaseModel):
    有效期秒: int


@api.get("/代理戳/策略")
def 取策略():
    c = 连接()
    try:
        return {"有效期秒": _戳.策略读取(c)}
    finally:
        c.close()


@api.post("/代理戳/策略")
def 写策略(body: 策略入):
    if body.有效期秒 <= 0:
        raise HTTPException(400, "有效期秒须为正")
    c = 连接()
    try:
        _戳.策略写入(c, body.有效期秒)
        c.commit()
        return {"ok": True, "有效期秒": body.有效期秒}
    finally:
        c.close()


@api.get("/代理戳")
def 列戳(设备键: str | None = None):
    c = 连接()
    try:
        if 设备键:
            rows = c.execute(
                "SELECT * FROM 代理戳账表 WHERE 设备键=? ORDER BY 编号 DESC",
                (设备键,),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM 代理戳账表 ORDER BY 编号 DESC LIMIT 200"
            ).fetchall()
        return [行(r) for r in rows]
    finally:
        c.close()


class 删戳入(BaseModel):
    戳号: str


@api.post("/代理戳/删除")
def 删戳(body: 删戳入):
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    try:
        果 = _戳.删除戳(c, body.戳号)
        c.commit()
        if not 果["ok"]:
            raise HTTPException(404, "戳不存在")
        return 果
    finally:
        c.close()


class 豁免入(BaseModel):
    设备键: str
    网关键: str
    豁免票: str
    指纹: str = ""
    有效期秒: int | None = None
    时刻: str | None = None


@api.post("/代理戳/豁免")
def 发豁免票(body: 豁免入):
    """豁免票也落在代理戳表同一张表、走同一道闸，不另开第二正确性。"""
    if not body.豁免票:
        raise HTTPException(400, "豁免票不得为空")
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    try:
        设备 = c.execute(
            "SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)
        ).fetchone()
        if not 设备:
            c.rollback()
            raise HTTPException(400, "设备不在册")
        戳 = _戳.落戳(
            c, 设备键=body.设备键, 网关实例=body.网关键,
            豁免票=body.豁免票, 指纹=body.指纹,
            戳时=body.时刻 or 现在(), 有效期秒=body.有效期秒,
            说明=f"[豁免] {body.豁免票}",
        )
        c.commit()
        return {
            "ok": True, "戳号": 戳["戳号"], "代理戳": 戳["代理戳"],
            "豁免票": 戳["豁免票"], "网关实例": 戳["网关实例"],
            "直连指纹摘要": 戳["直连指纹摘要"],
            "有效期秒": 戳["有效期秒"], "失效时": 戳["失效时"],
        }
    finally:
        c.close()


@api.get("/直连回执")
def 列回执(设备键: str | None = None):
    c = 连接()
    try:
        if 设备键:
            rows = c.execute(
                "SELECT * FROM 直连回执表 WHERE 设备键=? ORDER BY 时刻 DESC LIMIT 80",
                (设备键,),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM 直连回执表 ORDER BY 时刻 DESC LIMIT 80"
            ).fetchall()
        return [行(r) for r in rows]
    finally:
        c.close()


@api.get("/网关实例")
def 列网关实例():
    c = 连接()
    try:
        return [行(r) for r in c.execute(
            "SELECT * FROM 网关实例表 ORDER BY 网关键"
        ).fetchall()]
    finally:
        c.close()


class 下线入(BaseModel):
    网关键: str
    时刻: str | None = None


@api.post("/网关实例/下线")
def 网关下线(body: 下线入):
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    try:
        try:
            果 = _戳.网关实例下线(c, body.网关键, body.时刻)
        except KeyError:
            c.rollback()
            raise HTTPException(404, "网关实例不存在")
        c.commit()
        return 果
    finally:
        c.close()


@api.get("/设备册/绑定")
def 设备绑定(设备键: str):
    """设备册抽屉：绑定标记 + 链到的代理戳详情（链戳号，不复制戳摘要）。"""
    c = 连接()
    try:
        设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchone()
        if not 设备:
            raise HTTPException(404, "设备不在册")
        设备 = dict(设备)
        绑 = 设备.get("绑定戳号", "")
        戳 = 行(c.execute(
            "SELECT * FROM 代理戳账表 WHERE 戳号=? OR (设备键=? AND 戳号!='') "
            "ORDER BY 编号 DESC LIMIT 1",
            (绑, 设备键),
        ).fetchone())
        票 = 行(c.execute(
            "SELECT * FROM 代理戳账表 WHERE 设备键=? AND 豁免票!='' "
            "ORDER BY 编号 DESC LIMIT 1",
            (设备键,),
        ).fetchone())
        戳在 = bool(c.execute(
            "SELECT 1 FROM 代理戳账表 WHERE 戳号=?", (绑,)
        ).fetchone()) if 绑 else False
        回执 = [行(r) for r in c.execute(
            "SELECT * FROM 直连回执表 WHERE 设备键=? ORDER BY 时刻 DESC LIMIT 10",
            (设备键,),
        ).fetchall()]
        return {
            "设备键": 设备键,
            "别名": 设备.get("别名", ""),
            "网关绑定": 设备.get("网关绑定", ""),
            "绑定戳号": 绑,
            "绑定戳在册": 戳在,
            # 网关实例/代理键/绑定时刻一律从戳行派生，不读设备册副本（禁止双写）。
            "网关实例": (戳 or {}).get("网关实例", ""),
            "代理键": (戳 or {}).get("代理键", ""),
            "绑定时刻": (戳 or {}).get("戳时", ""),
            "戳详情": 戳,
            "豁免票详情": 票,
            "直连回执": 回执,
            "只读": True,
            "双写": False,
            "臂": "代理戳表",
        }
    finally:
        c.close()


# ---- 全流程夹具：绑定成功 → 删戳 → 直连再下发 → 豁免对照 → 并发 ----


class 演示入(BaseModel):
    绑定设备键: str = "dev-27-bind"
    非绑定设备键: str = "dev-27-free"
    网关键: str = "gw-27-edge"
    网关指纹: str = "gfp-27"
    设备指纹: str = "fp-27"
    豁免票: str = "EX-27-票"
    时刻: str | None = None


def _落网关成功(c, 设备键, 网关键, 网关指纹, 设备指纹, 代理键, ts) -> dict:
    """同票：指令廊送达 + 代理戳 + 设备册绑定，一事务内完成。"""
    令号 = "CMD-" + uuid.uuid4().hex[:10]
    落 = 落指令(c, 设备键, "读配置", {"via": "gateway"}, 设备指纹,
                代理键, ts, 前缀说明="[认网关戳/网关] 代理登记有效",
                令号=令号)
    戳 = _戳.落戳(c, 设备键=设备键, 网关实例=网关键, 网关指纹=网关指纹,
                   代理键=代理键, 令号=落["令号"], 指纹=设备指纹,
                   戳时=ts, 说明="[认网关戳] 网关转发成功落戳")
    _戳.绑定设备(c, 设备键, 戳)
    _戳.登记网关实例(c, 网关键, ts)
    return {"令号": 落["令号"], "状态": 落["状态"], "戳号": 戳["戳号"],
            "代理戳": 戳["代理戳"], "戳时": 戳["戳时"],
            "网关实例": 网关键, "设备键": 设备键}


@api.post("/演示/代理戳直连全流程")
def 代理戳直连全流程(body: 演示入):
    """绑定直连负例 + 非绑定正例 + 删戳可区分 + 豁免对照 + 并发抢锁。"""
    from app.routers.核心 import 写期望, 期望入

    t0 = body.时刻 or 现在()
    for 键, 别名 in ((body.绑定设备键, "绑定直连探针"), (body.非绑定设备键, "非绑定对照")):
        写设备(设备入(设备键=键, 别名=别名, 凭证指纹=body.设备指纹))
        写期望(期望入(设备键=键, 期望载荷={"mode": "edge"}))

    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    # 清理重跑痕迹（不删设备册绑定标记，只重置本次演示设备）
    c.execute("DELETE FROM 代理戳账表 WHERE 设备键 IN (?, ?)",
              (body.绑定设备键, body.非绑定设备键))
    c.execute("UPDATE 设备册 SET 网关绑定='', 绑定戳号='' WHERE 设备键 IN (?, ?)",
              (body.绑定设备键, body.非绑定设备键))
    c.commit()
    c.close()

    # 1) 网关绑定成功：必须有非空代理戳
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    绑 = _落网关成功(c, body.绑定设备键, body.网关键, body.网关指纹,
                  body.设备指纹, "PX-27-DEMO", t0)
    c.commit()
    c.close()
    戳号 = 绑["戳号"]

    检 = 连接()
    try:
        绑后 = _戳.查现场(检, body.绑定设备键)["条目"][0]
    finally:
        检.close()

    # 2) 绑定设备直连下发：成功，且消化戳
    直连绑 = 下发指令(指令入(设备键=body.绑定设备键, 动作="直连下发",
                             载荷={"via": "direct"}, 时刻=t0))

    # 3) 删戳 → 直连再下发：必须失败、不新增廊行、回执引用缺失戳编号
    前廊 = 连接()
    前数 = 前廊.execute(
        "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=?", (body.绑定设备键,)
    ).fetchone()["n"]
    前廊.close()
    删 = 删戳(删戳入(戳号=戳号))
    删后 = 下发指令(指令入(设备键=body.绑定设备键, 动作="删戳后直连",
                           载荷={}, 时刻=t0))
    后廊 = 连接()
    后数 = 后廊.execute(
        "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=?", (body.绑定设备键,)
    ).fetchone()["n"]
    后回执 = 后廊.execute(
        "SELECT COUNT(*) n FROM 直连回执表 WHERE 设备键=? AND 缺失戳编号=?",
        (body.绑定设备键, 戳号),
    ).fetchone()["n"]
    后廊.close()

    # 4) 豁免对照：删戳后带豁免票直连仍可放行，但票面审计优先
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    票 = _戳.落戳(c, 设备键=body.绑定设备键, 网关实例=body.网关键,
                   豁免票=body.豁免票, 指纹=body.设备指纹, 戳时=t0,
                   说明="豁免票直连审计")
    c.commit()
    c.close()
    豁免放行 = 下发指令(指令入(设备键=body.绑定设备键, 动作="豁免直连",
                               载荷={}, 豁免票=body.豁免票, 时刻=t0))
    豁免错票 = 下发指令(指令入(设备键=body.绑定设备键, 动作="错豁免票",
                               载荷={}, 豁免票="EX-27-不存在", 时刻=t0))
    审计连接 = 连接()
    try:
        豁免审计 = _戳.查现场(审计连接, body.绑定设备键)["条目"][0]["豁免审计"]
    finally:
        审计连接.close()

    # 5) 非绑定设备直连：免误伤（不受代理戳约束）
    非绑 = 下发指令(指令入(设备键=body.非绑定设备键, 动作="非绑定直连",
                           载荷={}, 时刻=t0))
    非绑上报 = 写上报(上报入(设备键=body.非绑定设备键,
                          上报载荷={"mode": "edge"}))

    # 6) 网关与直连抢锁：同时下发，禁止双廊行/戳空
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    _戳.落戳(c, 设备键=body.绑定设备键, 网关实例=body.网关键,
              网关指纹=body.网关指纹, 指纹=body.设备指纹, 戳时=t0,
              说明="并发前补戳")
    c.commit()
    c.close()
    结果 = []
    锁 = threading.Lock()

    def 直连线程():
        r = 下发指令(指令入(设备键=body.绑定设备键, 动作="并发直连",
                            载荷={}, 时刻=t0))
        with 锁:
            结果.append({"路": "直连", **r})

    def 网关线程():
        # 直接复用同票写入路径
        cc = 连接()
        cc.execute("BEGIN IMMEDIATE")
        try:
            r = _落网关成功(cc, body.绑定设备键, body.网关键, body.网关指纹,
                         body.设备指纹, "PX-27-RACE", t0)
            cc.commit()
        finally:
            cc.close()
        with 锁:
            结果.append({"路": "网关", **r})

    ts = [threading.Thread(target=直连线程), threading.Thread(target=网关线程)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    cc = 连接()
    戳空 = cc.execute(
        "SELECT COUNT(*) n FROM 代理戳账表 WHERE 设备键=? AND 代理戳=''",
        (body.绑定设备键,),
    ).fetchone()["n"]
    令数 = cc.execute(
        "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=? AND 动作 LIKE '并发%'",
        (body.绑定设备键,),
    ).fetchone()["n"]
    并发后戳 = [行(r) for r in cc.execute(
        "SELECT 戳号,代理戳,令号 FROM 代理戳账表 WHERE 设备键=? AND 令号!=''",
        (body.绑定设备键,),
    ).fetchall()]
    cc.close()

    # 7) 网关实例下线不得清空绑定标记
    下线 = 连接()
    下线.execute("BEGIN IMMEDIATE")
    下线果 = _戳.网关实例下线(下线, body.网关键, t0)
    下线.commit()
    下线.close()
    验 = 连接()
    绑保留 = _戳.查现场(验, body.绑定设备键)["条目"][0]
    验.close()

    return {
        "ok": True,
        "绑定设备键": body.绑定设备键,
        "非绑定设备键": body.非绑定设备键,
        "网关键": body.网关键,
        "网关绑定成功": 绑,
        "绑后核证": 绑后,
        "直连放行（绑定）": 直连绑,
        "删戳": 删,
        "删戳后直连": 删后,
        "删戳后廊行": {"前": 前数, "后": 后数, "新增": 后数 - 前数,
                    "回执引用缺失戳编号": 后回执},
        "豁免票": 票,
        "豁免放行": 豁免放行,
        "错豁免票": 豁免错票,
        "豁免审计": 豁免审计,
        "非绑定直连": 非绑,
        "非绑定上报": 非绑上报,
        "并发": {
            "结果": 结果,
            "戳空行": 戳空,
            "并发令数": 令数,
            "戳": 并发后戳,
        },
        "网关下线": 下线果,
        "下线后绑定标记": 绑保留.get("网关绑定", ""),
        "下线后绑定戳号": 绑保留.get("绑定戳号", ""),
        "下线后valid": 绑保留.get("valid"),
    }
