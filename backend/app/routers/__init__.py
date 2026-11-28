from app.routers.核心 import api
from app.routers.网关 import api as 网关api

api.include_router(网关api)
