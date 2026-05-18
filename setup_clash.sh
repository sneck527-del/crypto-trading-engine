# ── Clash 配置下载脚本 ──
# 用法: bash setup_clash.sh "https://your-subscription-url"
# 然后在 NAS 上: docker compose up -d

set -e

SUB_URL="$1"
CONFIG_DIR="$(dirname "$0")/clash"

if [ -z "$SUB_URL" ]; then
    echo "❌ 请提供订阅链接"
    echo "用法: bash setup_clash.sh \"https://你的订阅地址\""
    exit 1
fi

mkdir -p "$CONFIG_DIR"

echo "📥 下载 Clash 配置..."
# 下载订阅内容并转换为 Clash 格式
curl -sL -o "$CONFIG_DIR/config.yaml" "$SUB_URL"

if [ ! -s "$CONFIG_DIR/config.yaml" ]; then
    echo "❌ 下载失败，请检查订阅链接是否有效"
    exit 1
fi

# 确保关键端口配置存在
echo "🔧 检查端口配置..."
grep -q "^port:" "$CONFIG_DIR/config.yaml" || cat >> "$CONFIG_DIR/config.yaml" <<EOF

# HTTP 代理端口
port: 7890
# SOCKS5 代理端口
socks-port: 7891
# 外部控制 (Dashboard)
external-controller: 0.0.0.0:9090
allow-lan: true
EOF

echo "✅ Clash 配置已下载到: $CONFIG_DIR/config.yaml"
echo ""
echo "下一步:"
echo "  docker compose up -d    # 启动 Clash + 交易引擎"
echo "  docker compose logs -f  # 查看日志"
