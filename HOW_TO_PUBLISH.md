# 🚀 How to Publish to PyPI (Trusted Publishing)

本项目已自动配置了 **OIDC Trusted Publishing**（免密安全发版）。
你不需要在 GitHub 里存任何密码（API Token），只需在 PyPI 网页端完成一次绑定:

1. 登录 PyPI，访问 [Publishing 设置页](https://pypi.org/manage/account/publishing/)。
2. 找到 **"Add a new pending publisher"** 并填写以下信息（请严格区分大小写）:
   - **PyPI Project Name**: `pyside-orbit`
   - **Owner**: `eagleye-china`
   - **Repository name**: `pyside-orbit`
   - **Workflow name**: `publish.yml`
   - **Environment name**: `pypi`
3. 点击保存。

完成上述配置后，在本地打上 Git Tag 并推送，或者直接在 GitHub Actions 页面手动触发，即可全自动发版:

```bash
git tag v0.3.0          # 标签必须等于 src/pyside_orbit/__about__.py 的 __version__
git push origin v0.3.0
```

## 发版前自检（三道）

```bash
py scripts/check_all.py                    # 53 项门禁，须 ALL GREEN
py -m pytest tests -q                      # 须全绿
py -m build                                # 出 sdist + wheel
py -m zipfile -l dist/pyside_orbit-0.3.0-py3-none-any.whl | grep '\.qml'   # 必须 16 个
```

> **为什么第三条必须看**：`package-data` 的 `qml/Nova/Orbit/*` **不递归**，
> 15 个组件 QML 在 `LayoutShell/`、`Controls/` 两层之下 —— 写错时源码树、demo、
> 画廊一切正常，只有 wheel 里是空的。门禁里已有「打包含嵌套 QML」配置判据，
> 但发版前仍建议直接数一遍。

## 版本号只有一个来源

`src/pyside_orbit/__about__.py` 的 `__version__` 与 `pyproject.toml` 的 `version`
必须一致（`scripts/check_all.py` 的「版本对齐」判 pkg ↔ 冻结面 apiVersion 自洽，
CI 的 `Verify tag matches version` 判 tag ↔ `__about__`）。冻结面
`api/orbit-api-<major.minor.0>.json` 也随版本重签；三者任何一处不合即拦下。
