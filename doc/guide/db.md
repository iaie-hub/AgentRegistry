# 数据库使用指南

## 概述

AgentRegistry 使用 SQLite 作为持久化存储，通过 `aiosqlite` 异步驱动访问。数据库分为两个独立文件，按数据重要性和生命周期隔离。

## 数据库划分

| 数据库 | 默认路径 | 环境变量 | 用途 |
|--------|----------|----------|------|
| **registry.db** | `data/registry.db` | `REGISTRY_DB_PATH` | 核心业务数据，不可丢失 |
| **registry_log.db** | `data/registry_log.db` | `REGISTRY_LOG_DB_PATH` | 日志与临时数据，可定期清理 |

### registry.db — 业务数据库

存储所有核心业务数据，丢失将导致系统不可用。需要备份。

当前包含的表：

| 表名 | 说明 |
|------|------|
| `users` | 用户账户（id, username, password_hash, role, approval_status, account_status, token_version, created_at, updated_at） |

### registry_log.db — 日志数据库

存储日志、临时状态和可回收数据。即使丢失也不影响核心业务功能（仅影响审计追溯和临时锁定状态）。可安全地定期清理或删除重建。

当前包含的表：

| 表名 | 说明 | 可否清理 |
|------|------|----------|
| `login_attempts` | 登录尝试记录，用于账户锁定判定（15分钟窗口） | ✅ 可随时清理，仅影响锁定判定 |
| `token_blocklist` | 已撤销的 JWT token ID，用于单次登出 | ✅ 过期条目自动清理，全部清理仅影响已登出 token 的阻断 |
| `audit_logs` | 安全审计日志（登录、用户管理、密码变更等） | ⚠️ 可清理，但会丢失审计追溯能力 |

## 新增表的规则

在开发新功能时，按以下原则决定表放在哪个数据库：

**放入 registry.db 的条件（满足任一）：**
- 数据丢失会导致业务中断（用户无法登录、Agent 无法注册等）
- 数据是实体的主记录（用户、Agent、协作、技能等）
- 数据被其他业务逻辑依赖

**放入 registry_log.db 的条件（满足任一）：**
- 数据丢失不影响核心功能
- 数据有时效性，需要定期回收
- 数据是操作记录/日志/统计类
- 数据可以从其他来源重建

## 代码中的使用方式

### 获取数据库路径

```python
import os

# 业务数据库
registry_db = os.environ.get("REGISTRY_DB_PATH", "data/registry.db")

# 日志数据库
log_db = os.environ.get("REGISTRY_LOG_DB_PATH", "data/registry_log.db")
```

### Repository 模式

所有数据库操作通过 Repository 类封装，遵循以下模式：

```python
import aiosqlite

class SqliteXxxRepository:
    """SQLite-backed xxx repository."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def initialize(self) -> None:
        """创建表（如果不存在）。应用启动时调用。"""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS xxx (
                    ...
                )
            """)
            await db.commit()

    async def some_operation(self, ...) -> ...:
        """具体操作使用参数化查询。"""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("INSERT INTO xxx VALUES (?, ?)", (a, b))
            await db.commit()
```

### 在 app.py 中注册

新 Repository 需要在 `src/agent_registry/api/app.py` 的 `_startup_repositories` 中初始化并挂载到 `app.state`：

```python
# 业务数据 → 使用 registry_db
xxx_repo = SqliteXxxRepository(registry_db)
await xxx_repo.initialize()
app.state.xxx_repo = xxx_repo

# 日志数据 → 使用 log_db
yyy_repo = SqliteYyyRepository(log_db)
await yyy_repo.initialize()
app.state.yyy_repo = yyy_repo
```

### 在路由中访问

```python
from fastapi import Request

@router.get("/xxx")
async def get_xxx(request: Request):
    repo = request.app.state.xxx_repo
    result = await repo.some_operation()
    return result
```

## 抽象层设计

每个 Repository 实现对应一个 Protocol 接口（位于同包的 `repository.py`），确保：

1. 方法签名仅使用语言原生类型和领域对象
2. 不暴露数据库引擎特定类型
3. 未来可替换为 PostgreSQL 实现而不改动业务逻辑

```python
from typing import Protocol

class XxxRepository(Protocol):
    async def create(self, data: XxxCreate) -> Xxx: ...
    async def get_by_id(self, id: str) -> Xxx | None: ...
```

## SQL 规范

- **必须使用参数化查询**（`?` 占位符），禁止字符串拼接
- 表名使用 snake_case
- 主键统一使用 `id TEXT PRIMARY KEY`（UUID v4 字符串）
- 时间戳统一使用 ISO 8601 格式的 TEXT 类型
- 布尔值使用 INTEGER（0/1）
- 枚举值使用 TEXT + CHECK 约束

## 备份策略建议

- `registry.db`：建议定期备份（每日），恢复后系统可正常运行
- `registry_log.db`：无需备份，丢失后系统自动重建空表

## 环境变量汇总

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `REGISTRY_DB_PATH` | `data/registry.db` | 业务数据库路径 |
| `REGISTRY_LOG_DB_PATH` | `data/registry_log.db` | 日志数据库路径 |
| `AUTH_SECRET_KEY` | `dev-insecure-secret-key-change-in-production` | JWT 签名密钥（生产环境必须修改） |
