import os

file_path = '/Users/admin/Desktop/code/AgentRegistry/ui/src/views/UserListView.vue'
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

replacements = {
    "'zh-CN'": "'en-US'",
    "用户列表 ({{ total }})": "Users ({{ total }})",
    'title="刷新"': 'title="Refresh"',
    ">\\n          <span>刷新</span>": ">\\n          <span>Refresh</span>",
    "全部": "All",
    "待审核": "Pending",
    "加载中...": "Loading...",
    "重试": "Retry",
    "暂无用户": "No users found",
    "选择一个用户查看详情": "Select a user to view details",
    "用户信息": "User Information",
    "<dt class=\"text-slate-500\">用户名</dt>": "<dt class=\"text-slate-500\">Username</dt>",
    "<dt class=\"text-slate-500\">角色</dt>": "<dt class=\"text-slate-500\">Role</dt>",
    "<dt class=\"text-slate-500\">账户状态</dt>": "<dt class=\"text-slate-500\">Account Status</dt>",
    "<dt class=\"text-slate-500\">审核状态</dt>": "<dt class=\"text-slate-500\">Approval Status</dt>",
    "<dt class=\"text-slate-500\">创建时间</dt>": "<dt class=\"text-slate-500\">Created At</dt>",
    "<dt class=\"text-slate-500\">用户 ID</dt>": "<dt class=\"text-slate-500\">User ID</dt>",
    "操作</h4>": "Actions</h4>",
    "通过": "Approve",
    "拒绝": "Reject",
    "挂起": "Suspend",
    "恢复": "Activate",
    "重置密码": "Reset Password",
    "确认删除": "Confirm Delete",
    "删除": "Delete",
    "取消": "Cancel",
    "审计日志": "Audit Logs",
    "暂无审计记录": "No audit logs",
    "为用户 <span": "Set new password for <span",
    "</span> 设置新密码": "</span>",
    "新密码 (至少 8 个字符)": "New password (min 8 characters)",
    "确认重置": "Confirm Reset"
}

for k, v in replacements.items():
    content = content.replace(k, v)

with open(file_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Done UserListView.vue")
