# 影湾 Shadowbay

系统与底层 · IoT 开发底座。

- 前端 http://127.0.0.1:7100
- 接口 http://127.0.0.1:12100

```powershell
docker compose up -d --build
```

本机开发：

```powershell
# 后端
cd backend
pip install -r requirements.txt
$env:预置目录 = (Resolve-Path ..\fixtures)
uvicorn app.main:app --reload --port 12100

# 前端
cd frontend
npm install
npm run dev
```

## 代理戳与直连旁路（nn27）

网关转发成功必须落非空代理戳（设备键、网关实例、代理戳、绑定标记、戳时），与转发回执、指令廊、设备册绑定同一事务。绑定在册的设备直连下发/上报必须消化代理戳：缺戳失败闭、不落廊，回执引用缺失戳编号；邻设备戳禁止串用；非绑定设备直连免误伤。证据只在代理戳表一处，设备册只链戳号，禁止双写；网关实例下线不清空绑定标记。

自动化验证：

```powershell
cd backend
.venv\Scripts\python 验证_代理戳直连.py   # 代理戳 / 直连旁路
.venv\Scripts\python 验证_网关代理转发.py
```

夹具见 `fixtures/proxy_direct/`（绑定负例、非绑定正例、删戳对照、并发抢锁、豁免对照）。
