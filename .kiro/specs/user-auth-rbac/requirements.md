# Requirements Document

## Introduction

本文档定义 AgentRegistry 系统的用户认证与基于角色的访问控制（RBAC）功能需求。该功能为 AgentRegistry 提供用户管理、登录认证、权限控制能力，数据持久化至 SQLite 并通过抽象层封装以支持未来迁移至 PostgreSQL。

## Glossary

- **Auth_Service**: 负责用户认证（登录、令牌签发与验证）的后端服务模块
- **User_Store**: 用户数据持久化层，封装数据库操作，提供统一接口
- **RBAC_Engine**: 基于角色的访问控制引擎，负责权限判定
- **Login_Page**: AgentRegistry Web UI 的登录页面组件
- **Admin**: 系统管理员角色，拥有所有权限
- **Operator**: 操作员角色，拥有日常操作权限但无用户管理权限
- **Viewer**: 只读角色，仅可查看数据
- **JWT_Token**: JSON Web Token，用于认证状态的无状态令牌
- **Password_Hasher**: 密码哈希处理模块，负责密码的加密存储
- **Init_Guard**: 初始化状态检测组件，判断系统是否已完成首次设置
- **Navigation_Sidebar**: AgentRegistry Web UI 左侧导航栏组件，包含所有主要功能入口
- **User_List_Page**: 用户列表管理页面，提供用户浏览和详情查看功能
- **Registration_Page**: 用户自助注册页面组件，嵌入登录页面，提供注册表单
- **Approval_Status**: 用户账户审核状态，取值为 pending（待审核）、approved（已通过）、rejected（已拒绝）
- **Token_Blocklist**: 服务端令牌撤销列表，记录已失效的 JWT_Token 标识，用于阻断被撤销令牌的继续访问
- **Account_Status**: 用户账户启用状态，取值为 active（活跃）、suspended（已挂起）
- **Audit_Log**: 安全审计日志记录，包含关键安全操作的时间戳、操作者、目标用户、操作类型和详情

## Requirements

### Requirement 1: 系统初始化检测

**User Story:** 作为首次部署者，我希望系统能检测到尚无用户存在并引导我设置管理员账户，以便系统能够安全地完成初始化。

#### Acceptance Criteria

1. WHEN Login_Page 加载时, THE Init_Guard SHALL 在 5 秒内查询 User_Store 以确定是否存在任何用户账户
2. WHILE User_Store 中不存在任何用户账户时, THE Login_Page SHALL 显示包含密码字段和确认密码字段的管理员密码设置表单，替代登录表单
3. WHEN Init_Guard 检测到至少存在一个用户账户时, THE Login_Page SHALL 显示标准登录表单
4. WHEN 管理员提交密码设置表单且密码长度至少为 8 个字符并与确认密码字段匹配时, THE System SHALL 在 User_Store 中创建管理员账户并重定向至标准登录表单
5. IF Init_Guard 在超时时间内无法连接 User_Store, THEN THE Login_Page SHALL 显示系统不可用的错误消息并提供重试选项
6. IF 管理员提交的密码设置表单中密码少于 8 个字符或密码与确认密码字段不匹配, THEN THE Login_Page SHALL 显示指明具体失败原因的验证错误消息并保留已输入的数据

### Requirement 2: Admin 账户初始化

**User Story:** 作为首次部署者，我希望在初始化过程中设置管理员密码，以便系统从一开始就拥有安全的管理员账户。

#### Acceptance Criteria

1. WHEN 用户通过初始化表单提交密码时, THE Auth_Service SHALL 验证密码长度在 8 到 128 个字符之间
2. WHEN 初始化期间提交了有效密码时, THE Auth_Service SHALL 创建用户名为 "admin" 的 Admin 用户账户
3. WHEN 创建 Admin 账户时, THE Password_Hasher SHALL 使用 bcrypt 且代价因子至少为 12 对密码进行哈希处理后存储至 User_Store
4. WHEN Admin 账户创建成功时, THE Auth_Service SHALL 返回 JWT_Token 并将用户重定向至主应用页面
5. IF 密码不满足长度要求, THEN THE Auth_Service SHALL 返回指明密码策略违规的错误消息并保留已提交的表单状态
6. IF 提交初始化表单时 User_Store 中已存在 Admin 账户, THEN THE Auth_Service SHALL 拒绝该请求并返回指明初始化已完成的错误消息
7. WHILE User_Store 中不存在 Admin 账户时, THE Auth_Service SHALL 向任何访问系统的用户展示初始化表单

### Requirement 3: 密码安全传输

**User Story:** 作为注重安全的部署者，我希望密码在传输过程中被加密，以便凭据不会被拦截。

#### Acceptance Criteria

1. THE Login_Page SHALL 仅通过 HTTPS 连接传输密码数据
2. IF 在生产环境中应用未通过 HTTPS 提供服务, THEN THE Login_Page SHALL 在渲染密码输入字段之前显示可见的警告消息，指明连接不安全
3. IF Auth_Service 在生产模式下通过非 HTTPS 连接收到认证请求, THEN THE Auth_Service SHALL 在不处理凭据的情况下拒绝该请求，并返回指明需要安全连接的错误响应
4. THE Login_Page SHALL 通过缺少已配置的开发模式标志或等效环境指示器来判定生产环境

### Requirement 4: 用户登录认证

**User Story:** 作为已注册用户，我希望使用用户名和密码登录，以便我能够访问 AgentRegistry 系统。

#### Acceptance Criteria

1. WHEN 用户提交有效凭据（非空用户名和非空密码）时, THE Auth_Service SHALL 使用 Password_Hasher 将密码与存储的哈希值进行验证
2. WHEN 凭据验证成功时, THE Auth_Service SHALL 返回包含用户 ID、用户名和角色作为声明的 JWT_Token
3. WHEN 凭据验证成功时, THE Auth_Service SHALL 将 JWT_Token 过期时间设置为签发后 24 小时
4. IF 用户名在 User_Store 中不存在, THEN THE Auth_Service SHALL 返回通用的凭据无效错误，不透露是用户名还是密码不正确
5. IF 密码与存储的哈希值不匹配, THEN THE Auth_Service SHALL 返回与标准 4 相同的通用错误以防止用户枚举
6. IF 提交的用户名或密码为空或缺失, THEN THE Auth_Service SHALL 拒绝该请求并返回指明用户名和密码均为必填的错误，且不查询 User_Store
7. IF 单个账户在 15 分钟窗口内连续登录失败超过 5 次, THEN THE Auth_Service SHALL 临时锁定该账户 15 分钟并返回指明账户已被临时锁定的错误
8. IF 凭据验证期间 User_Store 不可用, THEN THE Auth_Service SHALL 返回指明服务不可用的错误，不暴露内部细节

### Requirement 5: 会话管理与令牌验证

**User Story:** 作为已认证用户，我希望会话在页面刷新后仍然保持，以便我不需要反复登录。

#### Acceptance Criteria

1. WHEN JWT_Token 签发时, THE Login_Page SHALL 使用专用键将令牌存储在浏览器 localStorage 中
2. WHEN 用户导航至任何受保护页面时, THE Auth_Service SHALL 验证 JWT_Token 签名和过期时间，其中令牌过期时间设置为签发后 24 小时
3. IF JWT_Token 已过期、格式错误、签名不正确或不存在于 localStorage 中, THEN THE Auth_Service SHALL 返回 HTTP 401 且 THE Login_Page SHALL 在 1 秒内将用户重定向至登录页面
4. WHEN 用户点击登出按钮时, THE Login_Page SHALL 从 localStorage 中移除 JWT_Token 并重定向至登录页面
5. WHEN 受保护页面被加载或刷新时, IF localStorage 中存在有效的 JWT_Token, THEN THE Auth_Service SHALL 恢复用户会话而无需重新认证

### Requirement 6: 基于角色的访问控制

**User Story:** 作为管理员，我希望为用户分配角色，以便我能够控制每个用户可以执行的操作。

#### Acceptance Criteria

1. THE RBAC_Engine SHALL 支持恰好三种角色：Admin、Operator 和 Viewer，其中每个用户在任何时刻恰好被分配一个角色
2. THE RBAC_Engine SHALL 授予 Admin 使用任何 HTTP 方法（GET、POST、PUT、DELETE）访问所有 API 端点的权限，包括用户管理端点
3. THE RBAC_Engine SHALL 授予 Operator 使用 GET、POST、PUT 和 DELETE 方法访问代理管理、协作管理和消息发送端点的权限，但拒绝访问用户管理端点
4. THE RBAC_Engine SHALL 将 Viewer 的访问权限限制为对代理、协作和系统统计端点的 GET 请求，并拒绝所有 POST、PUT 和 DELETE 请求
5. WHEN 用户尝试访问超出其角色权限的端点时, THE RBAC_Engine SHALL 返回 HTTP 403 并附带指明权限不足的错误消息，且不执行所请求的操作
6. IF 请求缺少 JWT_Token，或 JWT_Token 已过期，或 JWT_Token 签名验证失败, THEN THE RBAC_Engine SHALL 在执行任何权限检查之前返回 HTTP 401
7. WHEN Admin 为用户分配或更改角色时, THE RBAC_Engine SHALL 在更改后 5 秒内对该用户的所有后续请求执行新角色的权限
8. THE RBAC_Engine SHALL 默认为新创建的用户分配 Viewer 角色，直到 Admin 明确分配不同的角色

### Requirement 7: 用户管理

**User Story:** 作为管理员，我希望创建、列出、更新和删除用户账户，以便我能够管理谁有权访问系统。

#### Acceptance Criteria

1. WHEN Admin 提交创建用户请求，包含用户名（1-64 个字符，在 User_Store 中唯一）、密码（8-128 个字符）和来自集合 {Admin, Operator, Viewer} 的角色时, THE Auth_Service SHALL 在 User_Store 中创建用户账户并返回新创建的用户 ID、用户名、角色和创建时间
2. IF Admin 提交的创建用户请求中用户名已存在于 User_Store 中, THEN THE Auth_Service SHALL 拒绝该请求并返回指明用户名已被占用的错误，且不创建新账户
3. WHEN Admin 请求用户列表时, THE Auth_Service SHALL 返回所有用户账户的 ID、用户名、角色和创建时间，不包含密码哈希
4. WHEN Admin 提交角色更新请求并指定有效的目标用户 ID 和来自集合 {Admin, Operator, Viewer} 的新角色时, THE Auth_Service SHALL 将新角色持久化至 User_Store
5. IF Admin 提交的角色更新或删除请求引用了 User_Store 中不存在的用户 ID, THEN THE Auth_Service SHALL 返回指明用户未找到的错误
6. WHEN Admin 删除用户账户时, THE Auth_Service SHALL 从 User_Store 中移除该用户记录
7. IF Admin 尝试删除最后一个剩余的 Admin 账户, THEN THE Auth_Service SHALL 拒绝删除并返回指明必须至少存在一个 Admin 账户的错误
8. IF 非 Admin 用户尝试任何用户管理操作, THEN THE RBAC_Engine SHALL 拒绝该请求并返回拒绝访问错误

### Requirement 8: 数据持久化抽象层

**User Story:** 作为开发者，我希望持久化层被抽象在接口之后，以便将来可以从 SQLite 迁移至 PostgreSQL 而无需更改业务逻辑。

#### Acceptance Criteria

1. THE User_Store SHALL 定义一个抽象仓库接口，包含对用户记录的创建、读取、更新、删除和列表操作方法，其中所有方法签名仅使用语言原生类型和领域对象，不暴露数据库引擎特定类型
2. THE User_Store SHALL 提供仓库接口的 SQLite 实现作为默认后端
3. THE User_Store SHALL 存储包含以下字段的用户记录：id（唯一标识符）、username（1 到 64 个字符，唯一）、password_hash（最多 255 个字符）、role（已定义的有效角色集合之一）、approval_status（审核状态）、account_status（账户启用状态）、created_at（时间戳）和 updated_at（时间戳）
4. WHEN 应用启动时, IF 所需的数据库表不存在, THEN THE User_Store SHALL 在接受任何仓库操作之前创建这些表
5. THE User_Store SHALL 对所有数据库操作使用参数化查询以防止 SQL 注入
6. IF 创建操作使用了已存在的用户名, THEN THE User_Store SHALL 返回指明用户名重复冲突的领域特定错误，不暴露数据库引擎错误细节
7. IF 读取、更新或删除操作引用了不存在的用户记录, THEN THE User_Store SHALL 返回指明记录未找到的领域特定错误
8. WHEN 列表操作被调用时, THE User_Store SHALL 接受 offset 和 limit 参数，其中 limit 默认为 20 且每次请求不超过 100 条记录

### Requirement 9: UI 路由守卫与登录页面

**User Story:** 作为用户，我希望在未认证时被重定向至登录页面，以便我无法在未登录的情况下访问受保护的内容。

#### Acceptance Criteria

1. WHEN 用户在没有活跃会话的情况下导航至 AgentRegistry Web UI 的根 URL 时, THE Login_Page SHALL 将登录视图渲染为初始屏幕
2. IF 未认证用户导航至登录页面以外的任何路由, THEN THE Login_Page SHALL 重定向至登录路由并保留原始请求的 URL，以便用户在成功认证后可以被重定向回去
3. IF 已认证用户导航至登录页面, THEN THE Login_Page SHALL 将用户重定向至代理列表页面
4. WHILE 系统在初始页面加载时验证认证状态期间, THE Login_Page SHALL 显示可见的加载指示器且 SHALL 在 5 秒内完成验证
5. IF 认证状态验证失败或超过 5 秒, THEN THE Login_Page SHALL 将用户视为未认证并显示登录视图

### Requirement 10: 用户列表管理页面

**User Story:** 作为管理员，我希望在左侧导航栏中有一个"用户列表"入口，以便我能够快速查看和管理系统中的所有用户。

#### Acceptance Criteria

1. THE Navigation_Sidebar SHALL 在 Statistics 导航项之后、登出/设置项之前显示"用户列表"导航项，其图标风格、字体、间距和激活态高亮样式与 Agents、Coworks、MCP、Skills、Statistics 导航项保持一致
2. WHILE 当前用户角色为 Admin 时, THE Navigation_Sidebar SHALL 显示"用户列表"导航项
3. WHILE 当前用户角色为 Operator 或 Viewer 时, THE Navigation_Sidebar SHALL 隐藏"用户列表"导航项，且该用户无法通过直接访问 URL 进入用户列表页面
4. WHEN Admin 点击"用户列表"导航项时, THE User_List_Page SHALL 渲染为左右双栏布局，其中左侧面板显示用户卡片列表，右侧面板显示选中用户的详细信息
5. THE User_List_Page 左侧面板 SHALL 以卡片形式展示每个用户，每张卡片包含用户头像、用户名、角色徽章和在线状态徽章
6. THE User_List_Page 左侧面板顶部 SHALL 显示用户总数，格式为"用户列表 (N)"，其中 N 为 User_Store 中的用户总数
7. THE User_List_Page 左侧面板 SHALL 提供"刷新"按钮，WHEN Admin 点击该按钮时, THE User_List_Page SHALL 重新从 User_Store 获取最新用户列表并更新显示
8. WHEN Admin 在左侧面板中选中一个用户卡片时, THE User_List_Page 右侧面板 SHALL 显示该用户的详细信息，包括：用户名、角色、在线状态、最后登录时间、最后离线时间、注册时间和用户 ID
9. IF 非 Admin 用户尝试通过 URL 直接访问用户列表页面路由, THEN THE RBAC_Engine SHALL 返回 HTTP 403 并将用户重定向至代理列表页面

### Requirement 11: 用户自助注册与管理员审核

**User Story:** 作为普通用户，我希望能够自行注册账户，并在管理员审核通过后登录系统，以便我无需联系管理员即可申请访问权限。

#### Acceptance Criteria

1. WHILE Login_Page 显示标准登录表单时, THE Login_Page SHALL 在登录表单下方显示"注册账户"链接，WHEN 用户点击该链接时, THE Registration_Page SHALL 渲染包含用户名（1-64 个字符）、密码（8-128 个字符）和确认密码字段的注册表单
2. WHEN 用户提交注册表单且用户名在 User_Store 中唯一、密码满足长度要求且与确认密码字段匹配时, THE Auth_Service SHALL 在 User_Store 中创建用户账户，角色设置为 Viewer，Approval_Status 设置为 pending，并向用户显示"注册成功，请等待管理员审核"的提示消息
3. IF 用户提交注册表单时用户名已存在于 User_Store 中, THEN THE Auth_Service SHALL 拒绝该请求并返回指明用户名已被占用的错误，且不创建新账户
4. IF 用户提交注册表单时密码少于 8 个字符、超过 128 个字符或与确认密码字段不匹配, THEN THE Registration_Page SHALL 显示指明具体失败原因的验证错误消息并保留已输入的用户名
5. WHEN Approval_Status 为 pending 的用户尝试登录时, THE Auth_Service SHALL 拒绝登录请求并返回"您的账户正在等待管理员审核，请耐心等待"的提示消息，即使凭据正确也不签发 JWT_Token
6. WHEN Approval_Status 为 rejected 的用户尝试登录时, THE Auth_Service SHALL 拒绝登录请求并返回"您的注册申请已被拒绝，请联系管理员了解详情"的提示消息
7. WHILE 当前用户角色为 Admin 时, THE User_List_Page SHALL 在用户卡片上显示 Approval_Status 徽章，并对 pending 状态的用户卡片提供"通过"和"拒绝"操作按钮
8. WHEN Admin 点击 pending 用户的"通过"按钮时, THE Auth_Service SHALL 将该用户的 Approval_Status 更新为 approved，此后该用户可使用有效凭据正常登录
9. WHEN Admin 点击 pending 用户的"拒绝"按钮时, THE Auth_Service SHALL 将该用户的 Approval_Status 更新为 rejected
10. THE User_List_Page SHALL 支持按 Approval_Status 筛选用户列表，默认显示所有用户，Admin 可选择仅查看 pending 状态的待审核用户
11. WHEN 通过管理员创建用户（Requirement 7）时, THE Auth_Service SHALL 将 Approval_Status 直接设置为 approved，无需额外审核流程

### Requirement 12: 密码修改与管理员重置密码

**User Story:** 作为已登录用户，我希望能够修改我的密码；作为管理员，我希望能够为忘记密码的用户重置密码，以便密码管理生命周期完整。

#### Acceptance Criteria

1. WHEN 已认证用户提交密码修改请求，包含当前密码、新密码和确认新密码时, THE Auth_Service SHALL 验证当前密码正确且新密码与确认新密码匹配后执行密码更新
2. IF 用户提交密码修改请求时当前密码与 User_Store 中存储的哈希值不匹配, THEN THE Auth_Service SHALL 拒绝该请求并返回指明当前密码不正确的错误
3. IF 用户提交密码修改请求时新密码长度不在 8 到 128 个字符之间, THEN THE Auth_Service SHALL 拒绝该请求并返回指明密码策略违规的错误
4. WHEN 密码修改成功时, THE Auth_Service SHALL 将该用户所有已签发的 JWT_Token 加入 Token_Blocklist，强制用户重新登录
5. WHEN Admin 提交重置用户密码请求，包含目标用户 ID 和新密码时, THE Auth_Service SHALL 在不验证旧密码的情况下将新密码哈希存储至 User_Store
6. WHEN Admin 重置用户密码成功时, THE Auth_Service SHALL 将该目标用户所有已签发的 JWT_Token 加入 Token_Blocklist，强制该用户重新登录
7. WHEN 密码修改或重置时, THE Password_Hasher SHALL 使用与初始创建相同的 bcrypt 算法且代价因子至少为 12 对新密码进行哈希处理

### Requirement 13: 令牌撤销与会话阻断

**User Story:** 作为系统管理员，我希望当用户被删除、禁用或登出时，其已签发的JWT令牌立即失效，以便防止被截获的令牌继续访问系统。

#### Acceptance Criteria

1. THE Auth_Service SHALL 维护服务端 Token_Blocklist，用于记录已撤销的 JWT_Token 标识
2. WHEN 用户执行登出操作时, THE Auth_Service SHALL 将当前使用的 JWT_Token 加入 Token_Blocklist
3. WHEN 用户账户被删除时, THE Auth_Service SHALL 将该用户所有已签发的 JWT_Token 加入 Token_Blocklist
4. WHEN 用户的 Account_Status 变更为 suspended 时, THE Auth_Service SHALL 将该用户所有已签发的 JWT_Token 加入 Token_Blocklist
5. WHEN 用户的 Approval_Status 变更为 rejected 时, THE Auth_Service SHALL 将该用户所有已签发的 JWT_Token 加入 Token_Blocklist
6. WHEN 受保护请求到达时, THE Auth_Service SHALL 检查 Token_Blocklist；IF 请求携带的 JWT_Token 存在于 Token_Blocklist 中, THEN THE Auth_Service SHALL 返回 HTTP 401 并拒绝该请求
7. WHEN Token_Blocklist 中的条目对应的 JWT_Token 原始过期时间已到达时, THE Auth_Service SHALL 自动清除该条目以避免 Token_Blocklist 无限增长
8. WHEN 用户密码被修改或被管理员重置时, THE Auth_Service SHALL 将该用户所有已签发的 JWT_Token 加入 Token_Blocklist

### Requirement 14: 账户禁用与启用

**User Story:** 作为管理员，我希望能够临时挂起（禁用）某个账户而不必删除它，以便在需要时可以恢复该用户的访问权限。

#### Acceptance Criteria

1. THE User_Store SHALL 为用户记录维护 account_status 字段，取值为 active 或 suspended
2. WHEN 通过管理员创建用户或用户注册审核通过时, THE Auth_Service SHALL 将 account_status 默认设置为 active
3. WHEN Admin 对 account_status 为 active 的用户执行挂起操作时, THE Auth_Service SHALL 将该用户的 account_status 更新为 suspended
4. WHEN Admin 对 account_status 为 suspended 的用户执行恢复操作时, THE Auth_Service SHALL 将该用户的 account_status 更新为 active
5. WHEN account_status 为 suspended 的用户尝试登录时, THE Auth_Service SHALL 拒绝登录请求并返回"您的账户已被暂停，请联系管理员"的提示消息，即使凭据正确也不签发 JWT_Token
6. WHEN 用户的 account_status 被设置为 suspended 时, THE Auth_Service SHALL 立即将该用户所有已签发的 JWT_Token 加入 Token_Blocklist
7. IF Admin 尝试挂起最后一个剩余的 account_status 为 active 的 Admin 账户, THEN THE Auth_Service SHALL 拒绝该操作并返回指明必须至少保留一个活跃 Admin 账户的错误
8. THE User_List_Page SHALL 在用户卡片上显示 Account_Status 徽章，WHEN Admin 查看用户详情时, THE User_List_Page SHALL 提供挂起或恢复操作按钮
9. IF Admin 尝试挂起自己的账户, THEN THE Auth_Service SHALL 拒绝该操作并返回指明管理员不能挂起自身账户的错误

### Requirement 15: 安全审计日志

**User Story:** 作为系统管理员，我希望系统记录关键安全操作的审计日志，以便在发生安全事件时进行追溯和分析。

#### Acceptance Criteria

1. WHEN 用户登录成功、登录失败、账户锁定触发或用户登出时, THE Auth_Service SHALL 记录对应的 Audit_Log 条目
2. WHEN 用户被创建（管理员创建或自助注册）、被删除、角色被变更、被审核通过或被审核拒绝时, THE Auth_Service SHALL 记录对应的 Audit_Log 条目
3. WHEN 用户自行修改密码、管理员重置密码、账户被挂起或账户被恢复时, THE Auth_Service SHALL 记录对应的 Audit_Log 条目
4. THE Audit_Log 每条记录 SHALL 包含以下字段：timestamp（时间戳）、actor_user_id（执行操作的用户 ID）、target_user_id（被影响的用户 ID）、action_type（操作类型）、action_detail（操作详情）和 source_ip（来源 IP 地址）
5. THE User_Store SHALL 使用与用户记录相同的抽象持久化模式存储 Audit_Log 记录
6. WHEN Admin 在 User_List_Page 中查看某用户详情时, THE User_List_Page SHALL 显示与该用户相关的 Audit_Log 条目列表（包括该用户作为 actor 或 target 的所有事件）
7. THE Audit_Log SHALL 为仅追加存储，任何用户（包括 Admin）均无法通过应用程序修改或删除已记录的 Audit_Log 条目
8. THE User_Store SHALL 对 Audit_Log 的所有数据库操作使用与用户记录相同的参数化查询模式以防止 SQL 注入
