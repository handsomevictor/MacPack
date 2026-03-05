# tests/integration/test_c_extension_app.py
#
# 集成测试：含 C 扩展的项目端到端构建
# - 使用依赖 numpy（含 .so 扩展）的测试项目
# - 验证 rpath_fixer 正确修复动态库路径
# - 验证 C 扩展不被打包进 deps.zip，保留在 deps_native/
# - 验证构建产物在 Apple Silicon 上可正常执行
