#!/usr/bin/env bash
# 一键安装依赖
set -e

echo "安装 Python 依赖..."
pip install -r requirements.txt

echo "安装 Playwright Chromium 浏览器..."
playwright install chromium

echo ""
echo "✅ 安装完成！"
echo ""
echo "使用步骤："
echo "  1. cp .env.example .env  并填写你的 ANTHROPIC_API_KEY"
echo "  2. 编辑 config.yaml 填写职位要求"
echo "  3. python main.py"
