import React, { useEffect, useState } from "react";
import { get } from "../api.js";

const 装 = (v) => (v === null || v === undefined || v === "" ? "—" : String(v));

export default function 页代理戳() {
  const [现场, set现场] = useState(null);
  const [策略, set策略] = useState(null);
  const [选中, set选中] = useState(null);
  const [抽屉, set抽屉] = useState(null);
  const [回执, set回执] = useState([]);
  const [err, setErr] = useState("");

  const 刷 = async () => {
    setErr("");
    try {
      const [a, b, c] = await Promise.all([
        get("/核证/代理戳"),
        get("/代理戳/策略"),
        get("/直连回执"),
      ]);
      set现场(a);
      set策略(b);
      set回执(c);
      if (a.条目?.length) {
        const 初 = 选中 && a.条目.find((x) => x.设备键 === 选中) ? 选中 : a.条目[0].设备键;
        set选中(初);
        set抽屉(await get(`/设备册/绑定?设备键=${encodeURIComponent(初)}`));
      } else {
        set抽屉(null);
      }
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  useEffect(() => {
    刷();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const 选 = async (键) => {
    set选中(键);
    set抽屉(await get(`/设备册/绑定?设备键=${encodeURIComponent(键)}`));
  };

  const 条目 = 现场?.条目 || [];
  const 有效 = 条目.filter((x) => x.valid).length;

  return (
    <div>
      <h2 className="题">代理戳核证</h2>
      <p className="述">
        只读核证：设备键、网关实例、豁免票有无、valid。网关绑定成功后必须落非空代理戳；
        绑定在册且无戳时直连一律失败且不落廊。证据单臂只看代理戳表，设备册只链戳号，不双写。
      </p>

      {err && <pre className="码">{err}</pre>}

      <div className="戳带">
        <div className="带项">
          <b>{条目.length}</b>
          <span>在册设备</span>
        </div>
        <div className="带项">
          <b className="好">{有效}</b>
          <span>直连可核有效戳</span>
        </div>
        <div className="带项">
          <b className="坏">{条目.length - 有效}</b>
          <span>缺戳（直连将拒）</span>
        </div>
        <div className="带项">
          <b className="票">{策略?.有效期秒 ?? "—"}</b>
          <span>有效期秒（策略）</span>
        </div>
        <div className="带项">
          <b>{回执.length}</b>
          <span>直连拒回执</span>
        </div>
        <div style={{ marginLeft: "auto", alignSelf: "center" }}>
          <button className="次" onClick={刷}>刷新</button>
        </div>
      </div>

      <h3 className="题" style={{ fontSize: "1rem" }}>设备 × 代理戳</h3>
      <table>
        <thead>
          <tr>
            <th>设备</th>
            <th>网关绑定</th>
            <th>网关实例</th>
            <th>代理戳</th>
            <th>戳号</th>
            <th>豁免票</th>
            <th>valid</th>
            <th>缺失戳编号</th>
            <th>消费</th>
          </tr>
        </thead>
        <tbody>
          {条目.map((r) => (
            <tr
              key={r.设备键}
              onClick={() => 选(r.设备键)}
              style={{ cursor: "pointer", background: r.设备键 === 选中 ? "rgba(212,137,74,0.07)" : undefined }}
            >
              <td>
                {r.别名 || r.设备键}
                <div className="淡">{r.设备键}</div>
              </td>
              <td className={r.网关绑定 === "已绑定" ? "好" : "淡"}>{r.网关绑定 || "—"}</td>
              <td className="淡">{装(r.网关实例)}</td>
              <td className="淡" style={{ maxWidth: 160, wordBreak: "break-all" }}>
                {装(r.代理戳)}
              </td>
              <td className="淡">{装(r.戳号)}</td>
              <td className={r.豁免票有无 ? "票" : "淡"}>{r.豁免票有无 ? "有" : "—"}</td>
              <td className={r.valid ? "好" : "坏"}>{String(r.valid)}</td>
              <td className={r.缺失戳编号 ? "坏" : "淡"}>{装(r.缺失戳编号)}</td>
              <td className="淡">{r.消费次数 ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {抽屉 && (
        <div className="抽屉">
          <h4>设备册抽屉 · {抽屉.别名}（{抽屉.设备键}）</h4>
          <div className="戳标">绑定标记</div>
          <div className={抽屉.网关绑定 === "已绑定" ? "好" : "淡"}>
            {抽屉.网关绑定 || "未绑定"} · 绑定戳号 {装(抽屉.绑定戳号)} ·
            {抽屉.绑定戳在册 ? " 戳在册" : " 戳不在册"}
          </div>
          <div className="戳标" style={{ marginTop: "0.5rem" }}>链戳详情（只链不复制）</div>
          <pre className="码">{抽屉.戳详情 ? JSON.stringify(抽屉.戳详情, null, 2) : "（无）"}</pre>
          <div className="戳标" style={{ marginTop: "0.5rem" }}>豁免票审计</div>
          <pre className="码">
            {抽屉.豁免票详情
              ? JSON.stringify(
                  {
                    豁免票: 抽屉.豁免票详情.豁免票,
                    网关实例: 抽屉.豁免票详情.网关实例,
                    直连指纹摘要: 抽屉.豁免票详情.直连指纹摘要,
                    失效时: 抽屉.豁免票详情.失效时,
                  },
                  null,
                  2
                )
              : "（无豁免票）"}
          </pre>
          <div className="戳标" style={{ marginTop: "0.5rem" }}>最近直连拒回执</div>
          <pre className="码">
            {抽屉.直连回执?.length
              ? JSON.stringify(抽屉.直连回执.slice(0, 3), null, 2)
              : "（无）"}
          </pre>
          <p className="注">只读 · 不双写：设备册仅链 戳号，戳摘要只在代理戳表一处。</p>
        </div>
      )}

      <h3 className="题" style={{ fontSize: "1rem" }}>直连拒回执（引用缺失戳编号）</h3>
      <table>
        <thead>
          <tr>
            <th>回执号</th>
            <th>设备</th>
            <th>动作</th>
            <th>缺失戳编号</th>
            <th>指纹摘要</th>
            <th>时刻</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          {回执.map((r) => (
            <tr key={r.回执号}>
              <td>{r.回执号}</td>
              <td>{r.设备键}</td>
              <td className="淡">{r.动作}</td>
              <td className="坏">{r.缺失戳编号 || "—"}</td>
              <td className="淡">{r.指纹摘要}</td>
              <td className="淡">{r.时刻}</td>
              <td className="淡">{r.说明}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
