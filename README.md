<p align="center">
  <img src="assets/icon.png" width="120" alt="溯算编程 · Susuan Programming">
</p>

<h1 align="center">🔐 2FA Authenticator</h1>

<p align="center"><strong>离线生成两步验证码，换机时用加密备份找回账户。</strong></p>

<p align="center">
  <a href="https://github.com/susbc/2FA/releases/latest">下载最新版</a> ·
  <a href="#使用指南">使用指南</a> ·
  <a href="#本地开发">本地开发</a> ·
  <a href="https://github.com/susbc/2FA/issues">问题反馈</a>
</p>

<p align="center">
  <a href="https://github.com/susbc/2FA/actions/workflows/ci.yml"><img src="https://github.com/susbc/2FA/actions/workflows/ci.yml/badge.svg?branch=main" alt="Tests and lint"></a>
  <a href="https://github.com/susbc/2FA/stargazers"><img src="https://img.shields.io/github/stars/susbc/2FA?style=flat-square" alt="Stars"></a>
  <a href="https://github.com/susbc/2FA/forks"><img src="https://img.shields.io/github/forks/susbc/2FA?style=flat-square" alt="Forks"></a>
  <a href="https://github.com/susbc/2FA/issues"><img src="https://img.shields.io/github/issues/susbc/2FA?style=flat-square" alt="Issues"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License"></a>
</p>

## 📦 下载与安装

**升级或换机前**，请在旧设备上选择 **Settings → Export Backup → Export Encrypted Backup**。将备份文件和密码分开保管，确认新设备能生成有效验证码后再清除旧设备。

| 设备 | [v1.1.0 安装包](https://github.com/susbc/2FA/releases/tag/v1.1.0) | 安装提示 |
| --- | --- | --- |
| iPhone · iOS 15.5+ | [未签名 IPA](https://github.com/susbc/2FA/releases/download/v1.1.0/two-fa-authenticator-ios-unsigned.ipa) | **必须自行签名后安装**，下载后无法直接安装 |
| Android · 大多数手机 | [arm64-v8a APK](https://github.com/susbc/2FA/releases/download/v1.1.0/two-fa-authenticator-arm64-v8a.apk) | 64 位 ARM |
| Android · 旧款手机 | [armeabi-v7a APK](https://github.com/susbc/2FA/releases/download/v1.1.0/two-fa-authenticator-armeabi-v7a.apk) | 32 位 ARM |
| Android · 部分模拟器 | [x86_64 APK](https://github.com/susbc/2FA/releases/download/v1.1.0/two-fa-authenticator-x86_64.apk) | 64 位 x86 |

iPhone 版需使用有效的 Apple 签名证书和匹配的描述文件。Android 包使用调试证书签名。可用 [SHA256SUMS](https://github.com/susbc/2FA/releases/download/v1.1.0/SHA256SUMS) 核对下载文件。

## 使用指南

<p align="center">
  <img src="docs/images/home.png" width="30%" alt="首页验证码列表">
  <img src="docs/images/add-account.png" width="30%" alt="添加账户">
  <img src="docs/images/backup.png" width="30%" alt="备份与恢复">
</p>
<p align="center"><sub>桌面端演示数据 · 验证码列表 / 添加账户 / 备份与恢复</sub></p>

1. **添加账户**　设置主密码后点首页 **+**，可选取二维码图片、粘贴 `otpauth://` 链接或手动输入密钥。手机端还可用相机扫码。
2. **生成验证码**　点按即可复制。TOTP 随时间刷新，HOTP 仅在点击 **Next code** 后推进计数器。
3. **迁移账户**　选择 **Settings → Import Backup → Import Encrypted Backup**，输入备份密码，选取 `.bin` 文件并确认。批量导入会预览并跳过重复账户，保留已有 HOTP 计数器。
4. **连接 GitHub（可选）**　为 OAuth 应用启用 Device Flow，在 **Settings** 填写 Client ID 并点击 **Save GitHub Settings**，再到 **GitHub → Connect GitHub** 授权。恢复备份后需要重新连接。

应用通过 Argon2id 从主密码派生密钥，用 Fernet 逐条加密本地 OTP 密钥。调整自动锁定和剪贴板清理时间后，点击 **Save Security Settings** 保存。**明文 JSON 和 URI 含有密钥，请勿分享。**

## 本地开发

使用 Python 3.10+。界面基于 Flet，验证码由 PyOTP 生成，账户通过 SQLModel 存入本地 SQLite。

```bash
git clone https://github.com/susbc/2FA.git
cd 2FA
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ./extensions/flet_qr_scanner -e ".[dev,tools]"
python main.py
```

- **检查与测试**　运行 `ruff check .` 和 `python -m pytest -q`。
- **Android**　配置 Android SDK 和 JDK 17 后运行 `flet build apk`。
- **iPhone**　在安装了 Xcode、Flutter 和 CocoaPods 的 macOS 上运行 `bash scripts/build-ipa.sh`，或手动运行 [iPhone package](https://github.com/susbc/2FA/actions/workflows/ios.yml) 构建未签名 IPA。

## 💬 联系与支持

- 邮箱：[sscode@yeah.net](mailto:sscode@yeah.net)
- 打开 **Settings → 溯算编程 → 联系作者** 查看微信二维码。
- 在 **溯算编程 → 赞助支持** 中选择微信支付或支付宝，自愿支持项目开发。

欢迎提交 [Issue](https://github.com/susbc/2FA/issues) 或 Pull Request。反馈时请隐去主密码、密钥、验证码和二维码。项目采用 [MIT 许可证](LICENSE)。
