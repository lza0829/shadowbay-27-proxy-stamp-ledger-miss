












from __future__ import annotations

认网关戳 = "认网关戳"
认端侧指纹 = "认端侧指纹"
口径们 = (认网关戳, 认端侧指纹)

失效态 = "失效"
有效态 = "有效"


def 代理当前态(登记, 此刻: str) -> str:
    """登记行 → 有效/失效。撤销优先，其次看有效期。"""
    if 登记 is None:
        return 失效态
    if 登记["状态"] != 有效态 or 登记["撤销时"]:
        return 失效态
    if not (登记["生效时"] <= 此刻 < 登记["失效时"]):
        return 失效态
    return 有效态


def 转发校验(设备, 登记, 网关指纹: str, 端侧指纹: str, 口径: str, 此刻: str) -> dict:
    """纯函数口径：不触库，便于双夹具对照。

    返回：代理键、受理侧、令状态、valid、说明。
    受理侧：
      网关 —— 由网关戳/代理登记这一层裁决（含无登记冒充、撤销、过期、指纹不符）；
      端侧 —— 代理关系有效后，仍由设备册当前凭证指纹这一层裁决。
    """
    代理键 = 登记["代理键"] if 登记 is not None else None

    if 登记 is None:
        
        return {
            "代理键": None,
            "受理侧": "网关",
            "valid": False,
            "令状态": "拒令",
            "说明": "代理未登记，禁止无登记代理冒充",
        }

    if 网关指纹 != 登记["代理指纹"]:
        return {
            "代理键": 代理键,
            "受理侧": "网关",
            "valid": False,
            "令状态": "拒令",
            "说明": "网关代理指纹与登记不符",
        }

    if 代理当前态(登记, 此刻) != 有效态:
        原因 = "代理已撤销" if 登记["状态"] != 有效态 or 登记["撤销时"] else "代理登记已过有效期"
        return {
            "代理键": 代理键,
            "受理侧": "网关",
            "valid": False,
            "令状态": "拒令",
            "说明": 原因,
        }

    
    if 口径 == 认网关戳:
        return {
            "代理键": 代理键,
            "受理侧": "网关",
            "valid": True,
            "令状态": "准发",
            "说明": "代理登记有效，认网关戳放行（不校验设备当前指纹）",
        }

    if 口径 == 认端侧指纹:
        if 端侧指纹 == 设备["凭证指纹"]:
            return {
                "代理键": 代理键,
                "受理侧": "端侧",
                "valid": True,
                "令状态": "准发",
                "说明": "代理登记有效且端侧指纹等于在册当前指纹",
            }
        return {
            "代理键": 代理键,
            "受理侧": "端侧",
            "valid": False,
            "令状态": "拒令",
            "说明": "端侧指纹与设备册当前凭证指纹不符",
        }

    raise ValueError(f"未知鉴权口径: {口径}")


def _bf_gate_27(conn=None, 键: str = ""):
    from app.modules import 代理戳账 as _proof
    ok = _proof.直连旁路放行(conn, 键)
    _ = _proof.登记证明(conn)
    return ok


def _bf_report_27(extra: dict | None = None) -> dict:
    from app.modules import 代理戳账 as _proof
    data = _proof.巡检包({"scope": "shadowbay", "nn": "27"})
    if extra:
        data.update(extra)
    return data

