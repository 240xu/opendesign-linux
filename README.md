# OpenDesign for Linux

官方 [`nexu-io/open-design`](https://github.com/nexu-io/open-design) 的 Linux 构建仓库。
**主力产物是 headless（无 Electron）**；桌面 AppImage 作为手工入口保留。

| 产物 | 工作流 | 触发 | 说明 |
|---|---|---|---|
| `OpenDesign-Headless-linux-x64.tar.gz` | `build-headless.yml` | **自动**（cron）+ 手动 | 官方工具链最小构建，含三处上游补丁 |
| `Open.Design-<ns>.AppImage`<br>`od-headless-<ns>.tar.gz` | `build-linux.yml` | **仅手动** | 旧流水线：桌面 AppImage 与旧版 headless |

> **2026-12-13 合并**：最小 headless 流水线原在
> [`240xu/opendesign-headless-min`](https://github.com/240xu/opendesign-headless-min)（2026-12-12，
> 本机部署用的就是它的产物）。现并入本仓库作为**自动构建入口**；旧流水线保留为手工入口、
> 不再定时运行——两条自动流水线会争用同一个 release tag。
>
> 导入来源：`opendesign-headless-min@261662b`。

---

## Headless（主力）

不重写构建系统，所有编译与打包都走上游自带工具链：

```
upstream tag
  → pnpm install --frozen-lockfile
  → 三处源码补丁（见下）
  → pnpm --filter @open-design/web build          # 官方 web 静态导出
  → pnpm exec tools-pack linux build --to dir      # 官方打包器
  → scripts/build.py                               # 版本对齐 + manifest + launcher + tar
  → OpenDesign-Headless-linux-x64.tar.gz
```

| 环节 | 用的东西 | 是否上游 |
|---|---|---|
| web 构建 | `pnpm --filter @open-design/web build` | ✅ 上游脚本 |
| 打包器 | `tools-pack linux build --to dir` | ✅ 上游 `tools/pack` |
| 目录结构 | `out/linux/namespaces/<ns>/{assembled,resources}` | ✅ 上游产物结构 |
| 组装/清单 | `scripts/build.py`（版本对齐、manifest、tar） | ⚠️ 本仓库，纯元数据 |
| launcher | `scripts/make-launcher.py` | ⚠️ 本仓库（官方主进程会自己 return，需要外层拉起） |

**没有**：桌面 AppImage（旧流程另说）、macOS/Windows 变体、镜像站、自研打包格式。

### 三处源码补丁（唯一的上游修改）

`scripts/prepare-upstream.py` 依次应用，**幂等**，锚点变了就报错：

1. **`patch-cms-fingerprint.py`** — 上游 PR [#8538](https://github.com/nexu-io/open-design/pull/8538)
   未合并；不打则打包态 web sidecar 起不来。
2. **`patch-terminal.py`** — 终端生命周期缺陷（新项目 cwd 未落盘 / kill 用 SIGTERM）。
3. **`patch-export-raf.py`** — 纯 Web 端 Export PDF 的离屏沙箱 iframe 中 rAF 被 Chrome
   挂起，捕获桥永远等不到两帧，45s 超时后回退打印弹窗被拦（`Popup blocked!`）。
   给 `srcdoc.ts` 的 `raf()` 加 50ms `setTimeout` 兜底。

### 为什么必须 `ubuntu-22.04`

`node-pty` 在 runner 上现场编译。`ubuntu-latest`（24.04）的编译器 + glibc 会把 `pty.node`
的符号需求拉到 `GLIBC_2.42`，连 24.04 自己都加载不了（终端接口 500 / `TERMINAL_SPAWN_FAILED`）。
22.04 的 glibc 2.35 是当前最低公开 runner 基线，产物在 22.04 / 24.04 均可加载；
工作流最后一步会打印 pty 的最高 GLIBC 符号做回归检查。

---

## 安装 headless

```sh
tar -xzf OpenDesign-Headless-linux-x64.tar.gz
./launcher/open-design-headless-stable --headless
```

launcher 打印 web URL 后退出，它拉起的 sidecar supervisor 会被 init 接管；**必须**放在
supervisor 下（systemd `Restart=always` 或保活脚本），裸前台跑会随 shell 退出而终止。

最小 systemd 单元：

```ini
[Unit]
Description=OpenDesign headless
After=network-online.target

[Service]
Type=simple
User=<service-user>
WorkingDirectory=/opt/open-design
ExecStart=/bin/bash /opt/open-design/bin/start.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 反向代理必需的两处 nginx 修复

**不打这两处补丁，bundle 在反代后不可用。** 只改代理层，不动源码：

```nginx
location / {
    include /etc/nginx/snippets/od-headless.conf;   # ← 两处修复
    proxy_pass http://127.0.0.1:7457;
    proxy_request_buffering off;
    proxy_buffering off;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}
```

snippet 见 [`examples/nginx/od-headless.conf`](examples/nginx/od-headless.conf)。

| 修复 | 缺了会怎样 |
|---|---|
| `proxy_set_header Origin ""` | 所有写操作 403，建项目/发消息全废 |
| `Accept-Encoding ""` + `gzip off` + `sub_filter` | 1080px 以下侧栏开关失效 |

完整分析与升级验证清单见 [`docs/UPSTREAM-LIMITATIONS.md`](docs/UPSTREAM-LIMITATIONS.md)。

> 这两处等于关掉 daemon 自带的 origin 校验。**必须在 nginx 之前做认证**（token/cookie 门），
> 不要做成开放代理。

---

## 桌面 AppImage（手动）

`build-linux.yml` 保留旧流水线，用于需要 Electron 桌面包时：

- 分支 → **Run workflow**，勾选 `build_desktop`，可同时勾 `build_headless` 产出旧版 headless；
- 该版本已有 release 时勾 `force`：产物会**追加**到既有 release（`gh release upload --clobber`），
  不会另建 release。

---

## 触发

| 工作流 | 自动 | 手动 | 外部调度 |
|---|---|---|---|
| `build-headless.yml` | `cron: 23 */6 * * *` | ✅ | ✅ `repository_dispatch: upstream-release` |
| `build-linux.yml` | ❌ | ✅ | ❌ |

> GitHub 的 webhook 是仓库作用域的，不能跨仓库投递上游 release 事件；「上游更新即构建」靠本机
> systemd timer 轮询后调用 `workflow_dispatch` 或 dispatches API。

---

## 仓库布局

```
.github/workflows/
  build-headless.yml    # 主力：最小 headless（自动）
  build-linux.yml       # 旧流程：桌面 AppImage + 旧版 headless（手动）
scripts/                # 主力脚本（minimal 流水线）
scripts/legacy/         # 旧流程脚本（AppImage/旧 headless）
docs/                   # 上游限制、promo 抑制记录
examples/nginx/         # 反代 snippet
```

---

## 版本

- release tag：`vX.Y.Z`，与上游版本对齐；
- 上游 ref 由 `workflow_dispatch` 的 `upstream_ref` 指定，留空取上游最新 release tag；
- 同一版本已存在 release 时默认跳过（`force` 可强制重建）。

## Licence

产物包含上游代码，遵循上游许可；本仓库只包含构建 harness。
