# Design Document: 用户认证与基于角色的访问控制 (RBAC)

## Overview

本设计文档描述 AgentRegistry 系统的用户认证与 RBAC 功能的技术实现方案。该功能为现有的 FastAPI 后端和 Vue 3 前端添加完整的用户管理、JWT 认证、角色权限控制和审计日志能力。

### 技术栈对齐

- **后端**: Python 3.11+, FastAPI, Pydantic v2, structlog
- **前端**: Vue 3 (Composition API), Vue Router 4, Tailwind CSS 3, TypeScript, Vite
- **数据库**: SQLite (通过 `aiosqlite` 异步驱动) + 抽象仓库接口
- **认证**: JWT (PyJWT), bcrypt (passlib)
- **测试**: pytest + pytest-asyncio (后端), Vitest (前端)

### 设计决策与权衡

1. **单一 24 小时 JWT，无 Refresh Token**: 简化架构，用户 24 小时后需重新登录。未来可迭代添加 Refresh Token。
2. **token_version 机制实现全局令牌撤销**: 用户记录中维护 `token_version` 整数字段，密码修改/账户挂起/删除时递增该值，验证时比对 token 中的版本号与数据库当前版本号。
3. **轻量级 Token_Blocklist 仅用于单次登出**: 仅存储 `jti` (JWT ID) 用于单次登出场景，条目设置 TTL 自动清理。
4. **被拒绝用户记录保留**: rejected 状态的用户记录保留在数据库中，用户名保持占用，直到 Admin 显式删除。

## Architecture

### 系统架构图

```mermaid
graph TB
    subgraph Frontend["Vue 3 Frontend"]
        LP[Login_Page]
        RP[Registration_Page]
        ULP[User_List_Page]
        NS[Navigation_Sidebar]
        RG[Route Guard]
        TS[Token Store]
    end

    subgraph Backend["FastAPI Backend"]
        subgraph Middleware
            AM[Auth Middleware]
            RBAC[RBAC_Engine]
        end
        subgraph Services
            AS[Auth_Service]
            US[User Management]
            AL[Audit_Logger]
        end
        subgraph Persistence
            UR[User Repository Interface]
            SR[SQLite Repository]
            TB[Token_Blocklist]
        end
    end

    subgraph Storage["SQLite Database"]
        UT[users table]
        BT[token_blocklist table]
        AT[audit_logs table]
    end

    LP --> |HTTPS| AS
    RP --> |HTTPS| AS
    ULP --> |HTTPS| US
    RG --> TS
    AM --> RBAC
    AS --> UR
    US --> UR
    AS --> TB
    AL --> UR
    UR --> SR
    SR --> UT
    TB --> BT
    AL --> AT
```

### 请求处理流程

```mermaid
sequenceDiagram
    participant C as Client (Vue)
    participant M as Auth Middleware
    participant R as RBAC_Engine
    participant S as Auth_Service
    participant DB as User_Store (SQLite)

    C->>M: Request with JWT in Authorization header
    M->>M: 验证 JWT 签名和过期时间
    M->>DB: 查询 token_blocklist (by jti)
    alt Token in blocklist
        M-->>C: 401 Unauthorized
    end
    M->>DB: 查询用户 token_version
    alt token.token_version < user.token_version
        M-->>C: 401 Unauthorized
    end
    M->>R: 传递用户角色和请求路径
    R->>R: 检查角色权限
    alt 权限不足
        R-->>C: 403 Forbidden
    end
    R->>S: 转发至业务处理
    S->>DB: 执行业务操作
    S-->>C: 200 OK + Response
```

## Components and Interfaces

### 后端模块结构

```
src/agent_registry/
├── auth/
│   ├── __init__.py
│   ├── service.py          # Auth_Service: 登录、注册、令牌签发
│   ├── middleware.py       # JWT 验证中间件
│   ├── rbac.py             # RBAC_Engine: 角色权限判定
│   ├── password.py         # Password_Hasher: bcrypt 哈希
│   ├── token.py            # JWT 签发与验证工具
│   └── init_guard.py       # Init_Guard: 初始化状态检测
├── user/
│   ├── __init__.py
│   ├── service.py          # 用户管理业务逻辑
│   ├── repository.py       # 抽象仓库接口 (Protocol)
│   ├── sqlite_repository.py # SQLite 实现
│   └── models.py           # 用户领域模型
├── audit/
│   ├── __init__.py
│   ├── logger.py           # Audit_Logger
│   ├── repository.py       # 审计日志仓库接口
│   └── sqlite_repository.py # SQLite 实现
└── api/
    ├── auth_routes.py      # 认证相关 API 端点
    └── user_routes.py      # 用户管理 API 端点
```

### 前端模块结构

```
ui/src/
├── views/
│   ├── LoginView.vue       # 登录 + 初始化 + 注册
│   └── UserListView.vue    # 用户列表管理页面
├── composables/
│   ├── useAuth.ts          # 认证状态管理
│   └── useUsers.ts         # 用户管理 API 调用
├── api/
│   └── auth.ts             # 认证相关 HTTP 请求
├── router/
│   └── guards.ts           # 路由守卫
└── types/
    └── auth.ts             # 认证相关类型定义
```

### 核心接口定义

#### UserRepository Protocol (Python)

```python
from typing import Protocol, Optional
from .models import User, UserCreate, UserUpdate, UserFilter

class UserRepository(Protocol):
    """用户数据仓库抽象接口。"""

    async def create(self, user: UserCreate) -> User: ...
    async def get_by_id(self, user_id: str) -> Optional[User]: ...
    async def get_by_username(self, username: str) -> Optional[User]: ...
    async def update(self, user_id: str, data: UserUpdate) -> User: ...
    async def delete(self, user_id: str) -> None: ...
    async def list(self, offset: int = 0, limit: int = 20, 
                   filter: Optional[UserFilter] = None) -> tuple[list[User], int]: ...
    async def count_by_role(self, role: str, account_status: str = "active") -> int: ...
    async def increment_token_version(self, user_id: str) -> int: ...
```

#### TokenBlocklist Protocol

```python
class TokenBlocklistRepository(Protocol):
    """令牌撤销列表仓库接口。"""

    async def add(self, jti: str, expires_at: datetime) -> None: ...
    async def exists(self, jti: str) -> bool: ...
    async def cleanup_expired(self) -> int: ...
```

#### AuditLogRepository Protocol

```python
class AuditLogRepository(Protocol):
    """审计日志仓库接口。"""

    async def append(self, entry: AuditEntry) -> None: ...
    async def list_by_user(self, user_id: str, offset: int = 0, 
                           limit: int = 50) -> tuple[list[AuditEntry], int]: ...
```

#### RBAC_Engine 权限矩阵

| 端点模式 | Admin | Operator | Viewer |
|---------|-------|----------|--------|
| `GET /api/v1/agents/**` | ✅ | ✅ | ✅ |
| `POST/PUT/DELETE /api/v1/agents/**` | ✅ | ✅ | ❌ |
| `GET /api/v1/coworks/**` | ✅ | ✅ | ✅ |
| `POST/PUT/DELETE /api/v1/coworks/**` | ✅ | ✅ | ❌ |
| `GET /api/v1/messages/**` | ✅ | ✅ | ✅ |
| `POST /api/v1/messages/**` | ✅ | ✅ | ❌ |
| `GET /api/v1/stats/**` | ✅ | ✅ | ✅ |
| `*/api/v1/users/**` | ✅ | ❌ | ❌ |
| `*/api/v1/auth/change-password` | ✅ | ✅ | ✅ |

### Auth Middleware 处理链

1. 排除公开端点 (`/api/v1/auth/login`, `/api/v1/auth/register`, `/api/v1/auth/init-status`, `/api/v1/auth/init`)
2. 从 `Authorization: Bearer <token>` 提取 JWT
3. 验证 JWT 签名 (HMAC-SHA256) 和过期时间
4. 检查 `jti` 是否在 Token_Blocklist 中
5. 从数据库查询用户当前 `token_version`，与 token claims 中的 `token_version` 比对
6. 检查用户 `account_status` 是否为 `active`
7. 将用户信息注入 `request.state.current_user`
8. 交由 RBAC_Engine 进行权限判定

## Data Models

### 数据库表结构

#### users 表

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | TEXT | PRIMARY KEY | UUID v4 |
| username | TEXT | UNIQUE, NOT NULL, 1-64 chars | 用户名 |
| password_hash | TEXT | NOT NULL, max 255 chars | bcrypt 哈希 |
| role | TEXT | NOT NULL, CHECK IN ('admin','operator','viewer') | 用户角色 |
| approval_status | TEXT | NOT NULL, DEFAULT 'approved', CHECK IN ('pending','approved','rejected') | 审核状态 |
| account_status | TEXT | NOT NULL, DEFAULT 'active', CHECK IN ('active','suspended') | 账户状态 |
| token_version | INTEGER | NOT NULL, DEFAULT 0 | 令牌版本号，递增以全局撤销 |
| created_at | TEXT | NOT NULL | ISO 8601 时间戳 |
| updated_at | TEXT | NOT NULL | ISO 8601 时间戳 |

#### token_blocklist 表

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| jti | TEXT | PRIMARY KEY | JWT ID |
| expires_at | TEXT | NOT NULL | 原始 JWT 过期时间，用于 TTL 清理 |
| created_at | TEXT | NOT NULL | 加入 blocklist 的时间 |

#### audit_logs 表

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | TEXT | PRIMARY KEY | UUID v4 |
| timestamp | TEXT | NOT NULL | ISO 8601 时间戳 |
| actor_user_id | TEXT | NOT NULL | 执行操作的用户 ID |
| target_user_id | TEXT | NULL | 被影响的用户 ID |
| action_type | TEXT | NOT NULL | 操作类型枚举 |
| action_detail | TEXT | NULL | 操作详情 JSON |
| source_ip | TEXT | NULL | 来源 IP 地址 |

#### login_attempts 表 (账户锁定支持)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| username | TEXT | NOT NULL | 目标用户名 |
| attempt_time | TEXT | NOT NULL | 尝试时间 |
| success | INTEGER | NOT NULL | 0=失败, 1=成功 |

### Pydantic 领域模型

```python
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime
import uuid

class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str = Field(min_length=1, max_length=64)
    password_hash: str = Field(max_length=255)
    role: Literal["admin", "operator", "viewer"]
    approval_status: Literal["pending", "approved", "rejected"] = "approved"
    account_status: Literal["active", "suspended"] = "active"
    token_version: int = 0
    created_at: datetime
    updated_at: datetime

class UserPublic(BaseModel):
    """不含密码哈希的用户公开信息。"""
    id: str
    username: str
    role: Literal["admin", "operator", "viewer"]
    approval_status: Literal["pending", "approved", "rejected"]
    account_status: Literal["active", "suspended"]
    created_at: datetime
    updated_at: datetime

class TokenClaims(BaseModel):
    """JWT Token 声明结构。"""
    sub: str          # user_id
    username: str
    role: str
    token_version: int
    jti: str          # JWT ID (UUID)
    iat: int          # issued at (unix timestamp)
    exp: int          # expiration (unix timestamp)

class AuditEntry(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime
    actor_user_id: str
    target_user_id: Optional[str] = None
    action_type: str
    action_detail: Optional[str] = None
    source_ip: Optional[str] = None
```

### API 端点设计

| 方法 | 路径 | 说明 | 认证 |
|------|------|------|------|
| GET | `/api/v1/auth/init-status` | 检查系统是否已初始化 | 无 |
| POST | `/api/v1/auth/init` | 初始化 Admin 账户 | 无 |
| POST | `/api/v1/auth/login` | 用户登录 | 无 |
| POST | `/api/v1/auth/register` | 用户自助注册 | 无 |
| POST | `/api/v1/auth/logout` | 用户登出 | JWT |
| POST | `/api/v1/auth/change-password` | 修改密码 | JWT |
| GET | `/api/v1/users` | 获取用户列表 | Admin |
| POST | `/api/v1/users` | 创建用户 | Admin |
| GET | `/api/v1/users/{id}` | 获取用户详情 | Admin |
| PUT | `/api/v1/users/{id}/role` | 更新用户角色 | Admin |
| PUT | `/api/v1/users/{id}/approval` | 审核用户 | Admin |
| PUT | `/api/v1/users/{id}/status` | 挂起/恢复用户 | Admin |
| POST | `/api/v1/users/{id}/reset-password` | 重置用户密码 | Admin |
| DELETE | `/api/v1/users/{id}` | 删除用户 | Admin |
| GET | `/api/v1/users/{id}/audit-logs` | 获取用户审计日志 | Admin |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: 密码验证边界正确性

*For any* 字符串 s，密码验证函数接受 s 当且仅当 `8 <= len(s) <= 128`。长度小于 8 或大于 128 的任何字符串都应被拒绝，长度在 8-128 范围内的任何字符串都应被接受。

**Validates: Requirements 1.6, 2.1, 2.5, 11.4, 12.3**

### Property 2: 密码哈希使用 bcrypt 且代价因子 >= 12

*For any* 有效密码字符串，经过 Password_Hasher 处理后的输出应以 bcrypt 标识前缀开头，且代价因子（cost factor）数值不小于 12。

**Validates: Requirements 2.3, 12.7**

### Property 3: 登录凭据验证正确性

*For any* 已存在的用户记录和任意密码字符串 p，登录验证成功当且仅当 p 与该用户存储的密码哈希匹配、且用户 approval_status 为 approved、且 account_status 为 active。

**Validates: Requirements 4.1, 11.5, 11.6, 14.5**

### Property 4: 登录错误消息不可区分性

*For any* 登录失败场景（用户名不存在 vs 密码错误），Auth_Service 返回的错误响应（HTTP 状态码、错误消息结构和内容）应完全相同，不泄露是用户名还是密码导致的失败。

**Validates: Requirements 4.4, 4.5**

### Property 5: JWT Token 声明正确性

*For any* 成功登录操作，签发的 JWT_Token 应包含正确的 sub (user_id)、username、role、token_version 和 jti 声明，且 `exp - iat == 86400`（24 小时）。

**Validates: Requirements 4.2, 4.3**

### Property 6: JWT 签名验证完整性

*For any* JWT token，验证通过当且仅当签名正确且未过期且 jti 不在 blocklist 中且 token_version >= 用户当前 token_version。对 token 任意字节的篡改都应导致验证失败。

**Validates: Requirements 5.2, 13.6**

### Property 7: RBAC 权限矩阵一致性

*For any* (角色, 端点路径, HTTP 方法) 三元组，RBAC_Engine 的授权决策应严格匹配预定义的权限矩阵：Admin 允许所有操作；Operator 允许非用户管理端点的所有方法；Viewer 仅允许非用户管理端点的 GET 请求。不匹配时返回 HTTP 403。

**Validates: Requirements 6.2, 6.3, 6.4, 6.5, 7.8, 10.3, 10.9**

### Property 8: 认证优先于授权

*For any* 受保护端点的请求，若 JWT_Token 缺失、过期或签名无效，系统应返回 HTTP 401，且不执行任何权限检查逻辑。

**Validates: Requirements 6.6**

### Property 9: 用户名唯一性约束

*For any* 已存在于 User_Store 中的用户名 u，尝试创建另一个用户名为 u 的用户（无论通过管理员创建还是自助注册）应被拒绝并返回用户名已占用的领域特定错误。

**Validates: Requirements 7.2, 8.6, 11.3**

### Property 10: 用户记录 CRUD 完整性

*For any* 有效的用户创建参数（唯一用户名 1-64 字符、密码 8-128 字符、有效角色），创建操作应成功并返回包含所有必需字段的用户记录；随后通过 ID 查询应返回相同数据（不含 password_hash）；删除后查询应返回 not-found 错误。

**Validates: Requirements 7.1, 7.3, 7.5, 7.6, 8.3, 8.7**

### Property 11: 最后一个活跃 Admin 保护

*For any* 系统状态，若仅存在一个 account_status 为 active 且 role 为 admin 的用户，则对该用户的删除操作和挂起操作都应被拒绝。

**Validates: Requirements 7.7, 14.7**

### Property 12: 分页查询正确性

*For any* 包含 N 条用户记录的 User_Store，使用 offset 和 limit 参数查询时，返回结果数量应等于 `min(limit, max(0, N - offset))`，且 limit 被限制在 1-100 范围内（默认 20）。

**Validates: Requirements 8.8**

### Property 13: SQL 注入防护

*For any* 包含 SQL 注入模式的字符串（如 `'; DROP TABLE users; --`、`" OR 1=1`）作为用户名或密码输入，系统应安全处理而不执行注入的 SQL 语句，数据库状态不受影响。

**Validates: Requirements 8.5, 15.8**

### Property 14: 路由守卫重定向保留原始 URL

*For any* 受保护路由路径 P，未认证用户访问 P 时应被重定向至登录页面，且原始路径 P 应作为 returnUrl 参数保留，以便认证后重定向回去。

**Validates: Requirements 9.2**

### Property 15: 注册用户默认状态正确性

*For any* 通过自助注册创建的用户，其 role 应为 "viewer"、approval_status 应为 "pending"、account_status 应为 "active"。通过管理员创建的用户，其 approval_status 应直接为 "approved"。

**Validates: Requirements 6.8, 11.2, 11.11, 14.2**

### Property 16: 审核状态转换正确性

*For any* approval_status 为 "pending" 的用户，Admin 执行"通过"操作后状态应变为 "approved"，执行"拒绝"操作后状态应变为 "rejected"。状态变更后，用户的登录能力应与新状态一致。

**Validates: Requirements 11.8, 11.9**

### Property 17: 账户状态转换与令牌撤销

*For any* 用户，当 token_version 被递增时（由密码修改、管理员重置密码、账户挂起、账户删除触发），所有使用旧 token_version 签发的 JWT_Token 在后续请求验证中应被拒绝（返回 401）。

**Validates: Requirements 12.4, 12.6, 13.3, 13.4, 13.8, 14.6**

### Property 18: Token Blocklist TTL 清理

*For any* Token_Blocklist 中的条目，当其对应的 JWT 原始过期时间已到达时，cleanup 操作应移除该条目。未过期的条目应被保留。

**Validates: Requirements 13.7**

### Property 19: 单次登出 Blocklist 有效性

*For any* 登出操作，当前 token 的 jti 应被加入 Token_Blocklist，此后携带该 jti 的请求应被拒绝（返回 401），但同一用户使用新签发的 token（不同 jti）应能正常访问。

**Validates: Requirements 13.2, 5.4**

### Property 20: Admin 不能挂起自身

*For any* Admin 用户，尝试挂起自己的账户应被拒绝并返回明确的错误消息。

**Validates: Requirements 14.9**

### Property 21: 审计日志完整性与不可变性

*For any* 安全相关事件（登录成功/失败、账户锁定、登出、用户创建/删除、角色变更、审核、密码修改/重置、挂起/恢复），系统应创建包含 timestamp、actor_user_id、target_user_id、action_type、action_detail、source_ip 所有字段的审计日志条目，且该条目一旦创建即不可通过应用程序修改或删除。

**Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.7**

### Property 22: 审计日志按用户查询正确性

*For any* 用户 U，查询与 U 相关的审计日志应返回所有 actor_user_id = U.id 或 target_user_id = U.id 的条目，不遗漏也不包含无关条目。

**Validates: Requirements 15.6**

### Property 23: 账户锁定阈值

*For any* 用户账户，在 15 分钟滑动窗口内连续登录失败次数达到 5 次后，第 6 次及后续尝试应被拒绝（即使凭据正确），并返回账户临时锁定的错误消息。锁定持续 15 分钟后自动解除。

**Validates: Requirements 4.7**

### Property 24: 用户列表计数一致性

*For any* User_Store 中包含 N 个用户的状态，用户列表页面头部显示的数字应等于 N，且按 approval_status 筛选时返回的结果数量之和应等于 N。

**Validates: Requirements 10.6, 11.10**

## Error Handling

### 错误响应格式

所有 API 错误响应遵循统一的 JSON 结构：

```json
{
  "success": false,
  "error": "人类可读的错误描述",
  "code": "MACHINE_READABLE_ERROR_CODE"
}
```

### 错误码定义

| 错误码 | HTTP 状态码 | 说明 |
|--------|------------|------|
| `INVALID_CREDENTIALS` | 401 | 用户名或密码错误（通用，不区分） |
| `TOKEN_EXPIRED` | 401 | JWT 已过期 |
| `TOKEN_REVOKED` | 401 | JWT 已被撤销 |
| `TOKEN_INVALID` | 401 | JWT 签名无效或格式错误 |
| `ACCOUNT_PENDING` | 403 | 账户待审核 |
| `ACCOUNT_REJECTED` | 403 | 账户已被拒绝 |
| `ACCOUNT_SUSPENDED` | 403 | 账户已被挂起 |
| `ACCOUNT_LOCKED` | 423 | 账户因多次失败登录被临时锁定 |
| `PERMISSION_DENIED` | 403 | 角色权限不足 |
| `USERNAME_TAKEN` | 409 | 用户名已被占用 |
| `USER_NOT_FOUND` | 404 | 用户不存在 |
| `PASSWORD_POLICY_VIOLATION` | 422 | 密码不满足策略要求 |
| `PASSWORD_MISMATCH` | 422 | 确认密码不匹配 |
| `CURRENT_PASSWORD_WRONG` | 422 | 当前密码不正确 |
| `LAST_ADMIN_PROTECTION` | 409 | 不能删除/挂起最后一个活跃 Admin |
| `SELF_SUSPEND_DENIED` | 409 | Admin 不能挂起自己 |
| `INIT_ALREADY_DONE` | 409 | 系统已完成初始化 |
| `INSECURE_CONNECTION` | 400 | 生产环境需要 HTTPS |
| `SERVICE_UNAVAILABLE` | 503 | 数据库或依赖服务不可用 |
| `VALIDATION_ERROR` | 422 | 请求参数验证失败 |

### 异常处理策略

1. **领域异常**: 定义 `AuthError`、`UserError`、`AuditError` 等领域异常基类，各子类携带错误码
2. **异常中间件**: FastAPI exception handler 将领域异常映射为对应的 HTTP 错误响应
3. **数据库异常**: SQLite 异常在 Repository 层捕获并转换为领域异常，不暴露数据库细节
4. **未预期异常**: 全局 handler 返回 500 + `INTERNAL_ERROR`，日志记录完整堆栈

### 安全相关错误处理

- 登录失败不区分用户名不存在和密码错误（防止用户枚举）
- 数据库不可用时不暴露连接字符串或内部错误信息
- Token 验证失败不暴露具体的验证步骤（签名/过期/版本）

## Testing Strategy

### 测试框架选择

- **后端**: pytest + pytest-asyncio + hypothesis (property-based testing)
- **前端**: Vitest + @vue/test-utils

### 双重测试方法

#### Property-Based Tests (Hypothesis)

使用 Python `hypothesis` 库实现正确性属性的自动化验证：

- 每个 property test 最少运行 **100 次迭代**
- 每个 test 通过注释标注对应的设计文档 property
- 标注格式: `# Feature: user-auth-rbac, Property {number}: {property_text}`

重点覆盖的 property tests:
- Property 1: 密码验证边界 (生成各种长度字符串)
- Property 3: 登录凭据验证 (生成用户+密码组合)
- Property 4: 错误消息不可区分性 (比较两种失败场景的响应)
- Property 7: RBAC 权限矩阵 (生成角色+端点+方法组合)
- Property 9: 用户名唯一性 (生成重复用户名场景)
- Property 12: 分页正确性 (生成各种 offset/limit 组合)
- Property 13: SQL 注入防护 (生成恶意输入)
- Property 17: Token 版本撤销 (生成版本递增场景)
- Property 23: 账户锁定阈值 (生成失败次数序列)

#### Unit Tests (Example-Based)

覆盖具体场景和边界条件：
- 系统初始化流程（首次设置 Admin）
- 登录成功/失败的具体场景
- 各角色访问各端点的具体用例
- 审核流程的完整生命周期
- 前端组件渲染和交互

#### Integration Tests

- API 端点端到端测试（使用 FastAPI TestClient）
- 数据库操作完整流程
- Auth Middleware + RBAC_Engine 联合测试
- 前端路由守卫与后端认证的集成

### 测试目录结构

```
tests/
├── unit/
│   ├── test_password_hasher.py
│   ├── test_token.py
│   ├── test_rbac.py
│   ├── test_init_guard.py
│   └── test_user_repository.py
├── property/
│   ├── test_password_validation_props.py
│   ├── test_login_props.py
│   ├── test_rbac_props.py
│   ├── test_pagination_props.py
│   ├── test_token_props.py
│   ├── test_sql_injection_props.py
│   └── test_audit_props.py
└── integration/
    ├── test_auth_api.py
    ├── test_user_api.py
    └── test_audit_api.py
```

### 新增依赖

**后端** (添加至 `pyproject.toml`):
```
hypothesis>=6.100.0    # Property-based testing
pyjwt>=2.8.0          # JWT 签发与验证
passlib[bcrypt]>=1.7.4 # 密码哈希 (bcrypt)
aiosqlite>=0.20.0     # SQLite 异步驱动
python-multipart>=0.0.9 # Form data parsing
```

**前端** (添加至 `ui/package.json`):
```
@vueuse/core          # Composables 工具库
```

