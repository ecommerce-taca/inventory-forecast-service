from fastapi import Header, HTTPException

def failure(status, code, message):
    raise HTTPException(status_code=status, detail={"code":code,"message":message})

async def seller_scope(x_user_shop_scope: str | None = Header(default=None),
                       x_user_roles: str | None = Header(default=None)):
    # These headers must be overwritten by the trusted Kong JWT plugin.
    if not x_user_shop_scope or not x_user_roles:
        failure(401,"FORECAST_UNAUTHENTICATED","Missing gateway identity")
    roles = {r.strip().upper() for r in x_user_roles.split(",")}
    if not roles.intersection({"SELLER","SELLER_STAFF"}):
        failure(403,"FORECAST_FORBIDDEN","Seller role required")
    return x_user_shop_scope

async def admin_scope(x_user_roles: str | None = Header(default=None)):
    if not x_user_roles:
        failure(401,"FORECAST_UNAUTHENTICATED","Missing gateway identity")
    if not {"SUPER_ADMIN","ADMIN"}.intersection({r.strip().upper() for r in x_user_roles.split(",")}):
        failure(403,"FORECAST_FORBIDDEN","Admin role required")

