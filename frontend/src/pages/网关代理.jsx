import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

const DEV = "dev-gw-01";
const GW = "gw-edge-09";

export default function 网关代理() {
  const [rows, setRows] = useState([]);
  const [res, setRes] = useState(null);
  const [直连, set直连] = useState(null);
  const [msg, setMsg] = useState("");
  const 刷 = () => get("/代理登记").then(setRows);
  useEffect(() => {
    刷();
  }, []);

  const 跑全流程 = () =>
    post("/演示/网关代理全流程", { 设备键: DEV, 网关键: GW })
      .then((x) => {
        setRes(x);
        setMsg("全流程已演练：登记 → 轮换 → 双口径下发 → 撤销 → 过期");
        刷();
      })
      .catch((e) => setMsg(String(e)));

  const 跑直连 = () =>
    post("/演示/代理戳直连全流程", {})
      .then((x) => {
        set直连(x);
        setMsg("代理戳直连已演练：绑定落戳 → 直连消化 → 删戳失败闭 → 豁免 → 并发");
      })
      .catch((e) => setMsg(String(e)));

  const 矩阵 = res
    ? [
        ...res.对照,
        { ...res.冒充拒令, 场景: "无登记代理冒充", 口径: "认网关戳" },
        ...res.撤销夹具,
        ...res.过期夹具,
        ...(res.有效期外撤销夹具 || []),
      ]
    : [];

  return (
    <div>
      <h2 className="题">网关代理转发</h2>
      <p className="述">
        网关身份只认代理登记表，禁止无表硬编码。鉴权两口径同屏对照：认网关戳（登记有效即过，不看设备当前指纹）；
        认端侧指纹（令上指纹必须等于在册当前指纹）。撤销与过期一律失败闭。
      </p>
      <div className="行">
        <button className="主钮" onClick={跑全流程}>
          跑全流程夹具
        </button>
        <button className="铜钮" onClick={跑直连}>
          跑代理戳直连夹具
        </button>
        <button
          className="铜钮"
          onClick={() =>
            post("/代理登记/登记", {
              设备键: DEV,
              网关键: GW,
              代理指纹: "gfp-manual",
              有效期秒: 600,
            })
              .then((x) => {
                setMsg(`已登记 ${x.代理键}（有效期至 ${x.失效时}）`);
                刷();
              })
              .catch((e) => setMsg(String(e)))}
        >
          手工登记（10 分钟有效）
        </button>
        <button onClick={刷}>刷新</button>
        {msg && <span className="讯">{msg}</span>}
      </div>

      {res && (
        <>
          <h3 className="题" style={{ fontSize: "1rem" }}>
            双口径对照矩阵（同设备 · 同网关 · 同钟点）
          </h3>
          <table>
            <thead>
              <tr>
                <th>场景</th>
                <th>口径</th>
                <th>代理键</th>
                <th>受理侧</th>
                <th>令状态</th>
                <th>valid</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {矩阵.map((r, i) => (
                <tr key={i}>
                  <td>{r.场景}</td>
                  <td className="淡">{r.口径}</td>
                  <td className="淡">{r.代理键 || "—"}</td>
                  <td>{r.受理侧}</td>
                  <td className={r.令状态 === "拒令" ? "坏" : r.令状态 === "送达" ? "好" : "淡"}>
                    {r.令状态}
                  </td>
                  <td className={r.valid ? "好" : "坏"}>{String(r.valid)}</td>
                  <td className="淡">{r.说明}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="述">
            时间线：登记 {res.时间线.登记} → 轮换 {res.时间线.轮换} → 有效期内下发{" "}
            {res.时间线.有效期内下发} → 撤销 {res.时间线.撤销} → 过期钟 {res.时间线.过期钟}
          </p>
        </>
      )}

      {直连 && (
        <>
          <h3 className="题" style={{ fontSize: "1rem" }}>
            代理戳直连对照（绑定负例 · 非绑定正例 · 删戳 · 豁免 · 并发）
          </h3>
          <table>
            <thead>
              <tr>
                <th>场景</th>
                <th>设备</th>
                <th>放行</th>
                <th>绑定</th>
                <th>戳号</th>
                <th>缺失戳编号</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {[
                ["网关绑定成功（落戳）", 直连.绑定设备键, true, true, 直连.网关绑定成功.戳号, ""],
                ["绑定后有戳直连", 直连.绑定设备键, 直连["直连放行（绑定）"].ok,
                  直连["直连放行（绑定）"].绑定, 直连["直连放行（绑定）"].戳号, ""],
                ["删戳后直连", 直连.绑定设备键, 直连["删戳后直连"].ok,
                  直连["删戳后直连"].绑定, "", 直连["删戳后直连"].缺失戳编号],
                ["带正确豁免票直连", 直连.绑定设备键, 直连.豁免放行.ok,
                  直连.豁免放行.绑定, 直连.豁免放行.戳号, ""],
                ["带错误豁免票直连", 直连.绑定设备键, 直连.错豁免票.ok,
                  直连.错豁免票.绑定, "", 直连.错豁免票.缺失戳编号],
                ["非绑定设备直连", 直连.非绑定设备键, 直连.非绑定直连.ok,
                  直连.非绑定直连.绑定, "", ""],
              ].map((r, i) => (
                <tr key={i}>
                  <td>{r[0]}</td>
                  <td className="淡">{r[1]}</td>
                  <td className={r[2] ? "好" : "坏"}>{String(r[2])}</td>
                  <td className={r[3] ? "好" : "淡"}>{String(r[3])}</td>
                  <td className="淡">{r[4] || "—"}</td>
                  <td className="坏">{r[5] || "—"}</td>
                  <td className="淡">
                    {r[0] === "删戳后直连"
                      ? `删戳后廊行新增 ${直连["删戳后廊行"].新增}（可区分）`
                      : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="述">
            并发抢锁：戳空行 {直连.并发.戳空行} · 并发令数 {直连.并发.并发令数} · 网关实例下线后绑定标记{" "}
            {直连.下线后绑定标记}（不清空）。
          </p>
        </>
      )}

      <h3 className="题" style={{ fontSize: "1rem" }}>
        代理登记表（物化，含有效期）
      </h3>
      <table>
        <thead>
          <tr>
            <th>代理键</th>
            <th>设备</th>
            <th>网关</th>
            <th>代理指纹</th>
            <th>状态</th>
            <th>生效时</th>
            <th>失效时</th>
            <th>撤销时</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.代理键}>
              <td>{r.代理键}</td>
              <td>{r.设备键}</td>
              <td>{r.网关键}</td>
              <td className="淡">{r.代理指纹}</td>
              <td className={r.状态 === "有效" ? "好" : "坏"}>{r.状态}</td>
              <td className="淡">{r.生效时}</td>
              <td className="淡">{r.失效时}</td>
              <td className="淡">{r.撤销时 || "—"}</td>
              <td>
                {r.状态 === "有效" && (
                  <button
                    className="铜钮"
                    onClick={() =>
                      post("/代理登记/撤销", { 代理键: r.代理键, 原因: "页面撤销" })
                        .then(() => {
                          setMsg(`已撤销 ${r.代理键}`);
                          刷();
                        })
                        .catch((e) => setMsg(String(e)))}
                  >
                    撤销
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
