from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import schemas
from ..auth import (
    ALL_PERMISSIONS,
    ROLE_DISPLAY,
    create_access_token,
    get_current_user,
    get_current_user_profile,
    hash_password,
    require_permission,
    verify_password,
)
from ..database import get_db
from ..models import BusinessGroup, Role, User

router = APIRouter(tags=["auth-users"])


@router.post("/auth/login", response_model=schemas.TokenResponse)
async def login(body: schemas.LoginRequest, db: AsyncSession = Depends(get_db)):
    user = (
        await db.execute(select(User).where(User.username == body.username))
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已被禁用")
    profile = await get_current_user_profile(user, db)
    token = create_access_token(user.id, user.username)
    return {"access_token": token, "token_type": "bearer", "user": profile}


@router.get("/auth/me", response_model=schemas.UserProfile)
async def me(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await get_current_user_profile(current_user, db)


# ---------- 用户管理 ----------
@router.get("/users")
async def list_users(
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    users = (await db.execute(select(User).order_by(User.id))).scalars().all()
    return [
        {
            "id": u.id, "username": u.username, "full_name": u.full_name,
            "role_name": u.role_name, "is_active": u.is_active,
            "group_ids": [g.id for g in u.groups],
            "groups": [{"id": g.id, "code": g.code, "name": g.name} for g in u.groups],
        }
        for u in users
    ]


@router.post("/users")
async def create_user(
    body: schemas.UserCreate,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    if (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="用户名已存在")
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        role_name=body.role_name,
    )
    if body.group_ids:
        groups = (await db.execute(
            select(BusinessGroup).where(BusinessGroup.id.in_(body.group_ids))
        )).scalars().all()
        user.groups = list(groups)
    db.add(user)
    await db.flush()
    return {"id": user.id, "message": "用户创建成功"}


@router.put("/users/{user_id}")
async def update_user(
    user_id: int,
    body: schemas.UserUpdate,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.role_name is not None:
        user.role_name = body.role_name
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.password:
        user.password_hash = hash_password(body.password)
    if body.group_ids is not None:
        groups = (await db.execute(
            select(BusinessGroup).where(BusinessGroup.id.in_(body.group_ids))
        )).scalars().all()
        user.groups = list(groups)
    return {"message": "用户更新成功"}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user.role_name == "super_admin":
        raise HTTPException(status_code=400, detail="不允许删除超级管理员账号")
    await db.delete(user)
    return {"message": "用户已删除"}


# ---------- 角色 / 业务组 / 权限矩阵 ----------
@router.get("/roles", response_model=list[schemas.RoleOut])
async def list_roles(_: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    roles = (await db.execute(select(Role).order_by(Role.id))).scalars().all()
    return [
        {
            "id": r.id, "name": r.name, "display_name": r.display_name,
            "description": r.description, "permissions": r.permissions or [],
            "is_super": r.is_super, "group_ids": [g.id for g in r.groups],
        }
        for r in roles
    ]


BUILTIN_ROLE_NAMES = ("super_admin", "ops_lead", "dev_viewer")


@router.post("/roles", response_model=schemas.RoleOut)
async def create_role(
    body: schemas.RoleCreate,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    """创建自定义角色（功能权限 + 业务组数据权限）"""
    import re

    name = (body.name or "").strip().lower()
    if not name or not re.fullmatch(r"[a-z0-9_\-]{2,32}", name):
        raise HTTPException(
            status_code=400,
            detail="角色标识必填，仅允许 2-32 位小写字母/数字/下划线/连字符",
        )
    if name in BUILTIN_ROLE_NAMES:
        raise HTTPException(status_code=400, detail="该角色标识为系统内置，不可使用")
    if (await db.execute(select(Role).where(Role.name == name))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="角色标识已存在")

    # 校验功能权限合法性
    valid_perms = set(ALL_PERMISSIONS)
    perms = [p for p in (body.permissions or []) if p in valid_perms]

    role = Role(
        name=name,
        display_name=(body.display_name or name).strip(),
        description=(body.description or "").strip(),
        permissions=perms,
        is_super=False,
    )
    if body.group_ids:
        groups = (await db.execute(
            select(BusinessGroup).where(BusinessGroup.id.in_(body.group_ids))
        )).scalars().all()
        role.groups = list(groups)
    db.add(role)
    await db.flush()
    return {
        "id": role.id, "name": role.name, "display_name": role.display_name,
        "description": role.description, "permissions": role.permissions or [],
        "is_super": False, "group_ids": [g.id for g in role.groups],
    }


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: int,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    role = await db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="角色不存在")
    if role.name in BUILTIN_ROLE_NAMES:
        raise HTTPException(status_code=400, detail="系统内置角色不允许删除")
    users_in_role = (await db.execute(
        select(User).where(User.role_name == role.name)
    )).scalars().all()
    if users_in_role:
        names = ", ".join(u.username for u in users_in_role)
        raise HTTPException(status_code=400, detail=f"仍有用户使用该角色（{names}），请先调整其角色")
    await db.delete(role)
    return {"message": f"角色 {role.display_name} 已删除"}


@router.put("/roles/{role_id}")
async def update_role(
    role_id: int,
    body: schemas.RoleUpdate,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    role = await db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="角色不存在")
    if role.name == "super_admin":
        raise HTTPException(status_code=400, detail="超级管理员权限矩阵不允许修改")
    if body.display_name is not None:
        role.display_name = body.display_name
    if body.description is not None:
        role.description = body.description
    if body.permissions is not None:
        role.permissions = body.permissions
    if body.group_ids is not None:
        groups = (await db.execute(
            select(BusinessGroup).where(BusinessGroup.id.in_(body.group_ids))
        )).scalars().all()
        role.groups = list(groups)
    return {"message": "角色权限矩阵已更新"}


@router.get("/groups", response_model=list[schemas.BusinessGroupOut])
async def list_groups(_: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(BusinessGroup).order_by(BusinessGroup.id))).scalars().all()


@router.put("/groups/{group_id}", response_model=schemas.BusinessGroupOut)
async def update_group(
    group_id: int,
    body: dict,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    """编辑业务组（中文名称/描述；code 作为标识不可修改）"""
    g = await db.get(BusinessGroup, group_id)
    if g is None:
        raise HTTPException(status_code=404, detail="业务组不存在")
    if body.get("name"):
        g.name = body["name"].strip()
    if "description" in body and body.get("description") is not None:
        g.description = body["description"].strip()
    await db.flush()
    return g


@router.post("/groups", response_model=schemas.BusinessGroupOut)
async def create_group(
    body: dict,
    _: User = Depends(require_permission("rbac:manage")),
    db: AsyncSession = Depends(get_db),
):
    code = (body.get("code") or "").strip()
    name = (body.get("name") or "").strip()
    if not code or not name:
        raise HTTPException(status_code=400, detail="code 与 name 必填")
    if (await db.execute(select(BusinessGroup).where(BusinessGroup.code == code))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="业务组 code 已存在")
    g = BusinessGroup(code=code, name=name, description=body.get("description", ""))
    db.add(g)
    await db.flush()
    return g
