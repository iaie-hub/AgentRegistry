# API Key 开发调用指南

本指南用于指导开发人员如何在外部客户端、HTTP Agent 或第三方系统中，使用 **API Key** 安全、高效地调用 **Agent Registry** 的开放接口，并提供完整的调用代码示例。

---

## 1. 功能概述

API Key 身份验证机制是为 **非浏览器环境**（如 HTTP Agent、MCP 服务、脚本和后台服务）提供的一种轻量级、免登录的 HTTP 接口鉴权手段。

### 核心特性
- **唯一性与格式约束**：每个 API Key 均为 64 位长度，具备系统全局唯一性，且均以 `api-ar-` 前缀开头。
- **权限继承**：API Key 调用接口时，调用上下文将完全继承该密钥拥有者（创建用户）的角色和操作权限。
- **脱敏显示**：在列表展示接口中，密钥值进行脱敏展示（仅显示前 8 位和后 8 位，中间用 `...` 掩码代替）。**完整密钥仅在创建 (Create) 或重置 (Reset) 时返回唯一一次**，请务必妥善保存。
- **高性能在内存中缓存**：后端使用统一的 `AuthCache` 类，将所有活跃的 API Key 以 Map 映射结构常驻内存中。在每次 API 请求到达时，能够进行超低延迟的 $O(1)$ 时间复杂度快速校验，防范高频调用下的数据库压力。

---

## 2. 身份验证提取机制

后端身份验证中间件采用 **Token 优先，API Key 兜底** 的双层鉴权策略，具体校验顺序如下：

```mermaid
graph TD
    A[收到 HTTP 请求] --> B{解析 Authorization Bearer}
    B -- "存在且不以 api-ar- 开头" --> C[尝试 JWT 校验]
    C -- "校验成功" --> D[JWT 登录身份认证通过]
    C -- "校验失败" --> E{是否存在 API Key?}
    B -- "不存在或前缀为 api-ar-" --> E
    E -- "解析 Headers" --> F{X-API-Key 或 Bearer 存在?}
    F -- "存在" --> G[在内存 Map 中检索 api_key]
    G -- "Map 命中且账号活跃" --> H[API Key 身份认证通过]
    G -- "Map 未命中或账号被挂起/未审批" --> I[抛出 401 Unauthorized]
    F -- "不存在" --> I
```

### 请求头支持

API 调用者可以通过以下**两种方式之一**在 HTTP Headers 中携带 API Key：

#### 方式一：X-API-Key 自定义头部（推荐）
```http
GET /api/v1/agents HTTP/1.1
Host: localhost:8000
X-API-Key: api-ar-a7b8c9d0...12345678
```

#### 方式二：Authorization Bearer 头部（标准）
后端中间件能通过识别 `api-ar-` 前缀自动区分 JWT Token 和 API Key：
```http
GET /api/v1/agents HTTP/1.1
Host: localhost:8000
Authorization: Bearer api-ar-a7b8c9d0...12345678
```

---

## 3. 核心限制与安全性要求

1. **管理接口禁用 API Key（重要）**：
   - 依据 **Requirement 5**，所有 API Key 的生命周期管理接口（即以 `/api/v1/api-keys` 开头的获取列表、创建、删除、重置密钥端点）**仅支持传统的 JWT Token 认证，严禁使用 API Key 认证**。
   - 使用 API Key 访问管理端点，后端将硬性拦截并返回 `403 Forbidden`，错误信息为 `"API Key management endpoints only support Token authentication"`。
2. **账号活跃检查级联**：
   - 密钥验证通过后，中间件会实时检验密钥所有者账号的 `approval_status` (必须为 `approved`) 和 `account_status` (必须为 `active`)。
   - 一旦账号被 Admin 挂起（`suspended`）或拒绝（`rejected`），所有关联的 API Key 将在内存及数据库层面瞬间失效。
3. **异步最后使用时间 Touch 记录**：
   - 每次使用 API Key 成功请求接口，后端会通过后台异步任务静默更新该 API Key 在 SQLite 中的 `last_used_at` 字段，该操作不阻塞主请求的响应响应时间。

---

## 4. 多语言调用示例

以下是分别使用 `curl` 命令行、Python 和 Node.js 调用保护端点 `GET /api/v1/agents` 的完整示例。

假设您生成的 API Key 为：
`api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12`

### 4.1 Curl 示例

#### 通过 `X-API-Key` 头部调用
```bash
curl -X GET http://localhost:8000/api/v1/agents \
  -H "X-API-Key: api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"
```

#### 通过 `Authorization Bearer` 头部调用
```bash
curl -X GET http://localhost:8000/api/v1/agents \
  -H "Authorization: Bearer api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"
```

---

### 4.2 Python 示例

#### 使用 `requests` 同步库
```python
import requests

# 配置参数
BASE_URL = "http://localhost:8000/api/v1"
API_KEY = "api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"

# 1. 组装头部并发送请求
headers = {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json"
}

try:
    response = requests.get(f"{BASE_URL}/agents", headers=headers)
    
    # 2. 检查响应
    if response.status_code == 200:
        data = response.json()
        print(f"成功获取 Agent 列表! 总数: {data.get('total', 0)}")
        for agent in data.get("agents", []):
            print(f"- Agent: {agent['card']['name']} (ID: {agent['card']['agent_id']})")
    elif response.status_code == 401:
        print("认证失败: API Key 无效或已失效")
    else:
        print(f"请求失败，状态码: {response.status_code}, 内容: {response.text}")
except Exception as e:
    print(f"网络异常: {e}")
```

#### 使用 `httpx` 异步库（适用于高并发 Agent 服务）
```python
import httpx
import asyncio

async def fetch_agents():
    url = "http://localhost:8000/api/v1/agents"
    headers = {
        "Authorization": "Bearer api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=headers)
            if response.status_code == 200:
                print("异步获取成功:", response.json())
            else:
                print(f"错误 {response.status_code}: {response.text}")
        except Exception as e:
            print("请求出错:", e)

# 启动异步回路
asyncio.run(fetch_agents())
```

---

### 4.3 Node.js / TypeScript 示例

#### 使用 `axios` 库
```javascript
const axios = require('axios');

const apiClient = axios.create({
  baseURL: 'http://localhost:8000/api/v1',
  headers: {
    // 两种方式均可：推荐使用标准 X-API-Key 头部
    'X-API-Key': 'api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12',
    'Content-Type': 'application/json'
  }
});

async function getRegisteredAgents() {
  try {
    const response = await apiClient.get('/agents');
    console.log(`成功拉取! 共 ${response.data.total} 个已注册 Agent。`);
    console.log(response.data.agents);
  } catch (error) {
    if (error.response) {
      if (error.response.status === 401) {
        console.error('鉴权失效，请检查您的 API Key 前缀或有效性。');
      } else {
        console.error(`服务端返回错误 [${error.response.status}]:`, error.response.data);
      }
    } else {
      console.error('连接失败，请确认 Agent Registry 后端服务已启动。', error.message);
    }
  }
}

getRegisteredAgents();
```

#### 使用原生 `fetch` API (现代 ES Module 浏览器或 Node 18+)
```javascript
async function testFetch() {
  const response = await fetch('http://localhost:8000/api/v1/agents', {
    method: 'GET',
    headers: {
      'X-API-Key': 'api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12'
    }
  });

  if (response.ok) {
    const json = await response.json();
    console.log('Fetch Result:', json);
  } else {
    console.error('Fetch Error Status:', response.status);
  }
}

testFetch();
```
