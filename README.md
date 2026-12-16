<p align="center">
  <img src="assets/icon.png" width="120" alt="溯算编程 · Susuan Programming">
</p>

<h1 align="center">🔐 2FA Authenticator</h1>

<p align="center"><strong>离线生成两步验证码。iPhone 可直接安装网页版，无需签名或续签。</strong></p>

<p align="center">
  <a href="https://susbc.github.io/2FA/"><strong>打开网页版</strong></a> ·
  <a href="#免签安装-pwa">安装教程</a> ·
  <a href="#备份与迁移">备份与迁移</a> ·
  <a href="#原生版下载">APK / IPA</a> ·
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

## 免签安装 PWA

在浏览器普通窗口打开 [2FA Authenticator](https://susbc.github.io/2FA/)，核对地址为 `https://susbc.github.io/2FA/` 后点 **安装应用**，或按下表操作。请勿在公共设备上使用。

**iPhone 请先安装，再从主屏幕图标打开并创建保险库。** Safari 标签页里的[账户数据不会自动复制到主屏幕 App](https://webkit.org/blog/14787/webkit-features-in-safari-17-2/)。如果已在 Safari 中添加账户，请先[导出加密备份](#备份与迁移)。

| 设备 | 安装步骤 |
| --- | --- |
| [iPhone · Safari](https://support.apple.com/zh-cn/guide/iphone/iphea86e5236/ios) | 点 **共享 → 添加到主屏幕**，如有“作为网页 App 打开”选项，请开启，再点 **添加**。找不到入口时，点共享菜单底部的 **编辑操作**。 |
| [Android · Chrome](https://support.google.com/chrome/answer/9658361?co=GENIE.Platform%3DAndroid&hl=zh-Hans) | 点右上角 **⋮ → 安装并创建快捷方式 → 安装**。部分版本显示 **添加到主屏幕**。 |
| 电脑 · [Chrome](https://support.google.com/chrome/answer/9658361?co=GENIE.Platform%3DDesktop&hl=zh-Hans) / [Edge](https://learn.microsoft.com/zh-cn/microsoft-edge/progressive-web-apps/ux) | 点地址栏的安装图标并确认。Chrome 也可从 **⋮ → 投放、保存和分享 → 将网页安装为应用** 进入。 |

1. **准备离线使用**　首次从图标打开时保持联网，等顶部显示 **离线就绪**。建议断网后重新打开一次，确认能正常使用。
2. **创建保险库**　设置主密码，或选 **从加密备份恢复**。**忘记主密码后无法重置。**
3. **添加账户**　选 **扫码** 使用相机或二维码图片，选 **手动输入** 填写密钥，或选 **粘贴链接** 导入 `otpauth://`。
4. **点击验证码复制**　TOTP 按时间刷新，HOTP 点 **下一组** 才会推进计数器。迁移 HOTP 后只在一台设备上操作。

闲置 5 分钟后保险库自动锁定，也可点工具栏的 **锁定**。联网时网页版会自动检查更新，看到 **发现新版本** 后点 **锁定并更新** 即可刷新。

<p align="center">
  <img src="docs/images/pwa-create.png" width="30%" alt="在手机上创建本地保险库">
  <img src="docs/images/pwa-accounts.png" width="30%" alt="查看示例账户的验证码和倒计时">
  <img src="docs/images/pwa-scan.png" width="30%" alt="扫描二维码或从图片添加账户">
</p>
<p align="center"><sub>网页版手机界面 · 创建保险库 / 示例账户 / 添加账户</sub></p>

## 备份与迁移

**网页版和原生版各自保存账户。** 加密的 `.bin` 备份可双向导入，包含导出时的 HOTP 计数。清除站点数据或[设备存储空间不足](https://webkit.org/blog/14403/updates-to-storage-policy/)时，网页版的本地数据可能丢失。

| 版本 | 导出 | 导入 |
| --- | --- | --- |
| 网页版 | 备份与恢复 → 导出加密备份 | 备份与恢复 → 导入加密备份 |
| 原生版 | Settings → Export Backup → Export Encrypted Backup | Settings → Import Backup → Import Encrypted Backup |

添加账户后、升级或换机前，请设置**独立的备份密码**，把 `.bin` 文件保存到设备以外的安全位置。分开保管文件和密码，另存各网站的恢复码。用备份密码导入，确认能登录对应网站后再清除旧设备数据。**明文 JSON 和 URI 含有密钥，请勿分享。**

网页版用 Argon2id 从主密码派生密钥，通过 Web Crypto 的 AES-GCM 加密后存入本机 IndexedDB。根据浏览器的[同源策略](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Same-origin_policy#cross-origin_data_storage_access)，同一 [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) 账户在 `https://susbc.github.io` 下的其他项目也可能访问这份加密数据。

## 原生版下载

| 设备 | [最新正式版](https://github.com/susbc/2FA/releases/latest) | 安装提示 |
| --- | --- | --- |
| iPhone · iOS 15.5+ | [未签名 IPA](https://github.com/susbc/2FA/releases/latest/download/two-fa-authenticator-ios-unsigned.ipa) | **必须自行签名后安装**，见[分步教程](#iphone-自行签名与安装) |
| Android · 大多数手机 | [arm64-v8a APK](https://github.com/susbc/2FA/releases/latest/download/two-fa-authenticator-arm64-v8a.apk) | 64 位 ARM |
| Android · 旧款手机 | [armeabi-v7a APK](https://github.com/susbc/2FA/releases/latest/download/two-fa-authenticator-armeabi-v7a.apk) | 32 位 ARM |
| Android · 部分模拟器 | [x86_64 APK](https://github.com/susbc/2FA/releases/latest/download/two-fa-authenticator-x86_64.apk) | 64 位 x86 |

iPhone 版需使用有效的 Apple 签名证书和匹配的描述文件。Android 包使用调试证书签名。可用 [SHA256SUMS](https://github.com/susbc/2FA/releases/latest/download/SHA256SUMS) 核对下载文件。

从 **v1.1.1** 起，原生版在创建或解锁保险库后检查 GitHub 最新正式版。点 **查看更新** 打开发布页，点 **×** 关闭本次提醒。检查不发送账户、验证码、令牌或本地版本号，断网不影响生成验证码。旧版需手动升级。

### iPhone 自行签名与安装

<details>
<summary>展开 IPA 签名、安装、续签与常见问题（仅原生版需要）</summary>

[Mac 准备](#mac-准备) · [Windows 准备](#windows-准备) · [安装 IPA](#安装-ipa) · [旧版 iOS](#旧版-ios) · [备份与续签](#备份与续签) · [常见错误](#常见错误)

上表的 `.ipa` 是未签名的真机安装包，下载后无法直接打开。用自己的 Apple 账户签名即可安装，无需购买开发者会员。**免费签名 7 天后过期，届时应用无法打开。** 请提前保存各网站的恢复码，避免失去登录途径。

- **iOS 17.4 及以上**　以下使用电脑上的 AltServer 和手机上的 **AltStore Classic**。在[官网](https://altstore.io/)选择 Classic。[AltStore PAL](https://faq.altstore.io/altstore-pal-v.-altstore-classic) 只分发经过公证的应用，无法导入这里的 IPA。
- **iOS 15.5 至 17.3**　本应用支持这些版本，但 [AltStore Classic 2.3 起要求 iOS 17.4](https://faq.altstore.io/release-notes/altstore)。请直接看[旧版 iOS](#旧版-ios)。

> 签名工具由第三方提供，会经手 Apple 账户登录。请在可信电脑上使用官网下载的工具，可单独准备一个自己控制的 Apple 账户。不要把密码、验证码、密钥或备份交给代签服务或项目维护者。签名无需打开账户库。

#### Mac 准备

1. 在 macOS 11 或更高版本上下载 [AltServer for macOS](https://faq.altstore.io/altstore-classic/how-to-install-altstore-macos)，将 `AltServer.app` 拖进“应用程序”并打开。菜单栏会出现 AltServer 图标。
2. 用数据线连接并解锁 iPhone，在访达中选中手机，按提示在两端确认信任。在“通用”中勾选[“接入 Wi-Fi 时显示此 iPhone”](https://support.apple.com/zh-cn/102471)，点“应用”。
3. 点菜单栏的 **AltServer → Install AltStore → 你的 iPhone**。如果提示安装邮件插件，按[插件说明](https://faq.altstore.io/altstore-classic/how-to-install-altstore-macos/enable-mail-plug-in)操作。接着[安装 IPA](#安装-ipa)。

#### Windows 准备

1. 在 Windows 10 或更高版本上，按 [AltServer 当前安装说明](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows)从 Microsoft Store 安装最新版 iTunes。此流程无需安装 iCloud。
2. 下载 AltServer for Windows，解压 `AltInstaller.zip`，运行 `Setup.exe`。从开始菜单以管理员身份运行 AltServer，防火墙提示时仅允许受信任的专用网络。
3. 用数据线连接并解锁 iPhone，按提示信任电脑。打开 iTunes 登录 Apple 账户，点左上角设备图标，进入“摘要”，勾选[“通过 Wi-Fi 与此 iPhone 同步”](https://support.apple.com/zh-cn/guide/itunes/itns3751d862/12.13/windows/10)，点“应用”。
4. 在任务栏右下角点 **AltServer → Install AltStore → 你的 iPhone**。

#### 安装 IPA

1. 在 AltServer 中输入用于签名的 Apple 账户，按提示完成双重认证。等待手机上出现 AltStore 图标。保持电脑联网、AltServer 运行，首次安装建议保持数据线连接。
2. 在 iPhone 的 **设置 → 通用 → VPN 与设备管理** 中，找到“开发者 App”下自己的账户，点“信任”并按提示确认。只信任自己刚使用的账户。
3. **iOS 16 及以上**还要前往 **设置 → 隐私与安全性 → 开发者模式**，打开开关，重启手机，解锁后确认启用并输入设备密码。[Apple 说明了此设置对设备安全性的影响](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)。
4. 在 iPhone 上用 Safari 下载上表的 IPA，保存到“文件”里的“下载项”，保留 `.ipa` 后缀，无需解压。打开 AltStore Classic，允许访问本地网络，按提示用同一 Apple 账户登录。
5. 点 **My Apps → ＋**，选中 `two-fa-authenticator-ios-unsigned.ipa`。等待签名安装完成，确认 **My Apps** 中出现 **TwoFA Authenticator** 和剩余天数。在主屏幕打开验证器，首次使用时设置主密码并点 **Create Vault**。

#### 旧版 iOS

在 iOS 15.5 至 17.3 上，可用 [Sideloadly](https://sideloadly.io/) 直接从电脑签名安装。使用前可查阅其[隐私说明](https://sideloadly.io/privacy)。此流程无需 AltStore。

1. 在 Mac 或 Windows 电脑上安装 Sideloadly，下载上表的 IPA。Windows 用户按 **Sideloadly 下载页**的提示准备 Apple 网页版 iTunes 和 iCloud。此处的 Windows 依赖与 AltServer 不同。
2. 用数据线连接并解锁 iPhone，确认信任。打开 Sideloadly，选中自己的设备，把 IPA 拖进窗口，使用 **Apple ID** 签名方式，输入自己的 Apple 账户，点 **Start** 并按提示完成认证。
3. 安装完成后，按[安装 IPA](#安装-ipa)第 2、3 步信任自己的账户并按系统版本启用开发者模式。打开验证器。到期前用相同账户和应用标识重复第 2 步，或在 Sideloadly 中设置自动续签并确认刷新成功。

#### 备份与续签

- **先备份账户。** 添加账户后及升级、换机、换签名工具前，在验证器点 **Settings → Export Backup → Export Encrypted Backup**，设置备份密码并点 **Export**。把 `two_fa_backup.bin` 保存到手机以外的安全位置，密码分开保管。安装包不含你的账户。
- **每周提前续签。** [免费个人账户的描述文件有效期为 7 天](https://developer.apple.com/help/account/basics/about-your-developer-account)。建议每 5 天提醒一次。让电脑运行 AltServer，手机和电脑接入同一 Wi-Fi 或通过数据线连接。打开 AltStore Classic，点 [My Apps → Refresh All](https://faq.altstore.io/altstore-classic/your-altstore)，确认 AltStore 和验证器的剩余天数都已更新。后台刷新可能失败。
- **升级或恢复。** 备份后用原签名账户和原工具安装新版 IPA，保持应用标识不变，不要先删除旧版。若需恢复，在验证器点 **Settings → Import Backup → Import Encrypted Backup**，输入备份密码，点 **Import**，选择 `.bin` 文件，核对预览后确认。验证新设备可以登录对应网站后再清除旧机。

#### 常见错误

| 现象 | 处理方法 |
| --- | --- |
| “未受信任的开发者”或要求开发者模式 | 按[安装 IPA](#安装-ipa)第 2、3 步检查。找不到开关时，先确认手机与电脑已配对且签名应用已经装到手机上。 |
| `Could not find AltServer` | 保持电脑唤醒，确认 AltServer 正在运行。检查 iPhone 的[本地网络权限](https://support.apple.com/zh-cn/102229)和电脑的专用网络防火墙设置。仍找不到时，接回数据线并解锁手机。[连接排查](https://faq.altstore.io/altstore-classic/troubleshooting-guide) |
| 提示达到应用数上限 | 免费账户每台设备最多安装 3 个此类应用，AltStore 自身也占一个。备份后在 **My Apps** 停用其他暂时不用的应用来腾出名额。 |
| 提示达到 App ID 上限 | 7 天内最多注册 10 个 App ID。可在 [My Apps → View App IDs](https://faq.altstore.io/altstore-classic/app-ids) 查看到期时间，等待名额释放。 |
| 签名已过期，应用打不开 | **先别删除验证器。** 若 AltStore 能打开，立即点 **Refresh All**。若它也已过期，先通过电脑的 **Install AltStore** 用原账户重装 AltStore，再尝试刷新。急需登录时用对应网站的恢复码。 |

</details>

### 原生版使用指南

<p align="center">
  <img src="docs/images/home.png" width="30%" alt="首页验证码列表">
  <img src="docs/images/add-account.png" width="30%" alt="添加账户">
  <img src="docs/images/backup.png" width="30%" alt="备份与恢复">
</p>
<p align="center"><sub>原生版桌面演示 · 验证码列表 / 添加账户 / 备份与恢复</sub></p>

1. **添加账户**　设置主密码后点首页 **+**，可选取二维码图片、粘贴 `otpauth://` 链接或手动输入密钥。手机端还可用相机扫码。
2. **生成验证码**　点按即可复制。TOTP 随时间刷新，HOTP 仅在点击 **Next code** 后推进计数器。
3. **[迁移账户](#备份与迁移)**　批量导入会预览并跳过重复账户，保留已有 HOTP 计数器。
4. **连接 GitHub（可选）**　为 OAuth 应用启用 Device Flow，在 **Settings** 填写 Client ID 并点击 **Save GitHub Settings**，再到 **GitHub → Connect GitHub** 授权。恢复备份后需要重新连接。

原生版通过 Argon2id 从主密码派生密钥，用 Fernet 逐条加密本地 OTP 密钥。调整自动锁定和剪贴板清理时间后，点击 **Save Security Settings** 保存。

## 本地开发

克隆仓库后，分别从项目根目录运行下面的命令。

```bash
git clone https://github.com/susbc/2FA.git
cd 2FA
```

### 网页版

使用 Node.js 22。要同时测试原生版备份互通，请先激活下方的 Python 环境，或将 `PYTHON` 指向装有原生版依赖的解释器。

```bash
cd web
npm ci
npm test
npm run build
npx playwright install chromium webkit
npm run test:e2e
node e2e/serve.mjs
```

在 [本机预览](http://127.0.0.1:4173/2FA/) 中检查安装与离线使用。网页版相关改动合入 `main` 后，[GitHub Actions](https://github.com/susbc/2FA/actions/workflows/pages.yml) 会运行测试，通过后仅将 `web/dist` 部署到 GitHub Pages。

### 原生版

使用 Python 3.10+、Flet、PyOTP 和 SQLite。

```bash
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
- 点击网页版页脚的 **溯算编程**，或打开原生版 **Settings → 溯算编程**，可查看作者微信和自愿赞助入口。

欢迎提交 [Issue](https://github.com/susbc/2FA/issues) 或 Pull Request。反馈时请隐去主密码、密钥、验证码和二维码。项目采用 [MIT 许可证](LICENSE)。
