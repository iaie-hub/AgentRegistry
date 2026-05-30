# RESTful API 与 Webhook 代理

## 1. RESTful API 定义

REST API 作为 Gateway Bridge，将 HTTP 请求翻译为 MQ 消息或直接读取 Registry 内存存储/SQLite 数据库。所有 API 遵循统一前缀 `/api/v1/`。

### 1.1 API 总览

| HTTP 方法 | 请求路径 | 功能描述 | 核心实现与权限限制 |
| :--- | :--- | :--- | :--- |
| **Auth 认证** | | | |
| GET | `/api/v1/auth/init-status` | 查询系统初始化状态 | 公共接口。读取数据库检测用户数量是否为 0 |
| POST | `/api/v1/auth/init` | 初始化创建 Admin 账号 | 公共接口。若已有用户则报错 `INIT_ALREADY_DONE` |
| POST | `/api/v1/auth/login` | 用户登录并返回 JWT | 公共接口。数据库身份验证，生成 Token 并加入活跃会话 |
| POST | `/api/v1/auth/register` | 用户自助注册（viewer 角色，待审批） | 公共接口。写入数据库与审计日志 |
| POST | `/api/v1/auth/logout` | 用户退出登录 | 需认证。从活动 Token 列表中删除并加入黑名单 |
| POST | `/api/v1/auth/change-password` | 用户修改自身密码 | 需认证。更新数据库密码，并使该用户的所有 Token 均失效 |
| **User 用户管理** | | | |
| GET | `/api/v1/users` | 查询用户列表 | 需认证。管理员返回所有用户，非管理员仅返回自身记录 |
| POST | `/api/v1/users` | 创建新用户 | **仅限 Admin 角色**。创建的用户默认已审批 |
| GET | `/api/v1/users/{user_id}` | 获取指定用户详情 | 需认证。仅限管理员或用户自身 |
| PUT | `/api/v1/users/{user_id}/role` | 更新用户角色 | **仅限 Admin 角色**。可分配 admin/operator/viewer 角色 |
| PUT | `/api/v1/users/{user_id}/approval` | 审批或拒绝用户注册 | **仅限 Admin 角色**。更新 `approval_status` (approved/rejected) |
| PUT | `/api/v1/users/{user_id}/status` | 激活或挂起用户账号 | **仅限 Admin 角色**。更新 `account_status` (active/suspended)。防止挂起自身或最后一名 admin |
| POST | `/api/v1/users/{user_id}/reset-password` | 重置用户密码 | 需认证。管理员重置任意用户，或用户自身重置。使所有 Token 均失效 |
| DELETE | `/api/v1/users/{user_id}` | 删除用户 | **仅限 Admin 角色**。防止删除自身或最后一名 admin |
| GET | `/api/v1/users/{user_id}/audit-logs` | 获取用户的审计日志 | 需认证。仅限管理员或用户自身。返回与该用户相关的日志列表 |
| GET | `/api/v1/users/{user_id}/sessions` | 获取用户的活跃登录会话列表 | 需认证。仅限管理员或用户自身 |
| DELETE | `/api/v1/users/{user_id}/sessions/{jti}` | 强制注销用户的指定登录会话 | 需认证。仅限管理员或用户自身 |
| **API Key 管理** | | | |
| GET | `/api/v1/api-keys` | 查询 API Key 列表 | 需认证（**仅支持 Token 验证，不支持 Key 自调用**）。密钥脱敏展示 |
| POST | `/api/v1/api-keys` | 创建 API Key | 需认证（**仅支持 Token 验证，不支持 Key 自调用**）。明文返回一次密钥 |
| POST | `/api/v1/api-keys/{key_id}/reset` | 重置 API Key 密钥值 | 需认证（**仅支持 Token 验证，不支持 Key 自调用**）。明文返回一次新密钥 |
| DELETE | `/api/v1/api-keys/{key_id}` | 删除并失效 API Key | 需认证（**仅支持 Token 验证，不支持 Key 自调用**） |
| **Agent 与协作** | | | |
| POST | `/api/v1/agents/register` | Agent 注册与更新能力 | 需认证（支持 Token 或 API Key 认证）。需要连接 MQ 转发注册消息 |
| POST | `/api/v1/agents/heartbeat` | Agent 心跳上报维持状态 | 需认证。Fire-and-forget，始终返回 `{"success": true}` |
| POST | `/api/v1/agents/deregister` | Agent 主动注销 | 需认证。释放 Topic 资源 |
| GET | `/api/v1/agents` | 发现已注册的 Agent 列表 | 需认证。支持过滤（skills/status/mac）与分页，直读内存，MQ 断开亦可用 |
| GET | `/api/v1/agents/{agent_id}` | 查询单个 Agent 详情 | 需认证。返回完整 `AgentRecord` |
| PATCH | `/api/v1/agents/{agent_id}/permissions` | 动态更新 Agent 协作权限 | 需认证。无需重新注册即可更新协作开关 |
| POST | `/api/v1/messages/send` | 发布消息到指定 Topic | 需认证。向一个或多个 a2a Topic 发布消息（Fire-and-Forget） |
| GET | `/api/v1/coworks` | 查询活跃的协作任务列表 | 需认证。支持分页，包含参与者详情 |
| GET | `/api/v1/coworks/{cowork_id}` | 查询指定协作任务详情 | 需认证 |
| POST | `/api/v1/coworks` | 通过 HTTP 触发创建协作任务 | 需认证。直接复用 `CollaborationManager` 业务逻辑 |
| **Clawhub Agent 管理** | | | |
| POST | `/api/v1/clawhub/agent` | 上传新 Agent ZIP 包 | 需认证。保存文件至磁盘，保存元数据至 SQLite，初始可见性为 `private` |
| GET | `/api/v1/clawhub/agent` | 获取 Clawhub Agent 列表 | 需认证。支持分页，普通用户获取自身+公开的，Admin 角色可获取所有 |
| GET | `/api/v1/clawhub/agent/{agent_id}` | 获取指定 Agent 详情 | 需认证。仅限作者、管理员或公开 Agent 可查询 |
| GET | `/api/v1/clawhub/agent/{agent_id}/download` | 下载 Agent 文件的 ZIP 包 | 需认证。仅限作者、管理员或公开 Agent 可下载 |
| PUT | `/api/v1/clawhub/agent/{agent_id}/visibility` | 更新 Agent 可见性 (public/private) | 需认证。仅限作者或管理员角色 |
| DELETE | `/api/v1/clawhub/agent/{agent_id}` | 删除 Clawhub Agent 并清理文件 | 需认证。仅限作者或管理员角色 |
| **Clawhub Skill 管理** | | | |
| POST | `/api/v1/clawhub/skill` | 上传新 Skill ZIP 包 | 需认证。保存文件至磁盘，保存元数据至 SQLite，初始可见性为 `private` |
| GET | `/api/v1/clawhub/skill` | 获取 Clawhub Skill 列表 | 需认证。支持分页，普通用户获取自身+公开的，Admin 角色可获取所有 |
| GET | `/api/v1/clawhub/skill/{skill_id}` | 获取指定 Skill 详情 | 需认证。仅限作者、管理员或公开 Skill 可查询 |
| GET | `/api/v1/clawhub/skill/{skill_id}/download` | 下载 Skill 文件的 ZIP 包 | 需认证。仅限作者、管理员或公开 Skill 可下载 |
| PUT | `/api/v1/clawhub/skill/{skill_id}/visibility` | 更新 Skill 可见性 (public/private) | 需认证。仅限作者或管理员角色 |
| DELETE | `/api/v1/clawhub/skill/{skill_id}` | 删除 Clawhub Skill 并清理文件 | 需认证。仅限作者或管理员角色 |

---

### 1.2 Agent 注册 API

**`POST /api/v1/agents/register`**

注册一个新 Agent 或更新已有 Agent 的状态和能力。Request Body 即为完整的 Agent Card。

**Request Body:** 参见 [MQ API §1](api_mq.md#1-agent-注册)（`AgentRegisterPayload`）

**Response 200:**

```json
{
  "success": true,
  "registration_id": "reg-aieiaas-resource-20260513",
  "topics": {
    "unicast": "a2a.agent.unicast.aieiaas-resource",
    "multicast": ["a2a.agent.group.grp-a1b2c3d4e5f6"],
    "broadcast": "a2a.agent.broadcast.all"
  },
  "ttl": 30000
}
```

**内部处理流程:**

```mermaid
sequenceDiagram
    participant Client as HTTP Agent/MCP
    participant API as REST API (FastAPI)
    participant MQ as NATS JetStream
    participant Core as Registry Core

    Client->>API: POST /api/v1/agents/register
    API->>API: Pydantic 校验 Request Body
    API->>MQ: NATS Request → registry.agent.register
    MQ->>Core: 转发注册消息
    Core->>Core: 处理注册逻辑 (同 MQ 原生流程)
    Core->>MQ: Reply 注册响应
    MQ->>API: 收到响应
    API->>Client: HTTP 200 JSON Response
```

---

### 1.3 Agent 心跳 API

**`POST /api/v1/agents/heartbeat`**

HTTP Agent 定期调用此接口维持注册状态（Fire-and-Forget，始终返回 `{"success": true}`）。

**Request Body:**

```json
{
  "agent_id": "aieiaas-resource",
  "status": "idle",
  "load": {
    "cpu": 0.35,
    "memory": 0.62,
    "active_task_count": 2
  }
}
```

---

### 1.4 Agent 注销 API

**`POST /api/v1/agents/deregister`**

Agent 主动注销，释放 Topic 资源。

**Request Body:**

```json
{
  "agent_id": "aieiaas-resource",
  "reason": "shutdown"
}
```

**Response 200:**

```json
{ "success": true }
```

---

### 1.5 Agent 发现 API

**`GET /api/v1/agents`**

查询已注册的 Agent 列表，支持过滤。

**Query Parameters:**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `skills` | string（逗号分隔） | — | 按技能标签过滤（AND 逻辑），如 `skills=vm,network` |
| `status` | string | — | 按状态过滤：`online` / `idle` / `busy` / `offline` |
| `mac` | string | — | 按机器 MAC 地址过滤 |
| `page` | integer | `1` | 页码，从 1 开始 |
| `page_size` | integer | `20` | 每页条数，最大 `100` |

**Response 200:**

```json
{
  "agents": [ /* AgentRecord 列表 */ ],
  "count": 5,
  "total": 42,
  "page": 1,
  "page_size": 20
}
```

**`GET /api/v1/agents/{agent_id}`**

查询单个 Agent 详情（返回完整 AgentRecord，含 topics、permissions、load 等）。

**Response 404:**

```json
{ "success": false, "error": "Agent 'xxx' not found", "code": "NOT_FOUND" }
```

---

### 1.6 更新 Agent 权限 API

**`PATCH /api/v1/agents/{agent_id}/permissions`**

动态更新 Agent 参与协作的权限，无需重新注册。

**Request Body:**

```json
{
  "allow_create_discussion": true,
  "allow_create_cowork": false
}
```

**Response 200:**

```json
{ "success": true }
```

---

### 1.7 消息发送 API

**`POST /api/v1/messages/send`**

向一个或多个 a2a Topic 发布消息（Fire-and-Forget）。适用于控制台调试或 HTTP Agent 主动发送消息。

**Request Body:**

```json
{
  "topics": ["a2a.agent.unicast.target-agent"],
  "content": "请帮我创建一台 4C8G 的虚拟机",
  "source": "registry-console",
  "seq": 1,
  "timeout": 10.0
}
```

**Response 200:**

```json
{
  "results": [
    { "topic": "a2a.agent.unicast.target-agent", "success": true }
  ]
}
```

---

### 1.8 协作查询与创建 API

协作（Cowork）任务可以直接读取 Registry 内存存储进行查询（无 MQ 往返，响应延迟极低），同时也可以通过 HTTP POST 进行直接创建。

#### 查询所有协作任务

**`GET /api/v1/coworks`**

返回所有活跃协作任务，包含参与者列表。支持分页。

**Query Parameters:**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `page` | integer | `1` | 页码，从 1 开始 |
| `page_size` | integer | `20` | 每页条数，最大 `100` |

**Response 200:**

```json
{
  "coworks": [
    {
      "task_id": "task-e5f6a7b8",
      "topic": "a2a.cowork.task-e5f6a7b8",
      "creator_id": "agent-001",
      "task_name": "全栈部署",
      "description": "协作完成 VM 创建、模型部署、监控配置",
      "required_skills": ["vm", "model", "monitor"],
      "created_at": "2026-05-15T10:05:00Z",
      "participants": [
        { "agent_id": "agent-001", "joined_at": "2026-05-15T10:05:00Z" },
        { "agent_id": "agent-003", "joined_at": "2026-05-15T10:05:45Z" }
      ]
    }
  ],
  "count": 1,
  "total": 5,
  "page": 1,
  "page_size": 20
}
```

#### 查询单个协作任务详情

**`GET /api/v1/coworks/{cowork_id}`**

返回指定协作任务的完整记录，含参与者列表及加入时间。

**Response 404:**

```json
{ "success": false, "error": "Cowork 'task-xxx' not found", "code": "NOT_FOUND" }
```

#### HTTP 触发创建协作任务

**`POST /api/v1/coworks`**

允许通过 HTTP (Web UI) 直接创建一个新的协作任务。直接复用 `CollaborationManager` 核心业务逻辑。

**Request Body:**

```json
{
  "agent_id": "agent-001",
  "name": "全栈部署协作任务",
  "description": "协作进行模型全栈部署",
  "conversation": ["第一条初始化指令", "第二条测试环境检查"]
}
```

**Response 200:**

```json
{
  "success": true,
  "cowork_id": "task-e5f6a7b8",
  "topic": "a2a.cowork.task-e5f6a7b8"
}
```

---

### 1.9 API Key 管理 API

API Key 用于支持外部客户端、remote clients 或 HTTP 代理接口的免登录身份验证。

> [!IMPORTANT]
> **身份验证规则：**
> API Key 管理接口仅支持传统的 JWT Token 认证，不允许使用 API Key 自行调用。如果通过 API Key 调用此类管理接口，后端将返回 `403 Forbidden`。

#### 查询 API Key 列表

**`GET /api/v1/api-keys`**

返回当前登录用户拥有的所有 API Key。出于安全考虑，密钥值会被部分脱敏展示（仅展示前 8 位和后 8 位，格式为 `api-ar-xxxx...yyyy`）。

**Response 200:**

```json
{
  "success": true,
  "keys": [
    {
      "id": "7a8b9c0d-1234-5678-abcd-ef0123456789",
      "name": "Production Key",
      "key_masked": "api-ar-m...y-12",
      "created_at": "2026-05-27T13:30:00Z",
      "last_used_at": "2026-05-27T14:05:30Z"
    }
  ]
}
```

#### 创建 API Key

**`POST /api/v1/api-keys`**

创建一个包含自定义显示名称的新 API Key。自动在后端生成 64 位唯一密钥值并更新内存 Auth 缓存。

**Request Body:**

```json
{
  "name": "Development Integration Key"
}
```

**Response 201 (仅在此处返回唯一一次明文密钥 `key_value`，以便用户复制):**

```json
{
  "success": true,
  "key": {
    "id": "3c4d5e6f-7890-abcd-1234-56789abcdef0",
    "name": "Development Integration Key",
    "key_value": "api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12",
    "created_at": "2026-05-27T14:10:00Z",
    "last_used_at": null
  }
}
```

#### 重置 API Key

**`POST /api/v1/api-keys/{key_id}/reset`**

注销指定 API Key 的当前密钥值，生成新的 64 位密钥值，更新 O(1) 内存缓存并返回新密钥。

**Response 200 (仅在此处返回新生成的完整明文):**

```json
{
  "success": true,
  "key": {
    "id": "3c4d5e6f-7890-abcd-1234-56789abcdef0",
    "name": "Development Integration Key",
    "key_value": "api-ar-brand-new-regenerated-secret-key-sixtyfour-chars-length-12",
    "created_at": "2026-05-27T14:10:00Z",
    "last_used_at": null
  }
}
```

#### 删除 API Key

**`DELETE /api/v1/api-keys/{key_id}`**

注销并从 SQLite 及内存缓存中移除指定的 API Key，使其立即失效。

**Response 200:**

```json
{
  "success": true,
  "message": "API Key deleted successfully"
}
```

---

### 1.10 用户与权限管理 API

用户管理接口提供完整的 RBAC 支撑及注册审批工作流。普通用户只能查询自身并重置自己密码，管理员（admin）可以管理所有用户并控制在线会话。

#### 查询用户列表

**`GET /api/v1/users`**

- **权限限制**：管理员返回系统中所有用户列表；非管理员仅返回自身记录的单元素列表。
- **Query Parameters**:
  - `offset` (int): 偏移量，默认 0。
  - `limit` (int): 返回最大记录数，默认 20。
  - `approval_status` (string): 注册审批过滤，如 `pending`/`approved`/`rejected`。

- **Response 200**:
  ```json
  {
    "success": true,
    "users": [
      {
        "id": "usr-01234567-89ab-cdef-0123-456789abcdef",
        "username": "user",
        "role": "viewer",
        "approval_status": "approved",
        "account_status": "active",
        "created_at": "2026-05-27T10:00:00Z",
        "updated_at": "2026-05-27T10:05:00Z",
        "is_online": true
      }
    ],
    "total": 1,
    "offset": 0,
    "limit": 1
  }
  ```

#### 创建新用户 (仅 Admin 可用)

**`POST /api/v1/users`**

- **Request Body**:
  ```json
  {
    "username": "new_operator",
    "password": "SecretPassword123",
    "role": "operator"
  }
  ```
- **Response 201**:
  ```json
  {
    "success": true,
    "user": {
      "id": "usr-88888888-89ab-cdef-0123-456789abcdef",
      "username": "new_operator",
      "role": "operator",
      "approval_status": "approved",
      "account_status": "active",
      "created_at": "2026-05-27T14:15:00Z",
      "updated_at": "2026-05-27T14:15:00Z"
    }
  }
  ```

#### 重置用户密码

**`POST /api/v1/users/{user_id}/reset-password`**

- **权限限制**：仅限管理员（对任意用户）或用户本人（对自身）调用。
- **Request Body**:
  ```json
  {
    "new_password": "NewSecretPassword123"
  }
  ```

- **Response 200**:
  ```json
  {
    "success": true,
    "user": {
      "id": "usr-01234567-89ab-cdef-0123-456789abcdef",
      "username": "user",
      "role": "viewer",
      "approval_status": "approved",
      "account_status": "active",
      "created_at": "2026-05-27T10:00:00Z",
      "updated_at": "2026-05-27T11:20:00Z"
    }
  }
  ```
  > [!IMPORTANT]
  > 重置密码成功后，后端会自增该用户的 `token_version` 并清理在线状态，强制该用户的所有现有登录 Token 瞬间失效。

#### 审批/拒绝用户注册 (仅 Admin 可用)

**`PUT /api/v1/users/{user_id}/approval`**

- **Request Body**:
  ```json
  {
    "approval_status": "approved"
  }
  ```
- **Response 200**: 包含被更新用户的 UserPublic 对象。

#### 激活/挂起用户账号 (仅 Admin 可用)

**`PUT /api/v1/users/{user_id}/status`**

- **权限限制**：仅限管理员。无法挂起自己或最后一名活跃管理员。
- **Request Body**:
  ```json
  {
    "account_status": "suspended"
  }
  ```
- **Response 200**: 包含被更新用户的 UserPublic 对象。

#### 获取用户的活跃登录会话列表

**`GET /api/v1/users/{user_id}/sessions`**

- **权限限制**：仅限管理员（获取任意用户会话）或用户本人（获取自身会话）。
- **Response 200**:
  ```json
  {
    "success": true,
    "sessions": [
      {
        "jti": "jwt-jti-uuid-value",
        "created_at": "2026-05-27T10:00:00Z",
        "last_active_at": "2026-05-27T11:20:00Z",
        "ip_address": "127.0.0.1"
      }
    ]
  }
  ```

#### 强制下线/注销指定活跃会话

**`DELETE /api/v1/users/{user_id}/sessions/{jti}`**

- **权限限制**：仅限管理员或用户本人。
- **Response 200**:
  ```json
  {
    "success": true,
    "message": "Session logged out successfully"
  }
  ```

---

### 1.11 Clawhub Agent 管理 API

Clawhub Agent 管理接口提供对 Agent 包（ZIP 格式）的上传、列表查询、详情获取、文件下载、可见性控制和删除管理。所有端点均需鉴权。

#### 上传新 Agent 包

**`POST /api/v1/clawhub/agent`**

- **请求类型**：`multipart/form-data`
- **Request Body**:
  - `name` (string, 必填): Agent 的名称。
  - `description` (string, 选填, 默认空字符串): Agent 的描述信息。
  - `file` (file, 必填): 包含 Agent 完整代码与依赖的 ZIP 压缩包。
- **Response 201**:
  ```json
  {
    "success": true,
    "agent": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "MAS4S-Topic",
      "description": "基于 Topic 的多智能体协作 Agent",
      "file_path": "data/agenthub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "private",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:21:34.086062Z"
    }
  }
  ```

#### 查询 Clawhub Agent 列表

**`GET /api/v1/clawhub/agent`**

- **权限限制**：普通用户仅能查询到自己上传的 Agent 以及所有公开（`visibility = 'public'`）的 Agent；管理员（admin）可以查询系统中的所有 Agent。
- **Query Parameters**:
  - `page` (integer): 页码，从 1 开始，默认值 `1`。
  - `page_size` (integer): 每页最大条数，最小 1，最大 100，默认值 `20`。
- **Response 200**:
  ```json
  {
    "success": true,
    "agents": [
      {
        "id": "e7dfdc16-120d-42c4-af64-673621b23652",
        "name": "MAS4S-Topic",
        "description": "基于 Topic 的多智能体协作 Agent",
        "file_path": "data/agenthub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
        "file_size": 10240,
        "visibility": "private",
        "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
        "uploader_name": "admin",
        "created_at": "2026-05-28T09:21:34.086062Z",
        "updated_at": "2026-05-28T09:21:34.086062Z"
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20
  }
  ```

#### 获取指定 Agent 详情

**`GET /api/v1/clawhub/agent/{agent_id}`**

- **权限限制**：普通用户仅能访问自己上传的 Agent 或公开的 Agent 的详情；管理员（admin）可以访问所有 Agent。越权访问会返回 `403 Forbidden`。
- **Response 200**:
  ```json
  {
    "success": true,
    "agent": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "MAS4S-Topic",
      "description": "基于 Topic 的多智能体协作 Agent",
      "file_path": "data/agenthub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "private",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:21:34.086062Z"
    }
  }
  ```

#### 下载 Agent 文件的 ZIP 包

**`GET /api/v1/clawhub/agent/{agent_id}/download`**

- **权限限制**：普通用户仅能下载自己上传的 Agent 或公开的 Agent；管理员（admin）可以下载所有 Agent。越权访问会返回 `403 Forbidden`。
- **Response 200**: 返回 `application/zip` 二进制文件流，浏览器会将其保存为 `{agent_name}.zip`。

#### 更新 Agent 可见性

**`PUT /api/v1/clawhub/agent/{agent_id}/visibility`**

- **权限限制**：仅限 Agent 的上传作者（uploader）或管理员（admin）可以更新可见性。
- **Request Body**:
  ```json
  {
    "visibility": "public" 
  }
  ```
  > [!NOTE]
  > `visibility` 仅支持 `"public"`（公开）或 `"private"`（私有）。
- **Response 200**:
  ```json
  {
    "success": true,
    "agent": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "MAS4S-Topic",
      "description": "基于 Topic 的多智能体协作 Agent",
      "file_path": "data/agenthub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "public",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:22:30.287985Z"
    }
  }
  ```

#### 删除 Agent 并清理文件

**`DELETE /api/v1/clawhub/agent/{agent_id}`**

- **权限限制**：仅限 Agent 的上传作者（uploader）或管理员（admin）可以删除。
- **内部行为**：将从本地磁盘物理删除对应的 ZIP 文件，并从 SQLite 数据库中移除该 Agent 记录。
- **Response 200**:
  ```json
  {
    "success": true,
    "message": "Agent deleted successfully"
  }
  ```

---

### 1.12 Clawhub Skill 管理 API

Clawhub Skill 管理接口提供对 Skill 包（ZIP 格式）的上传、列表查询、详情获取、文件下载、可见性控制和删除管理。所有端点均需鉴权。

#### 上传新 Skill 包

**`POST /api/v1/clawhub/skill`**

- **请求类型**：`multipart/form-data`
- **Request Body**:
  - `name` (string, 必填): Skill 的名称。
  - `description` (string, 选填, 默认空字符串): Skill 的描述信息。
  - `file` (file, 必填): 包含 Skill 完整代码与依赖的 ZIP 压缩包。
- **Response 201**:
  ```json
  {
    "success": true,
    "skill": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "Translation-Helper",
      "description": "翻译辅助技能",
      "file_path": "data/skillhub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "private",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:21:34.086062Z"
    }
  }
  ```

#### 查询 Clawhub Skill 列表

**`GET /api/v1/clawhub/skill`**

- **权限限制**：普通用户仅能查询到自己上传的 Skill 以及所有公开（`visibility = 'public'`）的 Skill；管理员（admin）可以查询系统中的所有 Skill。
- **Query Parameters**:
  - `page` (integer): 页码，从 1 开始，默认值 `1`。
  - `page_size` (integer): 每页最大条数，最小 1，最大 100，默认值 `20`。
- **Response 200**:
  ```json
  {
    "success": true,
    "skills": [
      {
        "id": "e7dfdc16-120d-42c4-af64-673621b23652",
        "name": "Translation-Helper",
        "description": "翻译辅助技能",
        "file_path": "data/skillhub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
        "file_size": 10240,
        "visibility": "private",
        "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
        "uploader_name": "admin",
        "created_at": "2026-05-28T09:21:34.086062Z",
        "updated_at": "2026-05-28T09:21:34.086062Z"
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20
  }
  ```

#### 获取指定 Skill 详情

**`GET /api/v1/clawhub/skill/{skill_id}`**

- **权限限制**：普通用户仅能访问自己上传的 Skill 或公开的 Skill 的详情；管理员（admin）可以访问所有 Skill。越权访问会返回 `403 Forbidden`。
- **Response 200**:
  ```json
  {
    "success": true,
    "skill": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "Translation-Helper",
      "description": "翻译辅助技能",
      "file_path": "data/skillhub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "private",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:21:34.086062Z"
    }
  }
  ```

#### 下载 Skill 文件的 ZIP 包

**`GET /api/v1/clawhub/skill/{skill_id}/download`**

- **权限限制**：普通用户仅能下载自己上传 of Skill 或公开的 Skill；管理员（admin）可以下载所有 Skill。越权访问会返回 `403 Forbidden`。
- **Response 200**: 返回 `application/zip` 二进制文件流，浏览器会将其保存为 `{skill_name}.zip`。

#### 更新 Skill 可见性

**`PUT /api/v1/clawhub/skill/{skill_id}/visibility`**

- **权限限制**：仅限 Skill 的上传作者（uploader）或管理员（admin）可以更新可见性。
- **Request Body**:
  ```json
  {
    "visibility": "public" 
  }
  ```
  > [!NOTE]
  > `visibility` 仅支持 `"public"`（公开）或 `"private"`（私有）。
- **Response 200**:
  ```json
  {
    "success": true,
    "skill": {
      "id": "e7dfdc16-120d-42c4-af64-673621b23652",
      "name": "Translation-Helper",
      "description": "翻译辅助技能",
      "file_path": "data/skillhub/e7dfdc16-120d-42c4-af64-673621b23652.zip",
      "file_size": 10240,
      "visibility": "public",
      "uploader_id": "80eb02df-6c08-45ff-be86-209ca447de6d",
      "uploader_name": "admin",
      "created_at": "2026-05-28T09:21:34.086062Z",
      "updated_at": "2026-05-28T09:22:30.287985Z"
    }
  }
  ```

#### 删除 Skill 并清理文件

**`DELETE /api/v1/clawhub/skill/{skill_id}`**

- **权限限制**：仅限 Skill 的上传作者（uploader）或管理员（admin）可以删除。
- **内部行为**：将从本地磁盘物理删除对应的 ZIP 文件，并从 SQLite 数据库中移除该 Skill 记录。
- **Response 200**:
  ```json
  {
    "success": true,
    "message": "Skill deleted successfully"
  }
  ```

---

### 1.13 身份验证与系统初始化 API

#### 检查初始化状态

**`GET /api/v1/auth/init-status`**

- **权限限制**：无需鉴权。检测系统内是否存在任何用户。
- **Response 200**:
  ```json
  {
    "initialized": true
  }
  ```

#### 初始化管理员密码

**`POST /api/v1/auth/init`**

- **权限限制**：一次性公共端点。若系统内已有用户则返回 `INIT_ALREADY_DONE` 错误。
- **Request Body**:
  ```json
  {
    "password": "InitialAdminPassword123",
    "confirm_password": "InitialAdminPassword123"
  }
  ```
- **Response 200**: `{"success": true}`。注意：为了安全，初始化成功后不会返回 Token，需跳转至登录页手动登录。

#### 用户登录

**`POST /api/v1/auth/login`**

- **Request Body**:
  ```json
  {
    "username": "admin",
    "password": "AdminPassword123"
  }
  ```
- **Response 200**:
  ```json
  {
    "success": true,
    "token": "eyJhbGciOi..."
  }
  ```

#### 用户退出登录

**`POST /api/v1/auth/logout`**

- **权限限制**：需提供 Bearer JWT 头部。注销当前会话并将其 `jti` 加入黑名单。
- **Response 200**: `{"success": true}`

---

### 1.14 通用错误响应格式

所有 API 在异常时返回统一的错误结构：

```json
{
  "success": false,
  "error": "错误描述信息",
  "code": "ERROR_CODE"
}
```

**错误码定义:**

| HTTP Status | Code | 说明 |
|-------------|------|------|
| 400 | `INVALID_PAYLOAD` | 请求体校验失败 |
| 403 | `FORBIDDEN` | 权限不足（如使用 API Key 访问了仅支持 Token 验证的接口） |
| 404 | `NOT_FOUND` | 资源不存在 |
| 408 | `TIMEOUT` | MQ 请求超时（Registry Core 无响应） |
| 409 | `CONFLICT` | 资源冲突（如 agent_id 已被不同 mac 注册） |
| 500 | `INTERNAL_ERROR` | 内部错误 |
| 503 | `MQ_UNAVAILABLE` | MQ 连接不可用 |

---

## 2. Webhook 消息代理（HTTP Agent 任务推送）

对于通过 REST API 注册且 `transport=http` 的 Agent，它们无法直接订阅 MQ Topic。Registry 通过 Egress 组件实现 MQ → HTTP 的消息代理转发。

### 2.1 Webhook 机制流程

```mermaid
sequenceDiagram
    participant Sender as 发送方 Agent
    participant MQ as NATS
    participant Egress as Registry Egress
    participant HTTPAgent as HTTP Agent

    Note over HTTPAgent: 注册时声明 transport=http, endpoint=http://x.x.x.x:8080/task

    Sender->>MQ: Publish → a2a.agent.unicast.http-agent-01
    MQ->>Egress: Egress 侦听该 HTTP Agent 的 Topic
    Egress->>Egress: 检测到目标 Agent transport=http
    Egress->>HTTPAgent: POST http://x.x.x.x:8080/task (转发 MQ 消息体)
    HTTPAgent-->>Egress: HTTP 200 + 响应体
    Egress->>MQ: Publish 响应到发送方的 reply subject
    MQ->>Sender: 收到任务结果
```

### 2.2 Webhook 推送格式

Registry Egress 向 HTTP Agent 的 endpoint 发送的 POST 请求：

**Request Headers:**

```
POST http://192.168.1.100:8080/task
Content-Type: application/json
X-Registry-Message-Id: 880b1700-b52e-74g7-d049-779988770003
X-Registry-Source: aieiaas
X-Registry-Topic: a2a.agent.unicast.aieiaas-resource
X-Registry-Reply-To: _INBOX.abc123
```

### 2.3 Webhook 容错策略

| 场景 | 处理策略 |
|------|----------|
| HTTP Agent 无响应 | 重试 3 次（间隔 1s, 2s, 4s），超时后标记消息投递失败 |
| HTTP 4xx 响应 | 不重试，记录错误日志，返回错误给发送方 |
| HTTP 5xx 响应 | 重试 2 次，仍失败则返回错误给发送方 |
| Agent endpoint 不可达 | 标记 Agent 为 offline，触发离线事件 |

