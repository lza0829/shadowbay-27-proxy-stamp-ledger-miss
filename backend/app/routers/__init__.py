from app.routers.核心 import api
from app.routers.代理戳 import api as 戳api
from app.routers.网关 import api as 网关api

api.include_router(戳api)
api.include_router(网关api)
