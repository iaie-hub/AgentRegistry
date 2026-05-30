# Implementation Plan: 用户认证与基于角色的访问控制 (RBAC)

## Overview

本实现计划将 AgentRegistry 系统的用户认证与 RBAC 功能分解为增量式编码任务。从基础数据模型和持久化层开始，逐步构建认证核心、权限控制、用户管理 API、前端组件，最终通过集成测试和属性测试验证正确性。

## Tasks

- [x] 1. Set up project structure, dependencies, and core domain models
  - [x] 1.1 Add auth dependencies to pyproject.toml and install
    - Add `pyjwt>=2.8.0`, `passlib[bcrypt]>=1.7.4`, `aiosqlite>=0.20.0`, `python-multipart>=0.0.9`, `hypothesis>=6.100.0` to project dependencies
    - Create directory structure: `src/agent_registry/auth/`, `src/agent_registry/user/`, `src/agent_registry/audit/`
    - Create `__init__.py` files for each new package
    - _Requirements: 8.1, 8.2_

  - [x] 1.2 Define user domain models and Pydantic schemas
    - Create `src/agent_registry/user/models.py` with `User`, `UserPublic`, `UserCreate`, `UserUpdate`, `UserFilter` Pydantic v2 models
    - Include fields: id (UUID), username (1-64 chars), password_hash, role (admin/operator/viewer), approval_status (pending/approved/rejected), account_status (active/suspended), token_version, created_at, updated_at
    - Create `src/agent_registry/auth/models.py` with `TokenClaims`, `LoginRequest`, `RegisterRequest`, `ChangePasswordRequest`, `InitRequest` schemas
    - Create `src/agent_registry/audit/models.py` with `AuditEntry` model
    - _Requirements: 8.3, 15.4_

  - [x] 1.3 Define repository abstract interfaces (Protocol classes)
    - Create `src/agent_registry/user/repository.py` with `UserRepository` Protocol: create, get_by_id, get_by_username, update, delete, list, count_by_role, increment_token_version
    - Create `src/agent_registry/audit/repository.py` with `AuditLogRepository` Protocol: append, list_by_user
    - Create `src/agent_registry/auth/blocklist.py` with `TokenBlocklistRepository` Protocol: add, exists, cleanup_expired
    - All method signatures use only language-native types and domain objects
    - _Requirements: 8.1, 8.5, 15.5_

  - [x] 1.4 Define domain exceptions and error codes
    - Create `src/agent_registry/auth/exceptions.py` with `AuthError` base class and subclasses: `InvalidCredentials`, `TokenExpired`, `TokenRevoked`, `TokenInvalid`, `AccountPending`, `AccountRejected`, `AccountSuspended`, `AccountLocked`, `InsecureConnection`
    - Create `src/agent_registry/user/exceptions.py` with `UserError` base class and subclasses: `UsernameTaken`, `UserNotFound`, `PasswordPolicyViolation`, `PasswordMismatch`, `CurrentPasswordWrong`, `LastAdminProtection`, `SelfSuspendDenied`, `InitAlreadyDone`
    - Each exception carries an error code string matching the design error code table
    - _Requirements: 4.4, 4.5, 7.2, 7.7, 14.7, 14.9_

- [x] 2. Implement SQLite persistence layer
  - [x] 2.1 Implement SQLite user repository
    - Create `src/agent_registry/user/sqlite_repository.py` implementing `UserRepository` Protocol
    - Implement auto-creation of `users` and `login_attempts` tables on startup
    - Use parameterized queries for all operations to prevent SQL injection
    - Implement pagination with offset/limit (default 20, max 100)
    - Handle unique constraint violations and return domain-specific `UsernameTaken` error
    - Handle not-found cases and return `UserNotFound` error
    - _Requirements: 8.2, 8.4, 8.5, 8.6, 8.7, 8.8_

  - [x] 2.2 Implement SQLite token blocklist repository
    - Create `src/agent_registry/auth/sqlite_blocklist.py` implementing `TokenBlocklistRepository` Protocol
    - Implement auto-creation of `token_blocklist` table on startup
    - Implement `add(jti, expires_at)`, `exists(jti)`, `cleanup_expired()` methods
    - Use parameterized queries throughout
    - _Requirements: 13.1, 13.6, 13.7_

  - [x] 2.3 Implement SQLite audit log repository
    - Create `src/agent_registry/audit/sqlite_repository.py` implementing `AuditLogRepository` Protocol
    - Implement auto-creation of `audit_logs` table on startup
    - Implement `append(entry)` as insert-only (no update/delete methods exposed)
    - Implement `list_by_user(user_id)` returning entries where actor_user_id or target_user_id matches
    - Use parameterized queries throughout
    - _Requirements: 15.5, 15.7, 15.8_

  - [x] 2.4 Write property tests for repository layer
    - **Property 9: 用户名唯一性约束** — Generate random usernames, verify duplicate creation returns UsernameTaken error
    - **Property 10: 用户记录 CRUD 完整性** — Generate valid user params, verify create→read→delete lifecycle
    - **Property 12: 分页查询正确性** — Generate N records with various offset/limit, verify result count = min(limit, max(0, N-offset))
    - **Property 13: SQL 注入防护** — Generate strings with SQL injection patterns as username/password, verify database state unchanged
    - **Validates: Requirements 7.1, 7.2, 7.5, 7.6, 8.5, 8.6, 8.7, 8.8**

- [x] 3. Implement authentication core
  - [x] 3.1 Implement Password_Hasher module
    - Create `src/agent_registry/auth/password.py` with `hash_password(plain: str) -> str` and `verify_password(plain: str, hashed: str) -> bool`
    - Use passlib bcrypt with cost factor >= 12
    - Implement password validation function: accept if 8 <= len(password) <= 128
    - _Requirements: 2.3, 12.7_

  - [x] 3.2 Implement JWT token utilities
    - Create `src/agent_registry/auth/token.py` with `create_token(user: User) -> str` and `decode_token(token: str) -> TokenClaims`
    - Include claims: sub (user_id), username, role, token_version, jti (UUID), iat, exp (iat + 86400)
    - Use HMAC-SHA256 signing with configurable secret key
    - Raise `TokenExpired` or `TokenInvalid` on decode failure
    - _Requirements: 4.2, 4.3, 5.2_

  - [x] 3.3 Implement Auth_Service (login, register, init)
    - Create `src/agent_registry/auth/service.py` with `AuthService` class
    - Implement `check_init_status()`: query user count, return whether system is initialized
    - Implement `initialize_admin(password)`: validate password, create admin user with approval_status=approved, return JWT
    - Implement `login(username, password)`: validate inputs non-empty, check account lockout (5 failures in 15 min), verify credentials, check approval_status and account_status, issue JWT, record audit log
    - Implement `register(username, password, confirm_password)`: validate inputs, create user with role=viewer, approval_status=pending, account_status=active
    - Implement `logout(token_claims)`: add jti to blocklist, record audit log
    - Return generic error for both username-not-found and password-mismatch (prevent user enumeration)
    - _Requirements: 1.1, 2.1, 2.2, 2.4, 2.6, 4.1, 4.4, 4.5, 4.6, 4.7, 4.8, 11.2, 11.5, 11.6, 14.5_

  - [x] 3.4 Write property tests for auth core
    - **Property 1: 密码验证边界正确性** — Generate strings of various lengths, verify acceptance iff 8 <= len <= 128
    - **Property 2: 密码哈希使用 bcrypt 且代价因子 >= 12** — Generate valid passwords, verify hash prefix and cost factor
    - **Property 5: JWT Token 声明正确性** — Generate user objects, verify token claims match and exp - iat == 86400
    - **Property 4: 登录错误消息不可区分性** — Generate username-not-found vs password-wrong scenarios, verify identical error responses
    - **Validates: Requirements 1.6, 2.1, 2.3, 2.5, 4.2, 4.3, 4.4, 4.5, 11.4, 12.3, 12.7**

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement auth middleware and RBAC engine
  - [x] 5.1 Implement JWT auth middleware
    - Create `src/agent_registry/auth/middleware.py` as FastAPI dependency
    - Exclude public endpoints: `/api/v1/auth/login`, `/api/v1/auth/register`, `/api/v1/auth/init-status`, `/api/v1/auth/init`
    - Extract Bearer token from Authorization header
    - Verify JWT signature and expiration
    - Check jti against Token_Blocklist
    - Query user token_version from DB, reject if token.token_version < user.token_version
    - Check user account_status is active
    - Inject current_user into request state
    - Return 401 for any auth failure (no detail leakage)
    - _Requirements: 5.2, 5.3, 6.6, 13.6_

  - [x] 5.2 Implement RBAC_Engine
    - Create `src/agent_registry/auth/rbac.py` with permission matrix as FastAPI dependency
    - Define permission rules: Admin=all, Operator=non-user-management CRUD, Viewer=GET only on non-user endpoints
    - All authenticated users can access `/api/v1/auth/change-password`
    - Return 403 with PERMISSION_DENIED error for unauthorized access
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.8_

  - [x] 5.3 Register middleware and exception handlers in FastAPI app
    - Update `src/agent_registry/api/app.py` to register auth middleware
    - Add global exception handlers mapping domain exceptions to HTTP error responses (unified JSON format)
    - Wire dependency injection for repositories (UserRepository, TokenBlocklistRepository, AuditLogRepository)
    - _Requirements: 6.6, 4.8_

  - [x] 5.4 Write property tests for RBAC engine
    - **Property 7: RBAC 权限矩阵一致性** — Generate (role, endpoint, method) triples, verify authorization matches permission matrix
    - **Property 8: 认证优先于授权** — Generate requests with missing/expired/invalid tokens, verify 401 returned without permission check
    - **Validates: Requirements 6.2, 6.3, 6.4, 6.5, 6.6, 7.8, 10.3, 10.9**

- [x] 6. Implement user management API
  - [x] 6.1 Implement user management service
    - Create `src/agent_registry/user/service.py` with `UserService` class
    - Implement `create_user(username, password, role)`: validate inputs, hash password, set approval_status=approved, create in repository, record audit log
    - Implement `list_users(offset, limit, filter)`: return paginated user list without password_hash
    - Implement `get_user(user_id)`: return user details without password_hash
    - Implement `update_role(user_id, new_role)`: update role, record audit log
    - Implement `delete_user(user_id)`: check last-admin protection, increment token_version, delete, record audit log
    - Implement `approve_user(user_id)` and `reject_user(user_id)`: update approval_status, increment token_version on reject, record audit log
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 11.8, 11.9, 11.11_

  - [x] 6.2 Implement user management API routes
    - Create `src/agent_registry/api/user_routes.py` with FastAPI router
    - `GET /api/v1/users` — list users with pagination and optional approval_status filter
    - `POST /api/v1/users` — create user (Admin only)
    - `GET /api/v1/users/{id}` — get user details
    - `PUT /api/v1/users/{id}/role` — update role
    - `PUT /api/v1/users/{id}/approval` — approve/reject user
    - `PUT /api/v1/users/{id}/status` — suspend/activate user
    - `POST /api/v1/users/{id}/reset-password` — admin reset password
    - `DELETE /api/v1/users/{id}` — delete user
    - `GET /api/v1/users/{id}/audit-logs` — get user audit logs
    - Register router in app with RBAC dependency (Admin only)
    - _Requirements: 7.1, 7.3, 7.8, 10.9, 11.7, 11.10, 14.8, 15.6_

  - [x] 6.3 Implement auth API routes
    - Create `src/agent_registry/api/auth_routes.py` with FastAPI router
    - `GET /api/v1/auth/init-status` — check if system initialized (public)
    - `POST /api/v1/auth/init` — initialize admin account (public, one-time)
    - `POST /api/v1/auth/login` — user login (public)
    - `POST /api/v1/auth/register` — user registration (public)
    - `POST /api/v1/auth/logout` — user logout (authenticated)
    - `POST /api/v1/auth/change-password` — change own password (authenticated)
    - Register router in app
    - _Requirements: 2.1, 2.2, 2.4, 2.6, 4.1, 4.6, 5.4, 11.1, 11.2, 12.1, 12.4_

- [x] 7. Implement password management and account status
  - [x] 7.1 Implement password change and admin reset
    - Add `change_password(user_id, current_password, new_password, confirm_password)` to AuthService
    - Verify current password matches stored hash
    - Validate new password length (8-128) and confirm match
    - Hash new password, update in repository, increment token_version
    - Add `admin_reset_password(target_user_id, new_password)` to UserService
    - Hash new password, update in repository, increment token_version for target user
    - Record audit log for both operations
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7_

  - [x] 7.2 Implement account suspend/activate
    - Add `suspend_user(admin_user_id, target_user_id)` to UserService
    - Check last-active-admin protection (cannot suspend last active admin)
    - Check self-suspend protection (admin cannot suspend themselves)
    - Update account_status to suspended, increment token_version
    - Add `activate_user(target_user_id)` to UserService
    - Update account_status to active
    - Record audit log for both operations
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.6, 14.7, 14.9_

  - [x] 7.3 Write property tests for token revocation and account status
    - **Property 17: 账户状态转换与令牌撤销** — Generate user with token_version N, increment version, verify old tokens rejected
    - **Property 11: 最后一个活跃 Admin 保护** — Generate state with single active admin, verify delete and suspend both rejected
    - **Property 20: Admin 不能挂起自身** — Generate admin user, verify self-suspend rejected
    - **Property 23: 账户锁定阈值** — Generate sequences of failed login attempts, verify lockout after 5 failures in 15 min window
    - **Validates: Requirements 4.7, 7.7, 12.4, 12.6, 13.3, 13.4, 13.8, 14.6, 14.7, 14.9**

- [x] 8. Implement audit logging
  - [x] 8.1 Implement Audit_Logger service
    - Create `src/agent_registry/audit/logger.py` with `AuditLogger` class
    - Implement `log(actor_user_id, target_user_id, action_type, action_detail, source_ip)` method
    - Define action_type enum: login_success, login_failed, account_locked, logout, user_created, user_deleted, role_changed, user_approved, user_rejected, password_changed, password_reset, account_suspended, account_activated
    - Integrate AuditLogger calls into AuthService and UserService methods
    - _Requirements: 15.1, 15.2, 15.3, 15.4_

  - [x] 8.2 Write property tests for audit logging
    - **Property 21: 审计日志完整性与不可变性** — Generate security events, verify audit entries created with all required fields, verify no update/delete API exists
    - **Property 22: 审计日志按用户查询正确性** — Generate entries for multiple users, verify query returns exactly matching entries (actor or target)
    - **Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.6, 15.7**

- [x] 9. Checkpoint - Ensure all backend tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Implement frontend auth types and API layer
  - [x] 10.1 Create frontend auth types and API client
    - Create `ui/src/types/auth.ts` with TypeScript interfaces: User, UserPublic, TokenClaims, LoginRequest, RegisterRequest, ChangePasswordRequest, InitStatusResponse, AuthResponse, ErrorResponse
    - Create `ui/src/api/auth.ts` with API functions: checkInitStatus, initializeAdmin, login, register, logout, changePassword
    - Create `ui/src/api/users.ts` with API functions: listUsers, createUser, getUser, updateRole, approveUser, rejectUser, suspendUser, activateUser, resetPassword, deleteUser, getUserAuditLogs
    - Add Authorization header injection for authenticated requests
    - _Requirements: 1.1, 4.1, 5.1, 7.1, 7.3_

  - [x] 10.2 Implement useAuth composable and token store
    - Create `ui/src/composables/useAuth.ts` with reactive auth state management
    - Implement token storage in localStorage with dedicated key
    - Implement `login()`, `logout()`, `register()`, `initAdmin()` methods
    - Implement `isAuthenticated` computed property (check token existence and expiration)
    - Implement `currentUser` computed property (decode token claims)
    - Implement `hasRole(role)` helper for role-based UI rendering
    - _Requirements: 5.1, 5.4, 5.5_

- [x] 11. Implement frontend login page and route guards
  - [x] 11.1 Implement LoginView with init detection and registration
    - Create `ui/src/views/LoginView.vue` with three states:
      - Loading state: visible spinner while checking init status (max 5 seconds)
      - Init form: password + confirm password fields (when no users exist)
      - Login form: username + password fields with "注册账户" link
    - Implement form validation: password 8-128 chars, confirm match
    - Display specific error messages for: invalid credentials, account pending, account rejected, account suspended, account locked
    - Display HTTPS warning in production when connection is not secure
    - On successful login: store token, redirect to returnUrl or agent list
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.4, 3.1, 3.2, 3.4, 4.1, 9.1, 9.4, 9.5, 11.1_

  - [x] 11.2 Implement Registration form within LoginView
    - Add registration form state to LoginView (toggled by "注册账户" link)
    - Include username (1-64 chars), password (8-128 chars), confirm password fields
    - Validate inputs client-side before submission
    - Display success message "注册成功，请等待管理员审核" on successful registration
    - Display specific validation errors (username taken, password policy, mismatch)
    - Provide "返回登录" link to switch back to login form
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

  - [x] 11.3 Implement Vue Router guards
    - Update `ui/src/router/index.ts` to add auth route (`/login`)
    - Create `ui/src/router/guards.ts` with `beforeEach` navigation guard
    - Redirect unauthenticated users to `/login?returnUrl=<original_path>`
    - Redirect authenticated users away from `/login` to agent list
    - Add user list route (`/users`) with admin-only meta
    - Redirect non-admin users attempting to access `/users` to agent list
    - _Requirements: 9.1, 9.2, 9.3, 10.9_

- [x] 12. Implement user list page and navigation updates
  - [x] 12.1 Update NavSidebar with user list entry
    - Modify `ui/src/components/NavSidebar.vue` to add "用户列表" navigation item after Statistics
    - Conditionally render based on current user role (Admin only)
    - Match existing icon style, font, spacing, and active highlight pattern
    - _Requirements: 10.1, 10.2, 10.3_

  - [x] 12.2 Implement UserListView with dual-panel layout
    - Create `ui/src/views/UserListView.vue` with left-right panel layout
    - Left panel: user card list with avatar, username, role badge, account_status badge, approval_status badge
    - Left panel header: "用户列表 (N)" showing total count
    - Left panel: refresh button to reload user list
    - Left panel: filter by approval_status (all / pending)
    - Right panel: selected user details (username, role, status, created_at, id)
    - Right panel: action buttons (approve/reject for pending, suspend/activate, reset password, delete)
    - Right panel: audit log list for selected user
    - _Requirements: 10.4, 10.5, 10.6, 10.7, 10.8, 11.7, 11.10, 14.8, 15.6_

  - [x] 12.3 Implement useUsers composable
    - Create `ui/src/composables/useUsers.ts` with reactive user list state
    - Implement `fetchUsers(filter?)`, `approveUser(id)`, `rejectUser(id)`, `suspendUser(id)`, `activateUser(id)`, `resetPassword(id, newPassword)`, `deleteUser(id)`, `updateRole(id, role)`, `fetchAuditLogs(userId)` methods
    - Handle error responses and display appropriate messages
    - _Requirements: 7.1, 7.3, 7.4, 7.6, 11.8, 11.9, 14.3, 14.4_

- [x] 13. Checkpoint - Ensure frontend builds and all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 14. Integration tests
  - [x] 14.1 Write backend integration tests for auth API
    - Create `tests/integration/test_auth_api.py` using FastAPI TestClient
    - Test init-status endpoint (returns uninitialized when no users)
    - Test init endpoint (creates admin, returns JWT)
    - Test login success and failure scenarios
    - Test registration flow (create pending user, verify cannot login)
    - Test logout (token added to blocklist)
    - Test change-password (old tokens invalidated)
    - Test account lockout after 5 failed attempts
    - _Requirements: 1.1, 2.1, 2.2, 2.4, 2.6, 4.1, 4.4, 4.7, 5.4, 11.2, 11.5, 12.1, 12.4_

  - [x] 14.2 Write backend integration tests for user management API
    - Create `tests/integration/test_user_api.py` using FastAPI TestClient
    - Test CRUD operations (create, list, get, update role, delete)
    - Test approval flow (approve/reject pending users)
    - Test suspend/activate flow
    - Test last-admin protection (cannot delete/suspend last admin)
    - Test self-suspend protection
    - Test admin reset password
    - Test RBAC enforcement (operator/viewer cannot access user endpoints)
    - Test audit log retrieval
    - _Requirements: 6.2, 6.3, 6.4, 6.5, 7.1, 7.2, 7.4, 7.5, 7.6, 7.7, 7.8, 11.8, 11.9, 14.3, 14.4, 14.7, 14.9, 15.6_

  - [x] 14.3 Write frontend unit tests
    - Create `ui/src/composables/__tests__/useAuth.test.ts` testing token storage, login/logout flow, role detection
    - Create `ui/src/router/__tests__/guards.test.ts` testing route guard redirect logic with returnUrl preservation
    - **Property 14: 路由守卫重定向保留原始 URL** — Verify returnUrl parameter preserved for various route paths
    - **Validates: Requirements 5.1, 5.4, 9.2, 9.3**

- [x] 15. Final property-based tests
  - [x] 15.1 Write property tests for login and token lifecycle
    - **Property 3: 登录凭据验证正确性** — Generate user records with various approval/account statuses and passwords, verify login succeeds only when all conditions met
    - **Property 6: JWT 签名验证完整性** — Generate tokens, tamper with bytes, verify all tampered tokens rejected
    - **Property 19: 单次登出 Blocklist 有效性** — Generate logout scenarios, verify old jti rejected but new tokens work
    - **Property 18: Token Blocklist TTL 清理** — Generate blocklist entries with various expiry times, verify cleanup removes only expired entries
    - **Validates: Requirements 4.1, 5.2, 11.5, 11.6, 13.2, 13.6, 13.7, 14.5**

  - [x] 15.2 Write property tests for registration and approval flow
    - **Property 15: 注册用户默认状态正确性** — Generate registration vs admin-creation, verify correct default states
    - **Property 16: 审核状态转换正确性** — Generate pending users, apply approve/reject, verify state transitions and login ability
    - **Property 24: 用户列表计数一致性** — Generate N users with various statuses, verify count matches and filter sums equal total
    - **Validates: Requirements 6.8, 10.6, 11.2, 11.8, 11.9, 11.10, 11.11, 14.2**

- [x] 16. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- Backend uses Python 3.11+ with FastAPI, Pydantic v2, aiosqlite
- Frontend uses Vue 3 (Composition API), TypeScript, Tailwind CSS 3, Vite
- Testing: pytest + hypothesis (backend), Vitest (frontend)
- The `token_version` mechanism handles bulk token revocation (password change, suspend, delete)
- The `jti` blocklist handles single-token logout only
- All API errors follow unified JSON format: `{ success: false, error: "...", code: "..." }`

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4"] },
    { "id": 2, "tasks": ["2.1", "2.2", "2.3"] },
    { "id": 3, "tasks": ["2.4", "3.1", "3.2"] },
    { "id": 4, "tasks": ["3.3"] },
    { "id": 5, "tasks": ["3.4", "5.1", "5.2"] },
    { "id": 6, "tasks": ["5.3"] },
    { "id": 7, "tasks": ["5.4", "6.1"] },
    { "id": 8, "tasks": ["6.2", "6.3"] },
    { "id": 9, "tasks": ["7.1", "7.2"] },
    { "id": 10, "tasks": ["7.3", "8.1"] },
    { "id": 11, "tasks": ["8.2", "10.1"] },
    { "id": 12, "tasks": ["10.2"] },
    { "id": 13, "tasks": ["11.1", "11.2", "11.3"] },
    { "id": 14, "tasks": ["12.1", "12.2", "12.3"] },
    { "id": 15, "tasks": ["14.1", "14.2"] },
    { "id": 16, "tasks": ["14.3", "15.1", "15.2"] }
  ]
}
```
