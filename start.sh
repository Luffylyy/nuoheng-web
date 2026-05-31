#!/bin/bash
# 诺恒水晶进销存管理系统 - 启动脚本
# 使用方法：
#   开发模式：bash start.sh dev
#   生产模式：bash start.sh prod

MODE=${1:-dev}

if [ "$MODE" = "prod" ]; then
    echo ">>> 启动生产模式 (端口: 5000)..."
    # 安装依赖
    pip3 install -r requirements.txt
    # 使用 gunicorn 启动（需要先 pip install gunicorn）
    gunicorn -w 2 -b 0.0.0.0:5000 app:app
else
    echo ">>> 启动开发模式 (端口: 5000)..."
    python3 -c "
import sys
sys.path.insert(0, '.')
from database import init_db
init_db()
print('数据库初始化完成')
"
    python3 app.py
fi
