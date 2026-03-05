# tests/integration/test_pure_python_app.py
#
# 集成测试：纯 Python 项目端到端构建
# - 使用最简 Hello World Python 项目作为测试输入
# - 验证五个阶段全部成功完成
# - 验证输出 .dmg 文件存在且可被 hdiutil 挂载
# - 验证 .app bundle 内部结构正确（Info.plist / 启动脚本 / deps.zip 等）
