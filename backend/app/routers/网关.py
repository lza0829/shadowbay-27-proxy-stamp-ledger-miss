import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import 代理戳账 as _戳账
from app.modules.网关代理转发 import (
    口径们,
    有效态,
    代理当前态,
    认端侧指纹,
    认网关戳,
    转发校验,
)
from app.routers.核心 import 行, 落指令
from app.seed import 现在

api = APIRouter()


def _解析钟(时刻: str | None) -> str:
    """允许夹具注入测试钟；缺省取真实当前时。"""
    return 时刻 or 现在()


def _加时(起: str, 秒: int) -> str:
    t = datetime.strptime(起, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (t + timedelta(seconds=秒)).strftime("%Y-%m-%dT%H:%M:%SZ")


@api.get("/代理登记")
def 列代理(设备键: str | None = None):
    c = 连接()
    if 设备键:
        rows = c.execute(
            "SELECT * FROM 代理登记表 WHERE 设备键=? ORDER BY 登记序 DESC", (设备键,)
        ).fetchall()
    else:
        rows = c.execute("SELECT * FROM 代理登记表 ORDER BY 登记序 DESC").fetchall()
    c.close()
    return [行(r) for r in rows]


class 登记入(BaseModel):
    设备键: str
    网关键: str
    代理指纹: str
    有效期秒: int = 3600
    时刻: str | None = None


@api.post("/代理登记/登记")
def 登记代理(body: 登记入):
    if body.有效期秒 <= 0:
        raise HTTPException(400, "代理登记须含有效期，且有效期为正")
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    
    撞 = c.execute(
        "SELECT * FROM 代理登记表 WHERE 设备键=? AND 网关键=? AND 状态='有效'",
        (body.设备键, body.网关键),
    ).fetchone()
    if 撞:
        c.close()
        raise HTTPException(400, "该网关对该设备已有有效代理登记，请先撤销再重登")
    ts = _解析钟(body.时刻)
    代理键 = "PX-" + uuid.uuid4().hex[:10]
    失效时 = _加时(ts, body.有效期秒)
    登记序 = c.execute("SELECT COALESCE(MAX(登记序),0)+1 n FROM 代理登记表").fetchone()["n"]
    c.execute(
        "INSERT INTO 代理登记表(代理键,设备键,网关键,代理指纹,状态,生效时,失效时,登记时,登记序) "
        "VALUES(?,?,?,?,'有效',?,?,?,?)",
        (代理键, body.设备键, body.网关键, body.代理指纹, ts, 失效时, ts, 登记序),
    )
    c.commit()
    row = 行(c.execute("SELECT * FROM 代理登记表 WHERE 代理键=?", (代理键,)).fetchone())
    c.close()
    return {"ok": True, **row}


class 撤销入(BaseModel):
    代理键: str
    原因: str = "手工撤销"
    时刻: str | None = None


@api.post("/代理登记/撤销")
def 撤销代理(body: 撤销入):
    
    c = 连接()
    c.execute("BEGIN IMMEDIATE")
    row = c.execute("SELECT * FROM 代理登记表 WHERE 代理键=?", (body.代理键,)).fetchone()
    if not row:
        c.rollback()
        c.close()
        raise HTTPException(404, "代理登记不存在")
    ts = _解析钟(body.时刻)
    if row["状态"] == 有效态:
        c.execute(
            "UPDATE 代理登记表 SET 状态='失效', 撤销时=?, 撤销原因=? WHERE 代理键=?",
            (ts, body.原因, body.代理键),
        )
    c.commit()
    out = 行(c.execute("SELECT * FROM 代理登记表 WHERE 代理键=?", (body.代理键,)).fetchone())
    c.close()
    return {"ok": True, **out}


class 校验入(BaseModel):
    设备键: str
    网关键: str
    网关指纹: str
    端侧指纹: str
    口径: str = 认网关戳
    时刻: str | None = None


def _取登记(c, 设备键: str, 网关键: str):
    
    
    return c.execute(
        "SELECT * FROM 代理登记表 WHERE 设备键=? AND 网关键=? "
        "ORDER BY 登记序 DESC LIMIT 1",
        (设备键, 网关键),
    ).fetchone()


@api.post("/网关代理转发/校验")
def 转发校验端点(body: 校验入):
    if body.口径 not in 口径们:
        raise HTTPException(400, f"口径须为 {口径们} 之一")
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    登记 = _取登记(c, body.设备键, body.网关键)
    裁 = 转发校验(
        dict(设备), dict(登记) if 登记 else None,
        body.网关指纹, body.端侧指纹, body.口径, _解析钟(body.时刻),
    )
    c.close()
    return {
        "设备键": body.设备键,
        "网关键": body.网关键,
        "口径": body.口径,
        "在册指纹": 设备["凭证指纹"],
        "登记态": 代理当前态(dict(登记) if 登记 else None, _解析钟(body.时刻)),
        **裁,
    }


class 转发入(校验入):
    动作: str
    载荷: dict = Field(default_factory=dict)


@api.post("/网关代理转发/下发")
def 网关下发(body: 转发入):
    if body.口径 not in 口径们:
        raise HTTPException(400, f"口径须为 {口径们} 之一")
    c = 连接()
    try:
        c.execute("BEGIN IMMEDIATE")
        设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
        if not 设备:
            c.rollback()
            raise HTTPException(400, "设备不在册")
        ts = _解析钟(body.时刻)
        登记 = _取登记(c, body.设备键, body.网关键)
        裁 = 转发校验(
            dict(设备), dict(登记) if 登记 else None,
            body.网关指纹, body.端侧指纹, body.口径, ts,
        )
        if not 裁["valid"]:
            令号 = "CMD-" + uuid.uuid4().hex[:10]
            c.execute(
                "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,代理键,下发时,闭环时,说明) "
                "VALUES(?,?,?,?,'拒令',?,?,?,?,?)",
                (
                    令号, body.设备键, body.动作,
                    json.dumps(body.载荷, ensure_ascii=False),
                    body.端侧指纹, 裁["代理键"] or "", ts, ts,
                    f"[{body.口径}/{裁['受理侧']}] {裁['说明']}",
                ),
            )
            c.commit()
            return {
                "令号": 令号, "状态": "拒令", "valid": False,
                "受理侧": 裁["受理侧"], "代理键": 裁["代理键"],
                "口径": body.口径, "说明": 裁["说明"],
            }
        令号 = "CMD-" + uuid.uuid4().hex[:10]
        落 = 落指令(
            c, body.设备键, body.动作, body.载荷,
            body.端侧指纹, 裁["代理键"] or "", ts,
            前缀说明=f"[{body.口径}/{裁['受理侧']}] {裁['说明']}",
            令号=令号,
        )
        # 网关转发成功必须落代理戳：与转发回执、指令廊、设备册同票同一事务。
        # 戳为空即回滚整票，绝不允许「成功但戳空」（半截）。
        戳 = _戳账.落戳(
            c, 设备键=body.设备键, 网关实例=body.网关键,
            网关指纹=body.网关指纹, 代理键=裁["代理键"] or "",
            令号=落["令号"], 指纹=body.端侧指纹, 绑定标记="已绑定",
            戳时=ts, 说明=f"[{body.口径}] 网关转发成功落戳",
        )
        if not 戳.get("代理戳"):
            raise RuntimeError("网关转发成功但代理戳为空，整票回滚")
        _戳账.绑定设备(c, body.设备键, 戳)
        _戳账.登记网关实例(c, body.网关键, ts)
        c.commit()
        return {"valid": True, "口径": body.口径, "受理侧": 裁["受理侧"],
                "代理键": 裁["代理键"], "戳号": 戳["戳号"],
                "代理戳": 戳["代理戳"], "戳时": 戳["戳时"],
                "网关实例": body.网关键, **落}
    except HTTPException:
        raise
    except Exception as e:
        c.rollback()
        raise HTTPException(500, f"网关转发失败闭：{e}")
    finally:
        c.close()


class 演示入(BaseModel):
    设备键: str = "dev-gw-01"
    网关键: str = "gw-edge-09"
    网关旧指纹: str = "gfp-old"
    网关新指纹: str = "gfp-new"
    设备旧指纹: str = "fp-dev-old"
    设备新指纹: str = "fp-dev-new"
    有效期秒: int = 3600


@api.post("/演示/网关代理全流程")
def 网关代理全流程(body: 演示入):
    """登记代理 → 轮换设备指纹 → 经网关下发（双口径对照）→ 撤销重发 → 过期稳定拒令。

    全程使用注入测试钟，有效期内/外各裁决一次，同屏可对。
    """
    from app.routers.核心 import 写设备, 轮换凭证, 设备入, 轮换入

    b = body
    t0 = 现在()
    t1 = _加时(t0, 60)      
    t2 = _加时(t0, 120)     
    t3 = _加时(t0, 180)     
    t4 = _加时(t0, b.有效期秒 + 60)  

    写设备(设备入(设备键=b.设备键, 别名="网关后探针", 凭证指纹=b.设备旧指纹))
    
    c = 连接()
    c.execute("UPDATE 设备册 SET 在线='在线' WHERE 设备键=?", (b.设备键,))
    
    c.execute(
        "UPDATE 代理登记表 SET 状态='失效', 撤销时=?, 撤销原因='全流程重跑清理' "
        "WHERE 设备键=? AND 网关键 IN (?, 'gw-edge-ttl') AND 状态='有效'",
        (t0, b.设备键, b.网关键),
    )
    c.commit()
    c.close()

    登记 = 登记代理(登记入(
        设备键=b.设备键, 网关键=b.网关键, 代理指纹=b.网关旧指纹,
        有效期秒=b.有效期秒, 时刻=t0,
    ))
    代理键 = 登记["代理键"]

    轮 = 轮换凭证(轮换入(设备键=b.设备键, 新指纹=b.设备新指纹, 代理键=代理键, 时刻=t1))

    def 下发(口径, 时刻, 网关指纹=None, 网关键=None):
        return 网关下发(转发入(
            设备键=b.设备键, 网关键=网关键 or b.网关键,
            网关指纹=b.网关旧指纹 if 网关指纹 is None else 网关指纹,
            端侧指纹=b.设备旧指纹, 口径=口径, 时刻=时刻,
            动作="读配置", 载荷={"via": "gateway"},
        ))

    对照 = []
    for 口径 in (认网关戳, 认端侧指纹):
        r = 下发(口径, t2)
        对照.append({
            "场景": "轮换后经网关下发（代理有效期内）",
            "口径": 口径,
            "时刻": t2,
            "代理键": r["代理键"],
            "受理侧": r["受理侧"],
            "令状态": r["状态"],
            "valid": r["valid"],
            "令号": r["令号"],
            "说明": r["说明"],
        })

    
    冒充 = 网关下发(转发入(
        设备键=b.设备键, 网关键="gw-ghost-99", 网关指纹=b.网关旧指纹,
        端侧指纹=b.设备新指纹, 口径=认网关戳, 时刻=t2,
        动作="探活", 载荷={},
    ))

    
    撤销 = 撤销代理(撤销入(代理键=代理键, 原因="演练撤销", 时刻=t3))
    撤销后 = []
    for 口径 in (认网关戳, 认端侧指纹):
        r = 下发(口径, t3)
        撤销后.append({
            "场景": "撤销代理后重发（尚在原有效期内）",
            "口径": 口径,
            "时刻": t3,
            "代理键": r["代理键"],
            "受理侧": r["受理侧"],
            "令状态": r["状态"],
            "valid": r["valid"],
            "令号": r["令号"],
            "说明": r["说明"],
        })

    
    短登 = 登记代理(登记入(
        设备键=b.设备键, 网关键="gw-edge-ttl", 代理指纹="gfp-ttl",
        有效期秒=60, 时刻=t0,
    ))
    过期后 = []
    for 口径 in (认网关戳, 认端侧指纹):
        r = 网关下发(转发入(
            设备键=b.设备键, 网关键="gw-edge-ttl", 网关指纹="gfp-ttl",
            端侧指纹=b.设备新指纹, 口径=口径, 时刻=t4,
            动作="读配置", 载荷={},
        ))
        过期后.append({
            "场景": "代理过期后再经网关（未撤销，自然到期）",
            "口径": 口径,
            "时刻": t4,
            "代理键": r["代理键"],
            "受理侧": r["受理侧"],
            "令状态": r["状态"],
            "valid": r["valid"],
            "令号": r["令号"],
            "说明": r["说明"],
        })

    
    过期撤销 = 撤销代理(撤销入(代理键=短登["代理键"], 原因="过期后补撤销", 时刻=t4))
    过期撤销后 = []
    for 口径 in (认网关戳, 认端侧指纹):
        r = 网关下发(转发入(
            设备键=b.设备键, 网关键="gw-edge-ttl", 网关指纹="gfp-ttl",
            端侧指纹=b.设备新指纹, 口径=口径, 时刻=t4,
            动作="读配置", 载荷={},
        ))
        过期撤销后.append({
            "场景": "有效期外撤销后再经网关",
            "口径": 口径,
            "时刻": t4,
            "代理键": r["代理键"],
            "受理侧": r["受理侧"],
            "令状态": r["状态"],
            "valid": r["valid"],
            "令号": r["令号"],
            "说明": r["说明"],
        })

    return {
        "ok": True,
        "设备键": b.设备键,
        "时间线": {"登记": t0, "轮换": t1, "有效期内下发": t2, "撤销": t3, "过期钟": t4},
        "登记": 登记,
        "轮换": 轮,
        "对照": 对照,
        "冒充拒令": {"代理键": 冒充["代理键"], "受理侧": 冒充["受理侧"],
                  "令状态": 冒充["状态"], "valid": 冒充["valid"], "说明": 冒充["说明"]},
        "撤销": 撤销,
        "撤销夹具": 撤销后,
        "短有效期登记": 短登,
        "过期夹具": 过期后,
        "过期撤销": 过期撤销,
        "有效期外撤销夹具": 过期撤销后,
    }
