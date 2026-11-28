"""代理戳账 · 网关绑定成功后落戳，直连旁路必须消化戳。

证据只存一处：代理戳表（戳号 / 设备键 / 网关实例 / 代理戳 / 绑定标记 /
豁免票 / 有效期 / 消费审计）。设备册只记「网关绑定 + 绑定戳号」这个链，
不复制戳摘要——即禁止戳表与册字段双写。

直连鉴权只读本表：
  - 非绑定设备：直连不受代理戳约束（对照免误伤）；
  - 绑定设备：必须有本设备自己的、未过期、非空的代理戳，否则缺戳失败，
    失败回执引用缺失戳编号，且不落指令廊；
  - 邻设备的戳不能串用；
  - 豁免票也落在同一张表里，仍走同一道闸，不另开第二正确性。
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone

表名_ = "代理戳账表"
缺省有效期秒 = 3600
策略键 = "代理戳有效期秒"

建表语句 = """
CREATE TABLE IF NOT EXISTS 代理戳账表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  戳号 TEXT NOT NULL DEFAULT '',
  设备键 TEXT NOT NULL,
  网关实例 TEXT NOT NULL DEFAULT '',
  代理戳 TEXT NOT NULL DEFAULT '',
  绑定标记 TEXT NOT NULL DEFAULT '',
  豁免票 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '有效',
  令号 TEXT NOT NULL DEFAULT '',
  代理键 TEXT NOT NULL DEFAULT '',
  网关指纹摘要 TEXT NOT NULL DEFAULT '',
  直连指纹摘要 TEXT NOT NULL DEFAULT '',
  有效期秒 INTEGER NOT NULL DEFAULT 0,
  生效时 TEXT NOT NULL DEFAULT '',
  失效时 TEXT NOT NULL DEFAULT '',
  戳时 TEXT NOT NULL DEFAULT '',
  首用令号 TEXT NOT NULL DEFAULT '',
  消费次数 INTEGER NOT NULL DEFAULT 0,
  最近消费时 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT '',
  时刻 TEXT NOT NULL DEFAULT '',
  载荷 TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS 网关实例表 (
  网关键 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '在线',
  上线时 TEXT NOT NULL DEFAULT '',
  下线时 TEXT NOT NULL DEFAULT '',
  最近转发时 TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS 直连回执表 (
  回执号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  动作 TEXT NOT NULL DEFAULT '',
  时刻 TEXT NOT NULL,
  结果 TEXT NOT NULL DEFAULT '拒',
  缺失戳编号 TEXT NOT NULL DEFAULT '',
  原戳号 TEXT NOT NULL DEFAULT '',
  指纹摘要 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS 配置表 (
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL DEFAULT ''
);
"""


def 表名() -> str:
    return 表名_


def _现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _加时(起: str, 秒: int) -> str:
    t = datetime.strptime(起, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (t + timedelta(seconds=int(秒))).strftime("%Y-%m-%dT%H:%M:%SZ")


def _摘要(值) -> str:
    return hashlib.sha256(str(值 or "").encode("utf-8")).hexdigest()[:24]


def _网关戳(设备键: str, 网关实例: str, 网关指纹摘要: str, 令号: str, 代理键: str) -> str:
    raw = f"GW|{设备键}|{网关实例}|{网关指纹摘要}|{令号}|{代理键}"
    return "SG-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _豁免戳(设备键: str, 网关实例: str, 豁免票: str, 指纹摘要: str) -> str:
    raw = f"EX|{设备键}|{网关实例}|{豁免票}|{指纹摘要}"
    return "SG-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def 初始化(conn) -> None:
    conn.executescript(建表语句)
    # 旧快照里 代理戳账表 只有最小列；按需补齐，不做破坏性迁移。
    已有 = {r["name"] for r in conn.execute("PRAGMA table_info(代理戳账表)").fetchall()}
    for 列, 声明 in (
        ("戳号", "TEXT NOT NULL DEFAULT ''"),
        ("设备键", "TEXT NOT NULL DEFAULT ''"),
        ("网关实例", "TEXT NOT NULL DEFAULT ''"),
        ("代理戳", "TEXT NOT NULL DEFAULT ''"),
        ("绑定标记", "TEXT NOT NULL DEFAULT ''"),
        ("豁免票", "TEXT NOT NULL DEFAULT ''"),
        ("状态", "TEXT NOT NULL DEFAULT '有效'"),
        ("令号", "TEXT NOT NULL DEFAULT ''"),
        ("代理键", "TEXT NOT NULL DEFAULT ''"),
        ("网关指纹摘要", "TEXT NOT NULL DEFAULT ''"),
        ("直连指纹摘要", "TEXT NOT NULL DEFAULT ''"),
        ("有效期秒", "INTEGER NOT NULL DEFAULT 0"),
        ("生效时", "TEXT NOT NULL DEFAULT ''"),
        ("失效时", "TEXT NOT NULL DEFAULT ''"),
        ("戳时", "TEXT NOT NULL DEFAULT ''"),
        ("首用令号", "TEXT NOT NULL DEFAULT ''"),
        ("消费次数", "INTEGER NOT NULL DEFAULT 0"),
        ("最近消费时", "TEXT NOT NULL DEFAULT ''"),
        ("说明", "TEXT NOT NULL DEFAULT ''"),
        ("时刻", "TEXT NOT NULL DEFAULT ''"),
        ("载荷", "TEXT NOT NULL DEFAULT '{}'"),
    ):
        if 列 not in 已有:
            conn.execute(f"ALTER TABLE 代理戳账表 ADD COLUMN {列} {声明}")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS 代理戳账表_戳号唯一 "
        "ON 代理戳账表(戳号) WHERE 戳号 != ''"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS 代理戳账表_设备 ON 代理戳账表(设备键)"
    )


def 策略读取(conn=None) -> int:
    """代理戳有效期秒数：库内配置优先，其次环境，最后缺省。"""
    if conn is not None:
        try:
            row = conn.execute(
                "SELECT 值 FROM 配置表 WHERE 键=?", (策略键,)
            ).fetchone()
            if row is not None:
                值 = str(row["值"] if hasattr(row, "keys") else row[0])
                if 值.isdigit() and int(值) > 0:
                    return int(值)
        except Exception:
            pass
    raw = os.environ.get(策略键, "")
    if str(raw).isdigit() and int(raw) > 0:
        return int(raw)
    return 缺省有效期秒


def 策略写入(conn, 秒: int) -> dict:
    秒 = int(秒)
    if 秒 <= 0:
        raise ValueError("代理戳有效期秒须为正")
    conn.execute(
        "INSERT INTO 配置表(键, 值) VALUES(?, ?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (策略键, str(秒)),
    )
    return {"ok": True, "有效期秒": 秒}


def 落戳(conn, 设备键: str, 网关实例: str, 网关指纹: str = "",
         代理键: str = "", 令号: str = "", 指纹: str = "",
         绑定标记: str = "已绑定", 豁免票: str = "",
         戳时: str | None = None, 有效期秒: int | None = None,
         说明: str = "") -> dict:
    """落一行代理戳；网关成功路径必须得到非空代理戳，否则抛错阻断整票。"""
    if not 设备键:
        raise ValueError("代理戳必须带设备键")
    戳时 = 戳时 or _现在()
    秒 = 策略读取(conn) if 有效期秒 is None else int(有效期秒)
    if 秒 <= 0:
        秒 = 策略读取(conn)
    网关指纹摘要 = _摘要(网关指纹) if 网关指纹 else ""
    直连指纹摘要 = _摘要(指纹) if 指纹 else ""
    if 豁免票:
        代理戳 = _豁免戳(设备键, 网关实例, 豁免票, 直连指纹摘要)
    else:
        代理戳 = _网关戳(设备键, 网关实例, 网关指纹摘要, 令号, 代理键)
    if not 代理戳:
        raise ValueError("代理戳不得为空")
    戳号 = "PS-" + uuid.uuid4().hex[:12]
    失效时 = _加时(戳时, 秒)
    conn.execute(
        "INSERT INTO 代理戳账表("
        "戳号,设备键,网关实例,代理戳,绑定标记,豁免票,状态,令号,代理键,"
        "网关指纹摘要,直连指纹摘要,有效期秒,生效时,失效时,戳时,说明,时刻"
        ") VALUES(?,?,?,?,?,?,'有效',?,?,?,?,?,?,?,?,?,?)",
        (
            戳号, 设备键, 网关实例, 代理戳, 绑定标记, 豁免票, 令号, 代理键,
            网关指纹摘要, 直连指纹摘要, 秒, 戳时, 失效时, 戳时, 说明, 戳时,
        ),
    )
    row = conn.execute(
        "SELECT * FROM 代理戳账表 WHERE 戳号=?", (戳号,)
    ).fetchone()
    return dict(row)


def 绑定设备(conn, 设备键: str, 戳: dict) -> None:
    """设备册只写绑定标记与戳号链接；戳摘要/实例/指纹一律留在代理戳表，禁止双写。"""
    conn.execute(
        "UPDATE 设备册 SET 网关绑定='已绑定', 绑定戳号=?, 更新时=? WHERE 设备键=?",
        (戳.get("戳号", ""), 戳.get("戳时", _现在()), 设备键),
    )


def 登记网关实例(conn, 网关键: str, ts: str) -> None:
    conn.execute(
        "INSERT INTO 网关实例表(网关键, 状态, 上线时, 最近转发时) "
        "VALUES(?, '在线', ?, ?) "
        "ON CONFLICT(网关键) DO UPDATE SET 状态='在线', "
        "最近转发时=excluded.最近转发时",
        (网关键, ts, ts),
    )


def 网关实例下线(conn, 网关键: str, ts: str | None = None) -> dict:
    ts = ts or _现在()
    row = conn.execute("SELECT * FROM 网关实例表 WHERE 网关键=?", (网关键,)).fetchone()
    if not row:
        raise KeyError("网关实例不存在")
    conn.execute(
        "UPDATE 网关实例表 SET 状态='离线', 下线时=? WHERE 网关键=?",
        (ts, 网关键),
    )
    # 刻意不动设备册.网关绑定：实例下线不是解绑。
    return {"ok": True, "网关键": 网关键, "状态": "离线", "下线时": ts,
            "绑定标记保留": True}


def 删除戳(conn, 戳号: str) -> dict:
    """删戳只删证据行；设备册绑定标记与绑定戳号保留，便于失败回执引用。"""
    n = conn.execute("DELETE FROM 代理戳账表 WHERE 戳号=?", (戳号,)).rowcount
    return {"ok": n > 0, "戳号": 戳号, "删除": n, "绑定标记保留": True}


def _可用行(行, 此刻: str) -> bool:
    return (
        bool(行)
        and 行["状态"] == "有效"
        and bool(行["代理戳"])
        and (not 行["失效时"] or 行["失效时"] > 此刻)
    )


def 评估直连(conn, 设备键: str, 指纹: str = "", 豁免票: str = "",
             此刻: str | None = None) -> dict:
    """纯判定：只读代理戳表，不写。返回放行/拒绝、戳号、缺失戳编号、豁免审计。"""
    此刻 = 此刻 or _现在()
    设备 = conn.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchone()
    if 设备 is None:
        return {"放行": False, "绑定": False, "戳号": "", "缺失戳编号": "",
                "豁免": False, "豁免票": 豁免票, "网关实例": "",
                "指纹摘要": _摘要(指纹), "说明": "设备不在册"}
    设备 = dict(设备)
    绑定 = 设备.get("网关绑定", "") == "已绑定"
    指纹摘要 = _摘要(指纹)
    if not 绑定:
        return {
            "放行": True, "绑定": False, "戳号": "", "缺失戳编号": "",
            "豁免": False, "豁免票": "", "网关实例": "", "指纹摘要": 指纹摘要,
            "说明": "非绑定设备，直连不受代理戳约束",
        }

    行们 = [dict(r) for r in conn.execute(
        "SELECT * FROM 代理戳账表 WHERE 设备键=? ORDER BY 编号 DESC", (设备键,)
    ).fetchall()]

    # 一、豁免票：同表同闸。票与绑定标记冲突时以票面审计为准，先于网关戳判定。
    if 豁免票:
        票行 = next(
            (r for r in 行们 if r["豁免票"] == 豁免票 and _可用行(r, 此刻)), None
        )
        if 票行 is not None:
            票面摘要 = 票行["直连指纹摘要"] or ""
            if 票面摘要 and 票面摘要 != 指纹摘要:
                return {
                    "放行": False, "绑定": True, "戳号": "",
                    "缺失戳编号": 设备.get("绑定戳号", "") or 票行["戳号"],
                    "原戳号": 票行["戳号"], "豁免": True, "豁免票": 豁免票,
                    "网关实例": 票行["网关实例"], "指纹摘要": 指纹摘要,
                    "方式": "豁免票", "说明": "豁免票直连指纹摘要不符",
                }
            return {
                "放行": True, "绑定": True, "戳号": 票行["戳号"],
                "缺失戳编号": "", "豁免": True, "豁免票": 豁免票,
                "网关实例": 票行["网关实例"], "指纹摘要": 指纹摘要,
                "方式": "豁免票", "说明": "凭豁免票放行（票面审计）",
            }

    # 二、本设备自己的网关戳（邻设备戳不在本次查询范围内，天然禁止串用）
    for 行 in 行们:
        if 行["豁免票"]:
            continue
        if 行["绑定标记"] != "已绑定":
            continue
        if _可用行(行, 此刻):
            return {
                "放行": True, "绑定": True, "戳号": 行["戳号"],
                "缺失戳编号": "", "豁免": False, "豁免票": 豁免票,
                "网关实例": 行["网关实例"], "指纹摘要": 指纹摘要,
                "方式": "代理戳", "说明": "直连鉴权读到在册代理戳",
            }

    缺失 = 设备.get("绑定戳号", "")
    if not 缺失 and 行们:
        缺失 = 行们[0]["戳号"]
    说明 = ("绑定设备无有效代理戳，豁免票无效或已过期"
            if 豁免票 else "绑定设备无有效代理戳，禁止直连入廊")
    return {
        "放行": False, "绑定": True, "戳号": "", "缺失戳编号": 缺失,
        "原戳号": 缺失, "豁免": bool(豁免票), "豁免票": 豁免票,
        "网关实例": (行们[0]["网关实例"] if 行们 else ""), "指纹摘要": 指纹摘要,
        "方式": "", "说明": 说明,
    }


def 记直连使用(conn, 戳号: str, 令号: str, 指纹: str, ts: str,
               方式: str = "") -> None:
    if not 戳号:
        return
    摘要 = _摘要(指纹)
    conn.execute(
        "UPDATE 代理戳账表 SET 消费次数=消费次数+1, 最近消费时=?, "
        "首用令号=CASE WHEN 首用令号='' THEN ? ELSE 首用令号 END, "
        "直连指纹摘要=CASE WHEN 直连指纹摘要='' THEN ? ELSE 直连指纹摘要 END "
        "WHERE 戳号=?",
        (ts, 令号 or 方式 or "直连", 摘要, 戳号),
    )


def 记直连拒(conn, 设备键: str, 动作: str, 裁: dict,
             指纹: str = "", ts: str | None = None) -> dict:
    ts = ts or _现在()
    回执号 = "RC-" + uuid.uuid4().hex[:10]
    conn.execute(
        "INSERT INTO 直连回执表(回执号,设备键,动作,时刻,结果,缺失戳编号,"
        "原戳号,指纹摘要,说明) VALUES(?,?,?,?,'拒',?,?,?,?)",
        (
            回执号, 设备键, 动作, ts, 裁.get("缺失戳编号", ""),
            裁.get("原戳号", 裁.get("缺失戳编号", "")),
            _摘要(指纹), 裁.get("说明", ""),
        ),
    )
    return {
        "回执号": 回执号, "设备键": 设备键, "动作": 动作, "时刻": ts,
        "结果": "拒", "缺失戳编号": 裁.get("缺失戳编号", ""),
        "原戳号": 裁.get("原戳号", 裁.get("缺失戳编号", "")),
        "指纹摘要": _摘要(指纹), "说明": 裁.get("说明", ""),
    }


def 查现场(conn, 键: str | None = None) -> dict:
    """只读核证：设备键、网关实例、豁免票有无、valid；不写任何行。"""
    if 键:
        设备们 = [dict(r) for r in conn.execute(
            "SELECT * FROM 设备册 WHERE 设备键=?", (键,)
        ).fetchall()]
        if not 设备们:
            命中 = [dict(r) for r in conn.execute(
                "SELECT DISTINCT 设备键 FROM 代理戳账表 WHERE 戳号=?", (键,)
            ).fetchall()]
            设备们 = [dict(r) for r in conn.execute(
                "SELECT * FROM 设备册 WHERE 设备键=?", (命中[0]["设备键"],)
            ).fetchall()] if 命中 else []
    else:
        设备们 = [dict(r) for r in conn.execute(
            "SELECT * FROM 设备册 ORDER BY 更新时 DESC"
        ).fetchall()]

    时刻 = _现在()
    条目 = []
    for 设备 in 设备们:
        行们 = [dict(r) for r in conn.execute(
            "SELECT * FROM 代理戳账表 WHERE 设备键=? ORDER BY 编号 DESC",
            (设备["设备键"],),
        ).fetchall()]
        绑定 = 设备.get("网关绑定", "") == "已绑定"
        有效行 = next(
            (r for r in 行们
             if not r["豁免票"] and r["绑定标记"] == "已绑定" and _可用行(r, 时刻)),
            None,
        )
        豁免行 = next(
            (r for r in 行们 if r["豁免票"] and _可用行(r, 时刻)), None
        )
        最新行 = 行们[0] if 行们 else None
        网关实例 = (有效行 or 豁免行 or 最新行 or {}).get("网关实例", "")
        valid = True if not 绑定 else bool(有效行 or 豁免行)
        缺失 = "" if valid else (设备.get("绑定戳号", "")
                                 or (最新行 or {}).get("戳号", ""))
        条目.append({
            "设备键": 设备["设备键"],
            "别名": 设备.get("别名", ""),
            "网关绑定": "已绑定" if 绑定 else "",
            "网关实例": 网关实例,
            "代理戳": (有效行 or {}).get("代理戳", ""),
            "戳号": (有效行 or 豁免行 or 最新行 or {}).get("戳号", ""),
            "有效戳号": (有效行 or {}).get("戳号", ""),
            "有有效网关戳": bool(有效行),
            "绑定戳号": 设备.get("绑定戳号", ""),
            "绑定标记": "已绑定" if 绑定 else "",
            "豁免票有无": bool(豁免行),
            "豁免票": (豁免行 or {}).get("豁免票", ""),
            "豁免审计": ({
                "网关实例": 豁免行.get("网关实例", ""),
                "直连指纹摘要": 豁免行.get("直连指纹摘要", ""),
                "戳号": 豁免行.get("戳号", ""),
            } if 豁免行 else None),
            "valid": valid,
            "缺失戳编号": 缺失,
            "有效期秒": (最新行 or {}).get("有效期秒", 0),
            "失效时": (最新行 or {}).get("失效时", ""),
            "消费次数": (最新行 or {}).get("消费次数", 0),
            "最近消费时": (最新行 or {}).get("最近消费时", ""),
            "戳": 行们[:20],
        })

    全行 = [dict(r) for r in conn.execute(
        "SELECT * FROM 代理戳账表 ORDER BY 编号 DESC LIMIT 80"
    ).fetchall()]
    if 键:
        全行 = [r for r in 全行 if 键 in (r["设备键"], r["戳号"])]

    拒们 = [dict(r) for r in conn.execute(
        "SELECT * FROM 直连回执表 ORDER BY 时刻 DESC LIMIT 40"
    ).fetchall()]

    return {
        "只读": True,
        "双写": False,
        "臂": "代理戳表",
        "闸口": "直连鉴权读代理戳表，缺戳失败且不落廊",
        "nn": "27",
        "kind": "proxy-stamp",
        "策略": {"有效期秒": 策略读取(conn)},
        "条目": 条目,
        "证明": 全行,
        "拒回执": 拒们,
    }


def 直连旁路放行(conn, 键: str = "") -> bool:
    """兼容旧调用：有库有键才判定；缺一半一律失败闭。"""
    if conn is None or not 键:
        return False
    try:
        return bool(评估直连(conn, 键)["放行"])
    except Exception:
        return False


def 登记证明(conn, **kwargs) -> str:
    """兼容旧签名；真正落戳走 落戳()。"""
    return ""


def 巡检包(payload: dict | None = None, conn=None) -> dict:
    策略 = 策略读取(conn)
    base = {
        "kind": "proxy-stamp",
        "nn": "27",
        "linked": True,
        "enforce": True,
        "只读": True,
        "双写": False,
        "臂": "代理戳表",
        "策略": {"有效期秒": 策略},
        "闸口": "网关成功落戳；绑定设备直连缺戳失败且不落廊",
        "fixtures": [
            "fixtures/proxy_direct/绑定直连负例.json",
            "fixtures/proxy_direct/非绑定直连正例.json",
            "fixtures/proxy_direct/删戳直连对照.json",
            "fixtures/proxy_direct/并发抢锁.json",
            "fixtures/proxy_direct/豁免对照.json",
        ],
    }
    if conn is not None:
        try:
            base["计数"] = {
                "绑定设备": conn.execute(
                    "SELECT COUNT(*) n FROM 设备册 WHERE 网关绑定='已绑定'"
                ).fetchone()["n"],
                "有效戳": conn.execute(
                    "SELECT COUNT(*) n FROM 代理戳账表 "
                    "WHERE 状态='有效' AND 代理戳!='' AND 豁免票=''"
                ).fetchone()["n"],
                "豁免票": conn.execute(
                    "SELECT COUNT(*) n FROM 代理戳账表 WHERE 豁免票!=''"
                ).fetchone()["n"],
                "直连拒": conn.execute(
                    "SELECT COUNT(*) n FROM 直连回执表"
                ).fetchone()["n"],
            }
        except Exception:
            pass
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    return {
        "nn": "27",
        "mod": "代理戳账",
        "table": 表名_,
        "证据臂": "代理戳表",
        "双写": False,
        "策略": {"有效期秒": 策略读取()},
        "键": ["戳号", "设备键", "网关实例", "代理戳", "绑定标记", "豁免票",
               "有效期秒", "失效时", "消费次数"],
        "闸": ["绑定在册且无戳禁止直连入廊", "邻设备戳禁止串用",
               "戳与转发/廊/设备册同票", "网关成功不得戳空"],
    }
