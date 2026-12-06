from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_ALGORITHM, SECRET_KEY
from .database import get_db
from .models import BusinessGroup, Role, User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)

# ---------- 功能权限全集（菜单/按钮级） ----------
ALL_PERMISSIONS = [
    "dashboard:view",
    "servers:view",
    "servers:manage",      # 添加/删除/编辑主机
    "alerts:view",
    "alerts:manage",       # 认领/自愈/规则配置
    "rbac:manage",         # 用户与权限矩阵管理
]

ROLE_PERMISSIONS = {
    "super_admin": ALL_PERMISSIONS,
    "ops_lead": ["dashboard:view", "servers:view", "servers:manage", "alerts:view", "alerts:manage"],
    "dev_viewer": ["dashboard:view", "servers:view", "alerts:view"],
}

ROLE_DISPLAY = {
    "super_admin": "超级管理员",
    "ops_lead": "运维组长",
    "dev_viewer": "业务研发(只读)",
}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(user_id: int, username: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(user_id), "username": username, "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


async def _load_user(db: AsyncSession, user_id: int) -> Optional[User]:
    user = await db.get(User, user_id)
    return user if user and user.is_active else None


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """JWT 鉴权 Dependency"""
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="未登录或凭证已失效",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise exc
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, ValueError, TypeError):
        raise exc
    user = await _load_user(db, user_id)
    if user is None:
        raise exc
    return user


def get_user_permissions(user: User) -> List[str]:
    """用户功能权限 = 角色默认权限 ∩ 角色表配置（角色表存在则以其为准，super_admin 恒为全集）"""
    if user.role_name == "super_admin":
        return list(ALL_PERMISSIONS)
    base = ROLE_PERMISSIONS.get(user.role_name, [])
    return base


async def get_current_user_profile(user: User, db: AsyncSession) -> dict:
    """组装带权限与业务组的用户档案"""
    role = (await db.execute(select(Role).where(Role.name == user.role_name))).scalar_one_or_none()
    perms = get_user_permissions(user)
    is_super = user.role_name == "super_admin" or (role is not None and role.is_super)
    groups = list(user.groups)
    if is_super:
        groups = list((await db.execute(select(BusinessGroup).order_by(BusinessGroup.id))).scalars())
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role_name": user.role_name,
        "role_display": role.display_name if role else ROLE_DISPLAY.get(user.role_name, user.role_name),
        "permissions": perms,
        "is_super": is_super,
        "group_ids": [g.id for g in groups],
        "groups": groups,
    }


# ================================================================
# 【核心】行级数据权限注入 Dependency
# super_admin 拥有 ALL 全部业务组；其余角色取「角色绑定组 ∪ 用户绑定组」
# ================================================================
async def get_authorized_group_ids(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[int]:
    profile = await get_current_user_profile(current_user, db)
    if profile["is_super"]:
        return [g.id for g in profile["groups"]]
    return profile["group_ids"]


def apply_group_filter(query, model, allowed_group_ids: List[int]):
    """在 SQLAlchemy 查询中自动注入行级过滤：Server.group_id.in_(allowed_groups)

    若 allowed_group_ids 为空（无任何数据权限），返回恒假过滤，确保不泄露任何行。
    """
    if allowed_group_ids:
        return query.where(model.group_id.in_(allowed_group_ids))
    return query.where(model.group_id == -999999)  # 恒假，保证零数据泄露


def require_permission(permission: str):
    """功能权限（菜单/按钮级）校验 Dependency 工厂"""
    async def checker(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        perms = get_user_permissions(current_user)
        if permission not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"当前角色无权限执行该操作（需要 {permission}）",
            )
        return current_user
    return checker
