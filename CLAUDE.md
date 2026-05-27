# Agent Registry - CLAUDE.md

本文档用于指导 AI Agent 在此项目中进行代码编写、重构和问题排查。

## 1. 代码结构 (Code Structure)

Agent Registry 采用 **MQ Core + REST Bridge** 的混合架构：

- `src/agent_registry/`: 核心后端 Python 源代码，包含 NATS JetStream MQ 核心引擎和 FastAPI 桥接器。
- `ui/`: 前端 Web Dashboard，基于 Vue 3 + Vite 构建。
- `tests/`: 测试脚本（包括单元测试与 NATS 集成测试以及广播监听脚本）。
- `config/`: 配置文件目录，例如 `registry.yaml`。
- `doc/`: 详细的架构设计与协议文档目录。
- `data/` & `logs/`: 本地数据持久化和日志存储。

## 2. 编程规范 (Programming Guidelines)

### 项目特定规范

- **Python**: 遵循 PEP 8，使用 Python 3.11+。必须使用类型提示 (Type Hints)。
- **并发**: 核心逻辑面向高并发设计，必须使用 `asyncio`。
- **数据验证**: 数据模型与 Agent Card 必须使用 `pydantic` v2 进行强类型验证。
- **消息队列**: MQ 相关操作通过 NATS JetStream 客户端进行，消息主题必须遵循 `registry.*` 等约定前缀。
- **前端**: 使用 Vue 3 (Composition API) + Vite 开发，推荐使用 `pnpm` 管理依赖。

### 核心行为准则 (基于 Karpathy's CLAUDE.md)

**Tradeoff:** 这些准则倾向于谨慎而非速度。对于简单的任务，请自行判断。

#### 1. Think Before Coding (编码前思考)

- **不要假设。不要掩盖困惑。展现权衡。**
- 在实现之前：明确声明你的假设；如果存在多种解释，请提出，不要默默选择；如果有更简单的做法，请说明并适时推翻复杂需求；如果不清楚，请停下来提问。

#### 2. Simplicity First (简单优先)

- **编写能解决问题的最少代码。不进行推测性开发。**
- 不开发未明确要求的功能；不为一次性代码做抽象；不添加未要求的“灵活性”或“可配置性”；不为不可能发生的场景做错误处理。
- 如果你能用 50 行代码替换 200 行，请重写。

#### 3. Surgical Changes (精确修改)

- **只接触必须修改的地方。只清理自己制造的混乱。**
- 在编辑现有代码时：不要“改进”相邻的代码、注释或格式；不要重构没有损坏的东西；即使你不喜欢，也要匹配现有的代码风格。

## 3. 参考索引 (Documentation Index)

以下是 `doc/` 目录中的重要参考文档索引：

- **系统架构**: [Architecture Design](doc/architecture.md)
- **文档索引**: [Document Index](doc/registry.md)
- **协议与主题**: [Subjects & Topics](doc/protocol/subjects.md)
- **Agent 生命周期**:
  - [Registration & Heartbeat](doc/agent/registration.md)
  - [Collaboration](doc/agent/collaboration.md)
- **Registry API**:
  - [REST API & Webhook](doc/registry/api_http.md)
  - [MQ API](doc/registry/api_mq.md)
  - [Internals](doc/registry/internal.md)
- **使用指南**:
  - [Examples](doc/guide/examples.md)
  - [Configuration](doc/guide/config.md)
- **未来规划**: [Roadmap](doc/roadmap.md)
