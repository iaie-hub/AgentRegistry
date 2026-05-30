import os

file_path = '/Users/admin/Desktop/code/AgentRegistry/ui/src/views/LoginView.vue'
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

replacements = {
    "'用户名长度不能超过64个字符'": "'Username cannot exceed 64 characters'",
    "'密码长度必须在8-32个字符之间'": "'Password must be between 8 and 32 characters'",
    "'两次输入的密码不一致'": "'Passwords do not match'",
    "'系统不可用，请稍后重试'": "'System unavailable, please try again later'",
    "'密码长度必须至少为8个字符'": "'Password must be at least 8 characters'",
    "'密码长度不能超过32个字符'": "'Password cannot exceed 32 characters'",
    "'系统已完成初始化'": "'System is already initialized'",
    "'初始化失败，请重试'": "'Initialization failed, please try again'",
    "'用户名和密码不能为空'": "'Username and password cannot be empty'",
    "'用户名或密码错误'": "'Invalid username or password'",
    "'您的账户正在等待管理员审核，请耐心等待'": "'Your account is pending admin approval, please wait'",
    "'您的注册申请已被拒绝，请联系管理员了解详情'": "'Your registration was rejected, please contact an admin'",
    "'您的账户已被暂停，请联系管理员'": "'Your account is suspended, please contact an admin'",
    "'账户已被临时锁定，请15分钟后重试'": "'Account temporarily locked, please try again in 15 mins'",
    "'登录失败，请重试'": "'Login failed, please try again'",
    "'用户名不能为空'": "'Username cannot be empty'",
    "'注册成功，请等待管理员审核'": "'Registration successful, please wait for admin approval'",
    "'用户名已被占用'": "'Username is already taken'",
    "'注册失败，请重试'": "'Registration failed, please try again'",
    ">首次设置管理员密码<": ">Set initial admin password<",
    ">注册新账户<": ">Register a new account<",
    ">登录以继续<": ">Log in to continue<",
    "当前连接不安全，密码可能被拦截": "Insecure connection, password may be intercepted",
    "正在检查系统状态...": "Checking system status...",
    "管理员密码</label>": "Admin Password</label>",
    'placeholder="至少8个字符"': 'placeholder="Min 8 characters"',
    "确认密码</label>": "Confirm Password</label>",
    'placeholder="再次输入密码"': 'placeholder="Enter password again"',
    "'设置中...'": "'Setting...'",
    "'设置管理员密码'": "'Set Admin Password'",
    ">用户名</label>": ">Username</label>",
    'placeholder="输入用户名"': 'placeholder="Enter username"',
    ">密码</label>": ">Password</label>",
    'placeholder="输入密码"': 'placeholder="Enter password"',
    "'登录中...'": "'Logging in...'",
    "'登录' }": "'Log In' }",
    "还没有账户？": "Don't have an account?",
    ">注册账户</a>": ">Register</a>",
    'placeholder="1-64个字符"': 'placeholder="1-64 characters"',
    'placeholder="8-32个字符"': 'placeholder="8-32 characters"',
    "'注册中...'": "'Registering...'",
    "'注册' }": "'Register' }",
    "已有账户？": "Already have an account?",
    ">返回登录</a>": ">Back to login</a>",
    "重试连接": "Retry connection",
    "系统不可用，请稍后重试": "System unavailable, please try again later"
}

for k, v in replacements.items():
    content = content.replace(k, v)

with open(file_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Done LoginView.vue")
