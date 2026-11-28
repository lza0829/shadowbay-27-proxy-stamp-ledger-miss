"""代理戳账 · 直连旁路接管 · 自动化验证（nn27）。

被验证的硬约束：
  1. 网关转发成功必须落代理戳（设备键、网关实例、代理戳、绑定标记、戳时），不得戳空；
  2. 绑定在册且无戳 → 直连下发/上报一律拒且不落廊，回执引用缺失戳编号；
  3. 邻设备戳禁止串用；
  4. 戳与转发回执、指令廊、设备册绑定同票；
  5. 网关与直连交错失败闭：无戳空行、无双廊行；
  6. 非绑定设备直连免误伤；
  7. 删戳后再直连是否新增廊行可区分；
  8. 代理戳只在代理戳表一处（禁止与设备册字段双写）；
  9. 豁免票审计含网关实例与直连指纹摘要；
 10. 网关实例下线不得清空绑定标记。

用法：backend/.venv/bin/python 验证_代理戳直连.py
"""
import json
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_tmp = tempfile.mkdtemp(prefix="shadowbay-ps-")
os.environ["数据目录"] = _tmp

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.db import 连接  # noqa: E402
from app.main import app  # noqa: E402
from app.modules import 代理戳账 as _戳  # noqa: E402
from app.seed import 现在  # noqa: E402

seed.初始化库()
客户端 = TestClient(app)
失败 = []

夹具目录 = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "proxy_direct"
)


def 检(名, 条件, 详情=""):
    标记 = "PASS" if 条件 else "FAIL"
    print(f"[{标记}] {名}" + (f" — {详情}" if 详情 and not 条件 else ""))
    if not 条件:
        失败.append(名)


def 读夹具(名):
    with open(os.path.join(夹具目录, 名), "r", encoding="utf-8") as f:
        return json.load(f)


def 计数(sql, args=()):
    c = 连接()
    try:
        return c.execute(sql, args).fetchone()[0]
    finally:
        c.close()


def 建设备(键, 指纹="fp-27", 别名="探针"):
    客户端.post("/设备册", json={"设备键": 键, "别名": 别名, "凭证指纹": 指纹})


def 网关绑定(键, 网关键, 网关指纹, 设备指纹, 代理键="PX-27"):
    """调用真实网关转发路径完成绑定并落戳。"""
    客户端.post("/设备册/断线", json={"设备键": 键})
    客户端.post("/设备册/重连补投", json={"设备键": 键})  # 置在线
    登记 = 客户端.post("/代理登记/登记", json={
        "设备键": 键, "网关键": 网关键, "代理指纹": 网关指纹, "有效期秒": 3600,
    }).json()
    return 客户端.post("/网关代理转发/下发", json={
        "设备键": 键, "网关键": 网关键, "网关指纹": 网关指纹,
        "端侧指纹": 设备指纹, "口径": "认网关戳",
        "动作": "绑定首令", "载荷": {"via": "gateway"},
    }).json(), 登记


# ---------- 0. 夹具文件存在且分臂声明正确 ----------
必需 = ["绑定直连负例.json", "非绑定直连正例.json", "删戳直连对照.json",
        "并发抢锁.json", "豁免对照.json"]
检("fixtures/proxy_direct/ 五件齐备",
   all(os.path.exists(os.path.join(夹具目录, n)) for n in 必需))
负例 = 读夹具("绑定直连负例.json")
检("夹具声明代理戳表单臂、禁止双写",
   负例["arm"] == "代理戳表" and 负例["expect"]["双写"] is False)

# ---------- 1. 网关绑定成功必须落非空戳、同票、设备册链戳号 ----------
A, GWA, GFP, FP = "dev-27-a", "gw-27-a", "gfp-a", "fp-27"
建设备(A, FP, "绑定直连探针")
绑, 登记 = 网关绑定(A, GWA, GFP, FP, "PX-27-A")
检("网关绑定成功 → valid 且代理戳非空",
   绑.get("valid") is True and bool(绑.get("代理戳")), str(绑))
检("网关绑定成功 → 戳号非空", bool(绑.get("戳号")))
戳号 = 绑["戳号"]

c = 连接()
戳行 = dict(c.execute(
    "SELECT * FROM 代理戳账表 WHERE 戳号=?", (戳号,)
).fetchone() or {})
同票 = c.execute(
    "SELECT COUNT(*) n FROM 指令廊 WHERE 令号=?", (绑["令号"],)
).fetchone()["n"]
c.close()
检("戳行五要素齐备（设备键/网关实例/代理戳/绑定标记/戳时）",
   all(戳行.get(k) for k in ("设备键", "网关实例", "代理戳", "绑定标记", "戳时")),
   str(戳行))
检("戳与转发回执同票（令号同时在指令廊与戳行）",
   戳行.get("令号") == 绑["令号"] and 同票 == 1, f"戳令号={戳行.get('令号')} 同票={同票}")

绑详情 = 客户端.get("/设备册/绑定", params={"设备键": A}).json()
检("网关绑定成功 → 设备册标记已绑定并链戳号",
   绑详情["网关绑定"] == "已绑定" and 绑详情["绑定戳号"] == 戳号
   and 绑详情["绑定戳在册"] is True, str({k: 绑详情[k] for k in (
       "网关绑定", "绑定戳号", "绑定戳在册")}))
# 设备册表结构本身不得含任何戳摘要/实例/指纹列（禁止双写）
c = 连接()
设备列 = {r["name"] for r in c.execute("PRAGMA table_info(设备册)").fetchall()}
c.close()
检("设备册表无戳摘要/实例列（禁止双写）",
   not ({"代理戳", "网关指纹摘要", "直连指纹摘要", "绑定网关实例"} & 设备列),
   str(sorted(设备列)))
检("网关实例由戳行派生（抽屉回显一致）",
   绑详情["网关实例"] == 绑["网关实例"], str(绑详情.get("网关实例")))
检("设备册抽屉声明只读、不双写", 绑详情["只读"] is True and 绑详情["双写"] is False)

# ---------- 2. 绑定后直连成功并消化戳 ----------
直连1 = 客户端.post("/指令廊/下发", json={
    "设备键": A, "动作": "绑定后有戳直连", "载荷": {}}).json()
检("绑定后有戳直连 → 放行且带戳号",
   直连1["ok"] is True and 直连1["戳号"] == 戳号, str(直连1))
消费 = 计数("SELECT 消费次数 FROM 代理戳账表 WHERE 戳号=?", (戳号,))
检("直连消化戳（消费次数>0）", 消费 >= 1, str(消费))

# ---------- 3. 删戳 → 直连拒 + 不落廊 + 回执引用缺失戳编号 ----------
删 = 客户端.post("/代理戳/删除", json={"戳号": 戳号}).json()
检("删戳成功且绑定标记保留", 删["ok"] is True)
前廊 = 计数("SELECT COUNT(*) FROM 指令廊 WHERE 设备键=?", (A,))
删后 = 客户端.post("/指令廊/下发", json={
    "设备键": A, "动作": "删戳后直连", "载荷": {}}).json()
后廊 = 计数("SELECT COUNT(*) FROM 指令廊 WHERE 设备键=?", (A,))
检("删戳后直连失败闭", 删后["ok"] is False and 删后["放行"] is False, str(删后))
检("删戳后直连回执引用缺失戳编号",
   删后["缺失戳编号"] == 戳号 and 删后["回执"]["缺失戳编号"] == 戳号, str(删后))
检("删戳后再直连不新增廊行（可区分：前=后）",
   后廊 - 前廊 == 0, f"前={前廊} 后={后廊}")
回执引用 = 计数(
    "SELECT COUNT(*) FROM 直连回执表 WHERE 设备键=? AND 缺失戳编号=?",
    (A, 戳号))
检("直连失败回执引用缺失戳编号落库", 回执引用 >= 1, str(回执引用))

报 = 客户端.post("/影子台/上报", json={"设备键": A, "上报载荷": {}}).json()
检("删戳后绑定设备直连上报也拒且带缺失戳编号",
   报["ok"] is False and 报["缺失戳编号"] == 戳号, str(报))

绑详情2 = 客户端.get("/设备册/绑定", params={"设备键": A}).json()
检("删戳后设备册绑定标记与绑定戳号保留、戳不在册",
   绑详情2["网关绑定"] == "已绑定" and 绑详情2["绑定戳号"] == 戳号
   and 绑详情2["绑定戳在册"] is False,
   str({k: 绑详情2[k] for k in ("网关绑定", "绑定戳号", "绑定戳在册")}))

# ---------- 4. 邻设备戳禁止串用 ----------
# A 现处于「已绑定且无戳」；B 用自己的网关戳绑定成功。A 不得借用 B 的戳。
B = "dev-27-b"
建设备(B, FP, "邻设备")
绑B, _ = 网关绑定(B, "gw-27-b", "gfp-b", FP, "PX-27-B")
检("邻设备 B 绑定成功并落戳", 绑B.get("valid") is True and bool(绑B.get("戳号")), str(绑B))
# 把 A 的绑定戳号强行指向 B 的戳号（模拟错误链）
c = 连接()
c.execute("UPDATE 设备册 SET 绑定戳号=? WHERE 设备键=?", (绑B["戳号"], A))
c.commit()
c.close()
串 = 客户端.post("/指令廊/下发", json={
    "设备键": A, "动作": "邻戳串用", "载荷": {}}).json()
检("邻设备戳禁止串用（A 无本设备戳即拒）", 串["ok"] is False, str(串))
# 恢复 A 的绑定戳号为空（仍已绑定）
c = 连接()
c.execute("UPDATE 设备册 SET 绑定戳号='' WHERE 设备键=?", (A,))
c.commit()
c.close()

# ---------- 5. 豁免票对照（同表同闸，票面审计优先） ----------
票发 = 客户端.post("/代理戳/豁免", json={
    "设备键": A, "网关键": GWA, "豁免票": "EX-27-票", "指纹": FP}).json()
检("豁免票落代理戳表且带直连指纹摘要",
   bool(票发.get("戳号")) and 票发.get("直连指纹摘要") and 票发.get("网关实例") == GWA,
   str(票发))
豁免放行 = 客户端.post("/指令廊/下发", json={
    "设备键": A, "动作": "豁免直连", "载荷": {}, "豁免票": "EX-27-票"}).json()
检("带正确豁免票直连放行", 豁免放行["ok"] is True and 豁免放行["豁免"] is True,
   str(豁免放行))
错票 = 客户端.post("/指令廊/下发", json={
    "设备键": A, "动作": "错豁免票", "载荷": {}, "豁免票": "EX-27-不存在"}).json()
检("带不存在豁免票直连拒", 错票["ok"] is False, str(错票))
审计 = 客户端.get("/核证/代理戳", params={"键": A}).json()["条目"][0]["豁免审计"]
检("豁免审计含网关实例与直连指纹摘要",
   审计 and 审计.get("网关实例") and 审计.get("直连指纹摘要"), str(审计))

# ---------- 6. 非绑定设备免误伤 ----------
C = "dev-27-c"
建设备(C, FP, "非绑定对照")
非直 = 客户端.post("/指令廊/下发", json={
    "设备键": C, "动作": "非绑定直连", "载荷": {}}).json()
非报 = 客户端.post("/影子台/上报", json={"设备键": C, "上报载荷": {"mode": "edge"}}).json()
检("非绑定设备直连下发免误伤", 非直["ok"] is True and 非直["绑定"] is False, str(非直))
检("非绑定设备直连上报免误伤", 非报["ok"] is True and 非报["绑定"] is False, str(非报))

# 非绑定设备指纹不符仍拒（主鉴权未被旁路）
错指纹 = 客户端.post("/指令廊/下发", json={
    "设备键": C, "动作": "错指纹", "载荷": {}, "凭证指纹": "fp-错"}).json()
检("非绑定设备指纹不符仍拒（主鉴权未替换）", 错指纹["ok"] is False, str(错指纹))

# ---------- 7. 并发抢锁：无戳空、无双廊行 ----------
D, GWD, GFP_D = "dev-27-d", "gw-27-d", "gfp-d"
建设备(D, FP, "并发探针")
绑D, _ = 网关绑定(D, GWD, GFP_D, FP, "PX-27-D")
检("并发前 D 已绑定有戳", 绑D.get("valid") is True)
果 = []
锁 = threading.Lock()
关 = threading.Barrier(2)


def 直连线程():
    关.wait()
    r = 客户端.post("/指令廊/下发", json={
        "设备键": D, "动作": "并发直连", "载荷": {}}).json()
    with 锁:
        果.append({"路": "直连", **r})


def 网关线程():
    关.wait()
    r = 客户端.post("/网关代理转发/下发", json={
        "设备键": D, "网关键": GWD, "网关指纹": GFP_D, "端侧指纹": FP,
        "口径": "认网关戳", "动作": "并发网关", "载荷": {}}).json()
    with 锁:
        果.append({"路": "网关", **r})


ts = [threading.Thread(target=直连线程), threading.Thread(target=网关线程)]
for t in ts:
    t.start()
for t in ts:
    t.join()

戳空 = 计数("SELECT COUNT(*) FROM 代理戳账表 WHERE 设备键=? AND 代理戳=''", (D,))
并发令数 = 计数(
    "SELECT COUNT(*) FROM 指令廊 WHERE 设备键=? AND 动作 LIKE '并发%'", (D,))
网关路 = next((x for x in 果 if x["路"] == "网关"), None)
检("并发后无戳空行", 戳空 == 0, str(戳空))
检("并发网关+直连各落一条令（无双廊行）", 并发令数 == 2, str(并发令数))
检("并发中网关路成功且戳非空",
   网关路 is not None and bool(网关路.get("代理戳")), str(网关路))
# 所有指令廊的并发令里，凡网关令必有对应非空戳
c = 连接()
错配 = c.execute(
    "SELECT COUNT(*) n FROM 指令廊 c WHERE c.设备键=? AND c.动作='并发网关' "
    "AND NOT EXISTS (SELECT 1 FROM 代理戳账表 p WHERE p.令号=c.令号 "
    "AND p.代理戳!='')", (D,)
).fetchone()["n"]
c.close()
检("并发中凡网关成功令均有非空戳（无半截）", 错配 == 0, str(错配))

# ---------- 8. 网关实例下线不清绑定标记 ----------
下线 = 客户端.post("/网关实例/下线", json={"网关键": GWD}).json()
检("网关实例下线成功", 下线["ok"] is True and 下线["状态"] == "离线")
D详情 = 客户端.get("/设备册/绑定", params={"设备键": D}).json()
核D = 客户端.get("/核证/代理戳", params={"键": D}).json()["条目"][0]
检("实例下线不得清空绑定标记",
   D详情["网关绑定"] == "已绑定" and D详情["绑定戳号"] != "", str(D详情["网关绑定"]))
检("下线后绑定设备仍有有效戳", 核D["valid"] is True, str(核D))

# 重登记设备也不得清空绑定标记（写设备不触碰绑定列）
绑定前 = D详情["绑定戳号"]
建设备(D, FP, "并发探针重登记")
D详情2 = 客户端.get("/设备册/绑定", params={"设备键": D}).json()
检("重登记设备不清空绑定标记与戳号",
   D详情2["网关绑定"] == "已绑定" and D详情2["绑定戳号"] == 绑定前,
   str({k: D详情2[k] for k in ("网关绑定", "绑定戳号")}))

# ---------- 9. 只读核证：不写任何行 ----------
前戳 = 计数("SELECT COUNT(*) FROM 代理戳账表")
前廊 = 计数("SELECT COUNT(*) FROM 指令廊")
核证 = 客户端.get("/核证/代理戳").json()
后戳 = 计数("SELECT COUNT(*) FROM 代理戳账表")
后廊 = 计数("SELECT COUNT(*) FROM 指令廊")
检("核证只读（不改戳账/指令廊行数）", 前戳 == 后戳 and 前廊 == 后廊)
首条 = 核证["条目"][0]
检("核证条目含 设备键/网关实例/豁免票有无/valid",
   all(k in 首条 for k in ("设备键", "网关实例", "豁免票有无", "valid")),
   str(list(首条)))
检("核证声明单臂且未双写", 核证["臂"] == "代理戳表" and 核证["双写"] is False)

# ---------- 10. 有效期策略可配置并写入戳行 ----------
客户端.post("/代理戳/策略", json={"有效期秒": 90})
E = "dev-27-e"
建设备(E, FP, "策略探针")
绑E, _ = 网关绑定(E, "gw-27-e", "gfp-e", FP, "PX-27-E")
c = 连接()
策戳 = dict(c.execute(
    "SELECT 有效期秒 FROM 代理戳账表 WHERE 戳号=?", (绑E["戳号"],)
).fetchone() or {})
c.close()
检("有效期策略秒数写入戳行", 策戳.get("有效期秒") == 90, str(策戳))
检("策略端点回读一致", 客户端.get("/代理戳/策略").json()["有效期秒"] == 90)
客户端.post("/代理戳/策略", json={"有效期秒": 3600})

# ---------- 11. 戳与设备册/廊联动端到端再验一次 ----------
核A = 客户端.get("/核证/代理戳", params={"键": A}).json()["条目"][0]
检("核证 A：绑定在册、当前凭豁免有效戳",
   核A["网关绑定"] == "已绑定" and 核A["valid"] is True and 核A["豁免票有无"] is True,
   str({k: 核A[k] for k in ("网关绑定", "valid", "豁免票有无")}))

print("\n" + ("=" * 48))
if 失败:
    print(f"失败 {len(失败)} 项：{失败}")
    sys.exit(1)
print("全部通过")
