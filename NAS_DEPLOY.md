# 绿联 DXP4800 Plus 部署指南

## 目录
1. 复制文件到 NAS
2. 获取 Clash 配置
3. 启动容器
4. 日常管理
5. 从 Windows 监控

---

## 1. 复制文件到 NAS

在 Windows 文件管理器的地址栏输入：

```
\\你的NAS-IP
```

例：`\\192.168.1.100`

输入你绿联 NAS 的用户名密码登录，把整个项目文件夹 **Crypto Trading & Evolution Engine** 复制进去（放在共享文件夹里，比如 `共享空间1/`）。

确认以下关键文件都在：
- `docker-compose.yml`
- `Dockerfile`
- `.env`（里面有 API 密钥）
- `setup_clash.sh`

---

## 2. 获取 Clash 配置

### 方法 A：在绿联 Web 管理页开终端（推荐）

1. 浏览器打开 `http://你的NAS-IP:9999` 登录绿联 OS
2. 打开 **终端** 应用（Terminal）
3. 点 **新建连接** → 选择 root

然后依次执行：
```bash
# 进到项目目录（根据你实际路径修改）
cd /volume1/共享空间1/Crypto\ Trading\ &\ Evolution\ Engine

# 给脚本执行权限
chmod +x setup_clash.sh

# 下载 Clash 配置（替换成你的订阅链接）
bash setup_clash.sh "https://你的订阅链接"
```

看到 `✅ Clash 配置已下载` 就成功了。

### 方法 B：手动创建 config.yaml

如果你在 Windows 上已经有 Clash 配置文件，直接复制到 NAS 上：
1. 把 `config.yaml` 放进项目目录的 `clash/` 文件夹
2. 确保文件开头有这 3 行（没有就加上）：

```yaml
port: 7890
socks-port: 7891
external-controller: 0.0.0.0:9090
```

---

## 3. 启动容器

### 方法 A：绿联 Web 管理页 Docker（推荐）

1. 打开 **Docker** 应用
2. 点 **项目** → **新建项目**
3. 项目名称：`cte`
4. 路径：选择项目文件夹里的 `docker-compose.yml`
5. 点 **部署**

绿联会自动构建镜像并启动两个容器。

### 方法 B：SSH 命令行

```bash
cd /volume1/共享空间1/Crypto\ Trading\ &\ Evolution\ Engine
docker compose up -d
```

首次运行会构建镜像（下载 Python 依赖，约 3-5 分钟，仅第一次需要）。

### 验证启动成功

```bash
# 查看两个容器是否都在运行
docker compose ps

# 应该看到：
#   Name                Status
#   cte-clash           Up (healthy)
#   cte-engine          Up

# 看引擎日志
docker compose logs engine --tail 20

# 看到类似输出即成功：
# Connected to okx (sandbox=True)
# Main trading loop started
```

---

## 4. 日常管理命令

```bash
# 常用操作（在项目目录下执行）
docker compose up -d          # 启动全部
docker compose down           # 停止全部
docker compose restart        # 重启全部
docker compose restart engine # 只重启引擎

# 查看日志
docker compose logs -f            # 全部实时日志
docker compose logs -f engine     # 只看引擎
docker compose logs -f clash      # 只看 Clash
docker compose logs --tail 50     # 只看最后 50 行

# 重建镜像（更新代码后）
docker compose build --no-cache engine
docker compose up -d
```

---

## 5. 从 Windows 监控

引擎在 NAS 后台跑着，你在 Windows 上随时可以看状态：

### 打开监控面板
双击桌面 **CTE Monitor** 快捷方式

→ 监控面板会直接连接 OKX 交易所，拉取实时持仓、余额、交易记录
→ 引擎状态显示 "已停止" 是正常的（monitor 检测的是 Windows 本地引擎进程，不是 NAS 上的）
→ 余额和持仓数据是通过交易所 API 直接获取的，和 NAS 上的引擎数据一致

### 查看交易记录
NAS 上的 `data_files/trade_history.csv` 会持续积累交易记录，打开就能看。

---

## 常见问题

### Q: Clash 订阅链接哪里来？
找机场/代理服务商购买订阅，他们会提供一个 `https://` 开头的链接。

### Q: 如何更换 Clash 配置？
重新运行：`bash setup_clash.sh "https://新订阅链接"` 然后 `docker compose restart clash`

### Q: 如何更新引擎代码？
在 Windows 上改完代码后，重新复制项目文件夹到 NAS，然后：
```bash
docker compose build --no-cache engine
docker compose up -d
```

### Q: 引擎的交易数据会丢吗？
不会。`data_files/` 目录通过 Volume 挂载在容器外，重建容器数据依然存在。

### Q: 怎么判断引擎在正常运行？
```bash
docker compose ps
# engine 状态为 Up 即正常
docker compose logs engine --tail 5
# 应该有 "scan_cycle" 或 "main trading loop" 等日志
```
