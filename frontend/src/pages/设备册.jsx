import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 设备册() {
  const [rows, setRows] = useState([]);
  const [绑定, set绑定] = useState(null);
  const 刷 = () => get("/设备册").then(setRows);
  useEffect(() => {
    刷();
  }, []);
  const 看绑定 = (键) =>
    get(`/设备册/绑定?设备键=${encodeURIComponent(键)}`).then(set绑定);
  return (
    <div>
      <h2 className="题">设备册</h2>
      <p className="述">
        入册后才有影子台与指令廊；在线态决定直达或积压。网关绑定成功后设备册标记「已绑定」并链代理戳戳号——
        只链号不复制戳摘要；绑定标记不会因删戳或网关实例下线而清空。
      </p>
      <div className="行">
        <button className="主钮" onClick={() => post("/演示/入册").then(刷)}>
          登记演示设备
        </button>
        <button onClick={刷}>刷新</button>
      </div>
      <table>
        <thead>
          <tr>
            <th>设备键</th>
            <th>别名</th>
            <th>在线</th>
            <th>凭证指纹</th>
            <th>网关绑定</th>
            <th>绑定戳号</th>
            <th>更新时</th>
            <th>戳</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.设备键}>
              <td>{r.设备键}</td>
              <td>{r.别名}</td>
              <td className={r.在线 === "在线" ? "好" : "淡"}>{r.在线}</td>
              <td className="淡">{r.凭证指纹}</td>
              <td className={r.网关绑定 === "已绑定" ? "好" : "淡"}>
                {r.网关绑定 || "—"}
              </td>
              <td className="淡">{r.绑定戳号 || "—"}</td>
              <td className="淡">{r.更新时}</td>
              <td>
                <button className="次" onClick={() => 看绑定(r.设备键)}>
                  看戳
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {绑定 && (
        <div className="抽屉">
          <h4>代理戳抽屉 · {绑定.别名}（{绑定.设备键}）</h4>
          <div className="戳标">绑定标记</div>
          <div className={绑定.网关绑定 === "已绑定" ? "好" : "淡"}>
            {绑定.网关绑定 || "未绑定"} · 网关实例 {绑定.网关实例 || "—"} · 绑定时刻{" "}
            {绑定.绑定时刻 || "—"}
          </div>
          <div className="戳标" style={{ marginTop: "0.5rem" }}>
            链戳详情 · {绑定.绑定戳在册 ? "戳在册" : "戳不在册"}
          </div>
          <pre className="码">{绑定.戳详情 ? JSON.stringify(绑定.戳详情, null, 2) : "（无）"}</pre>
          <p className="注">
            设备册只链戳号；戳摘要、网关实例审计、消费计数均以代理戳表为准（禁止双写）。
          </p>
        </div>
      )}
    </div>
  );
}
