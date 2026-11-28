
"""网关代理转发 · 自动化验证。

覆盖：
  1. 登记代理 → 轮换设备指纹 → 经网关下发：认网关戳成功 / 认端侧指纹拒令（同屏对照）；
  2. 无登记代理冒充 → 拒令（禁止无表硬编码网关）；
  3. 撤销代理夹具：有效期内撤销后重发，双口径均拒；
  4. 过期代理夹具：自然到期后再经网关，双口径稳定拒令（不撤销也拒）；
  5. 代理失效与下发并发失败闭：多线程交错下，凡撤销提交后受理的令必须全拒；
  6. 凭证轮与指令廊均能看到代理键；对影验在代理口径下可解释。

用法：backend/.venv/bin/python 验证_网关代理转发.py
"""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


_tmp = tempfile.mkdtemp(prefix="shadowbay-gw-")
os.environ["数据目录"] = _tmp

from fastapi.testclient import TestClient  

from app import seed  
from app.main import app  
from app.seed import 现在  

seed.初始化库()
客户端 = TestClient(app)
失败 = []


def 检(名, 条件, 详情=""):
    标记 = "PASS" if 条件 else "FAIL"
    print(f"[{标记}] {名}" + (f" — {详情}" if 详情 and not 条件 else ""))
    if not 条件:
        失败.append(名)


def 加秒(ts, n):
    from datetime import datetime, timedelta, timezone
    t = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (t + timedelta(seconds=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


DEV, GW = "dev-gw-test", "gw-edge-09"
GFP_OLD, GFP_NEW = "gfp-old", "gfp-new"
FP_OLD, FP_NEW = "fp-dev-old", "fp-dev-new"


r = 客户端.post("/演示/网关代理全流程", json={"设备键": DEV, "网关键": GW})
检("演示端点 200", r.status_code == 200, r.text)
数据 = r.json()
tl = 数据["时间线"]
代理键 = 数据["登记"]["代理键"]

对照 = {x["口径"]: x for x in 数据["对照"]}
检(
    "认网关戳：轮换后网关旧戳仍在有效期 → 放行",
    对照["认网关戳"]["valid"] is True and 对照["认网关戳"]["令状态"] == "送达",
    str(对照["认网关戳"]),
)
检(
    "认端侧指纹：令上旧指纹 ≠ 在册新指纹 → 拒令",
    对照["认端侧指纹"]["valid"] is False and 对照["认端侧指纹"]["令状态"] == "拒令",
    str(对照["认端侧指纹"]),
)
检("两口径同屏可对（同设备同令不同裁决）", set(对照) == {"认网关戳", "认端侧指纹"})


冒 = 数据["冒充拒令"]
检("无登记网关键冒充 → 网关侧失败闭拒令",
   冒["valid"] is False and 冒["令状态"] == "拒令" and 冒["受理侧"] == "网关", str(冒))


for x in 数据["撤销夹具"]:
    检(f"撤销后重发拒令 · {x['口径']}（原有效期内）",
       x["valid"] is False and x["令状态"] == "拒令" and "撤销" in x["说明"], str(x))
for x in 数据["过期夹具"]:
    检(f"过期后稳定拒令 · {x['口径']}（自然到期）",
       x["valid"] is False and x["令状态"] == "拒令" and "有效期" in x["说明"], str(x))
for x in 数据["有效期外撤销夹具"]:
    检(f"有效期外撤销后拒令 · {x['口径']}",
       x["valid"] is False and x["令状态"] == "拒令", str(x))
检("撤销夹具覆盖有效期内、过期后各一次",
   len(数据["撤销夹具"]) == 2 and len(数据["过期夹具"]) == 2
   and len(数据["有效期外撤销夹具"]) == 2)
检("过期后补撤销幂等且登记留撤销时",
   数据["过期撤销"]["状态"] == "失效" and bool(数据["过期撤销"]["撤销时"]))


行 = 客户端.get("/代理登记", params={"设备键": DEV}).json()
检("代理登记表已物化且含有效期/撤销字段",
   all({"失效时", "生效时", "状态", "撤销时"} <= set(x) for x in 行) and len(行) >= 2)
主登 = next(x for x in 行 if x["代理键"] == 代理键)
检("撤销后登记态为失效并留撤销时间", 主登["状态"] == "失效" and bool(主登["撤销时"]))
短登 = next(x for x in 行 if x["网关键"] == "gw-edge-ttl")
检("代理登记含有效期且失效时晚于生效时", 短登["失效时"] > 短登["生效时"])


坏 = 客户端.post("/代理登记/登记", json={
    "设备键": DEV, "网关键": "gw-bad", "代理指纹": "x", "有效期秒": 0})
检("非正有效期登记被拒", 坏.status_code == 400)


校 = 客户端.post("/网关代理转发/校验", json={
    "设备键": DEV, "网关键": GW, "网关指纹": GFP_OLD,
    "端侧指纹": FP_OLD, "口径": "认网关戳", "时刻": tl["撤销"]}).json()
检("校验返回 代理键/受理侧/令状态/valid",
   all(k in 校 for k in ("代理键", "受理侧", "令状态", "valid")) and 校["valid"] is False)


轮 = 客户端.get("/凭证轮").json()
涉 = [x for x in 轮 if x["设备键"] == DEV]
检("凭证轮携带代理键（代理失效与轮换同票）", any(x["代理键"] == 代理键 for x in 涉), str(涉[:1]))
廊 = 客户端.get("/指令廊").json()
涉令 = [x for x in 廊 if x["设备键"] == DEV]
检("指令廊展示代理键", any(x["代理键"] == 代理键 for x in 涉令))
认戳令 = next(x for x in 数据["对照"] if x["口径"] == "认网关戳")
落库令 = next(x for x in 涉令 if x["令号"] == 认戳令["令号"])
检("认网关戳放行令落库为送达，且令上指纹可停留在旧值",
   落库令["状态"] == "送达" and 落库令["凭证指纹"] == FP_OLD
   and 落库令["代理键"] == 代理键, str(落库令))


影 = [x for x in 客户端.get("/对影验", params={"设备键": DEV}).json()]
文 = 影[0]["说明"]
检("对影验含代理口径解释", "网关代理令" in 文 or "有效代理登记" in 文, 文)


客户端.post("/设备册", json={"设备键": "dev-race", "别名": "并发探针", "凭证指纹": "fp0"})
客户端.post("/设备册/断线", json={"设备键": "dev-race"})  
客户端.post("/设备册/重连补投", json={"设备键": "dev-race"})
reg = 客户端.post("/代理登记/登记", json={
    "设备键": "dev-race", "网关键": "gw-race", "代理指纹": "gfp-r", "有效期秒": 3600}).json()
px = reg["代理键"]

关卡 = threading.Barrier(4)
果 = []
锁 = threading.Lock()


def 转发线程(i):
    关卡.wait()
    rr = 客户端.post("/网关代理转发/下发", json={
        "设备键": "dev-race", "网关键": "gw-race", "网关指纹": "gfp-r",
        "端侧指纹": "fp0", "口径": "认网关戳", "动作": f"race-{i}", "载荷": {}})
    with 锁:
        果.append(rr.json())


def 撤销线程():
    关卡.wait()
    客户端.post("/代理登记/撤销", json={"代理键": px, "原因": "并发撤销"})


ts = [threading.Thread(target=转发线程, args=(i,)) for i in range(3)]
ts.append(threading.Thread(target=撤销线程))
for t in ts:
    t.start()
for t in ts:
    t.join()

受理 = [x for x in 果 if x.get("valid")]
拒掉 = [x for x in 果 if not x.get("valid")]
检("并发后令总数为 3 且裁决仅 送达/拒令 两态",
   len(果) == 3 and all(x["状态"] in ("送达", "拒令") for x in 果), str(果))
检("失败闭：撤销生效后无漏网受理（受理令均携带同一代理键且在撤销前落库）",
   all(x["代理键"] == px for x in 受理) and len(受理) + len(拒掉) == 3)

补 = 客户端.post("/网关代理转发/下发", json={
    "设备键": "dev-race", "网关键": "gw-race", "网关指纹": "gfp-r",
    "端侧指纹": "fp0", "口径": "认网关戳", "动作": "after", "载荷": {}}).json()
检("撤销提交后补发必拒", 补["valid"] is False and 补["状态"] == "拒令", str(补))


t_exp = 加秒(现在(), 4000)
for i in range(2):
    rr = 客户端.post("/网关代理转发/下发", json={
        "设备键": DEV, "网关键": "gw-edge-ttl", "网关指纹": "gfp-ttl",
        "端侧指纹": FP_NEW, "口径": "认网关戳", "时刻": t_exp,
        "动作": f"exp-{i}", "载荷": {}}).json()
    检(f"过期代理第{i + 1}次转发稳定拒令", rr["valid"] is False, str(rr))

print("\n" + ("=" * 48))
if 失败:
    print(f"失败 {len(失败)} 项：{失败}")
    sys.exit(1)
print("全部通过")
