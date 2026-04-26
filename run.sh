#!/bin/bash

# PDF RAG 切片服务启动脚本

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 默认配置
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"
MODE="${MODE:-prod}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"

# 激活conda环境
CONDA_ENV="${CONDA_ENV:-/home/gjn/project/fund-val-eastmoney/yes/envs/agentic}"

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}   PDF RAG 切片服务${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

# 检查conda环境
if [ -d "$CONDA_ENV" ]; then
    echo -e "${YELLOW}激活conda环境: $CONDA_ENV${NC}"
    source "$CONDA_ENV/bin/activate"
else
    echo -e "${YELLOW}警告: conda环境不存在: $CONDA_ENV${NC}"
    echo -e "${YELLOW}使用当前Python环境${NC}"
fi

# 检查Python版本
PYTHON_VERSION=$(python --version 2>&1)
echo -e "${GREEN}Python版本: $PYTHON_VERSION${NC}"

# 安装依赖
if [ -f "requirements.txt" ]; then
    echo -e "${YELLOW}检查依赖...${NC}"
    pip install -q -r requirements.txt 2>/dev/null || echo "依赖安装跳过"
fi

# 创建必要的目录
mkdir -p /tmp/pdfslice/output
mkdir -p /tmp/pdfslice/temp

# 启动服务
echo ""
echo -e "${GREEN}启动参数:${NC}"
echo -e "  Host: $HOST"
echo -e "  Port: $PORT"
echo -e "  Mode: $MODE"
echo -e "  Log Level: $LOG_LEVEL"
echo ""

if [ "$MODE" = "dev" ]; then
    echo -e "${YELLOW}开发模式启动 (热重载)${NC}"
    python main.py --host "$HOST" --port "$PORT" --reload --log-level "$LOG_LEVEL"
elif [ "$MODE" = "mock" ]; then
    echo -e "${YELLOW}Mock模式启动 (无需GPU)${NC}"
    python main.py --host "$HOST" --port "$PORT" --mock --log-level "$LOG_LEVEL"
else
    echo -e "${GREEN}生产模式启动${NC}"
    python main.py --host "$HOST" --port "$PORT" --log-level "$LOG_LEVEL"
fi
