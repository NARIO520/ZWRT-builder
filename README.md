# ZWRT-builder

[![Build Firmware](https://github.com/NARIO520/ZWRT-builder/actions/workflows/build-firmware.yml/badge.svg)](https://github.com/NARIO520/ZWRT-builder/actions/workflows/build-firmware.yml)

基于 [fxfall/ZWRT](https://github.com/fxfall/ZWRT) 的 **ZX279133 / ZX279132 光猫自动编译仓库**。

这里不含任何上游源码，只放「怎么编」和「编哪些插件」。每次构建时实时拉取上游，打上本仓库的配置，产出可直接刷机的 ZWRT 固件。

---

## 这是什么

一个纯配置的构建仓库：

- 源码永远是上游最新（或你指定的某个 ref），不持有副本，不存在 fork 同步冲突
- 插件清单、外部包来源、构建参数全部在这里版本化管理
- 构建产物发布在本仓库的 Releases：每次构建把全部成功机型合并到同一个 Release（tag `zwrt-<yymmdd-HHMM>`，设为 Latest，每台机型一个整合包 zip），同时按机型发布 `<机型>-<yymmdd-HHMM>` 更新 Release 供 `luci-app-zwrt-update` 在线升级；两类各保留最近 3 次/份

## 这不是什么

- 不是 ZWRT 的分支，不接受上游代码的 PR，上游的 issue 请提到 [fxfall/ZWRT](https://github.com/fxfall/ZWRT/issues)
- 不提供定制编译服务，不保证任何机型/插件组合可用
- 不包含原厂固件备份，刷机前请自行备份

---

## 仓库结构

```
ZWRT-builder/
├── .github/workflows/build-firmware.yml   # 构建主流程（编译 / 发布 / 部署 / 清理）
├── .github/workflows/cache-keepalive.yml  # 缓存保活（每 3 天刷新 dl / ccache 缓存访问时间）
├── plugins.conf                            # 插件清单（会被拷进源码树）
├── plugins-<机型>.conf                     # 可选：按机型覆盖 plugins.conf
├── packages.extra.conf                     # 上游没有、需要从 GitHub 拉源码的包
├── feeds.extra.conf                        # 可选：额外 feed
├── files/                                  # 可选：覆盖到固件根目录的文件
├── scripts/gen_pages.py                    # 生成 GitHub Pages 门户（固件下载 / 在线源 / 包列表）
├── scripts/clean_dl_junk.sh                # dl 下载残片清理函数（下载源码包 / 仅软件源包两步共用）
└── README.md
```

| 文件 | 作用 | 不写会怎样 |
|---|---|---|
| `build-firmware.yml` | 定义编译、打包、发布、清理全流程 | 无法构建 |
| `cache-keepalive.yml` | 每 3 天恢复一次最新 dl / ccache 缓存以刷新访问时间（防 7 天未用被回收） | 长期不构建后缓存过期，下一轮重新下载/全量重编 |
| `plugins.conf` | 一行一个包名，`-` 前缀表示强制关闭 | 只编机型默认包 |
| `plugins-<机型>.conf` | 可选，同包名以本清单为准，只对指定机型生效 | 所有机型共用 `plugins.conf` |
| `packages.extra.conf` | `包名 仓库地址 [包目录] [源码树目标路径]`，从外部仓库拉源码；第 4 列可选，省略时落到 `package/<包名>`，覆盖 feeds 同名包时填 `feeds/<feed>/...`（如 `feeds/luci/applications/luci-app-mwan3`） | 外部插件不可用 |
| `feeds.extra.conf` | 追加 `src-git` feed | 只用上游四个默认 feed |
| `files/` | 直接覆盖到固件根目录（如 `files/etc/config/network`）；部分配置会被工作流覆盖，见下 | 使用上游默认配置 |
| `scripts/gen_pages.py` | 生成 GitHub Pages 门户（由部署 job 调用） | 门户页面无法生成（在线源与固件不受影响） |
| `scripts/clean_dl_junk.sh` | `clean_dl_junk` 清理函数，下载源码包与仅软件源包两步 `source` 复用 | 两个步骤找不到清理函数，编译直接失败 |

**`files/` 覆盖优先级**：仓库的 `files/` 会先并入源码树，随后工作流硬编码生成 `files/etc/config/zwrt_update`（在线更新指向当前仓库）、`files/etc/apk/repositories.d/customfeeds.list` 与 `distfeeds.list`（在线软件源）。这几处后写入、优先级高于 `files/` 中的同名文件，会直接覆盖；要改这些需改 `build-firmware.yml`，其余文件（如 `etc/config/network`、`etc/config/uhttpd`、`etc/shadow`）可正常放在 `files/` 覆盖。仓库还通过 `files/etc/uci-defaults/85_luci-theme-lusion` 覆盖了主题包自带的首启脚本：只注册 Lusion 主题，不修改默认主题，默认主题保持上游原版 `Design`。

---

## 工作方式

```
触发（定时 / 手动）
   │
   ├─ 准备 /mnt 编译盘、安装编译依赖（check_only 跳过安装依赖）
   ├─ 检出本仓库到 cfg/          ← 拿 plugins.conf 等配置
   ├─ 克隆 fxfall/ZWRT 到 /mnt   ← 拿源码，checkout 到 upstream_ref，记录 commit
   ├─ 载入 APK 签名密钥（secrets.APK_SIGNING_KEY）→ 写入内置在线软件源配置
   ├─ 拷入 cfg 里的配置清单
   ├─ 计算缓存 key → 恢复 dl 周缓存 + ccache 滚动缓存（check_only 跳过）
   ├─ feeds update && install
   ├─ 追加外部插件（同一仓库只 clone 一次）
   ├─ 应用插件清单 → make defconfig（每个包逐个校验，缺一个就报错退出；同时校验仅软件源包名）
   ├─ 写入版本号（含编译时间戳）
   ├─ make download（成功后立即保存 dl 周缓存）&& make -j$(nproc)（启用 ccache，失败仅对首个失败子目录做 -j1 V=s 诊断）
   ├─ 编译仅软件源包（固件产出后临时启用，只生成 .apk 并恢复固件配置；失败/超时只影响在线源，不阻塞固件发布）
   ├─ 收集产物 → 打包整合包（zip）→ 上传 artifact → 各机型上传软件包集合
   ├─ 发布按机型更新 Release（<机型>-<时间戳>，供 luci-app-zwrt-update 在线升级）
   ├─ 失败时：提炼关键错误行（::error:: 注解 + Step Summary）→ 上传失败构建日志（BUILDLOG-*）
   ├─ 保存 ccache 滚动缓存（每轮成功存新 key，恢复按前缀取最新；build job 末尾，尽力而为）
   ├─ 合并所有成功机型的整合包与发布说明 → 创建同一个 Release 并设为 Latest（四机型 zip 同挂一个 tag）
   ├─ 按机型分别整理软件包集合 → 每个机型各自重建签名索引 → 部署 GitHub Pages（门户 + 各机型独立的 apk 在线源）
   └─ 清理：合并 Release 保留最近 3 次、按机型 Release 每机型保留最近 3 份、artifact 每机型保留 3 次、dl 周缓存保留最近 2 份、ccache 只留最新 1 份
```

关键点：**插件名写错不会白等一小时**。「应用插件清单」这一步会对每个包做 `grep` 校验，名字不存在或依赖不满足时立刻 `::error::` 并退出。`check_only` 模式会跳过编译依赖安装和缓存恢复，只保留上游 clone、feeds 与外部插件准备，通常 2~5 分钟就能出结果——仍远好过等一小时编译完才失败。

**缓存策略**：`dl` 与 `ccache` 分开缓存、生命周期不同。`dl` 按「上游仓库 + ref + ISO 周」做 key（`zwrt-dl-<repo>-<ref>-<YYYYWW>`，如 `202653`），`make download` 成功即保存；当周四台机型共用同一 key，各机型先独立恢复（未命中时各自下载），保存时仅首个机型成功，其余因 key 已存在被跳过；「编译仅软件源包」阶段为 repo-only 包新下载的源码发生在 `make download` 之后，不会进入当周 dl 缓存（四机同为 `zte` target，下载集合基本一致，实际影响很小）；`ccache` 每轮成功构建存一个新 key（`zwrt-ccache-<run_id>-<run_attempt>`），下一轮按前缀恢复最新一份，跨轮累计。`cache-keepalive.yml` 每 3 天真恢复一次这两族缓存，避免 7 天无访问被 GitHub 回收（也可在 Actions 页手动触发，支持 `dry_run` 只查看不恢复）。

**失败诊断**：编译失败或仅软件源包失败时，会先执行「失败诊断」步骤——从 `build.log` / `build-repo.log` / 失败子目录的 `error.txt` 里提取真实报错行，发最多 4 条 `::error::` 注解，并把「真实错误行 + 各日志末尾 40 行」写入该次运行的 Step Summary；完整日志仍由 `BUILDLOG-<机型>-<run>-<attempt>` artifact 保留 7 天。

---

## 支持的机型

工作流**只编译以下 4 个机型**，默认全部勾选，一次构建全出这四台；上游其他社区板型未接入本仓库。

| 默认 | input | Profile | 机型 | 产物 |
|:---:|---|---|---|---|
| ✅ | `dev_star_sg350h` | `star_sg350h` | STAR SG350H<br>*兼容 SG351 / SG350 v1.1* | sysupgrade + itb |
| ✅ | `dev_zte_f7005mv3` | `zte_f7005mv3` | ZTE ZXHN F7005MV3 | sysupgrade + itb |
| ✅ | `dev_zte_g7615` | `zte_g7615` | ZTE ZXHN G7615 | sysupgrade + itb |
| ✅ | `dev_zte_g7615av5` | `zte_g7615av5` | ZTE ZXHN G7615AV5 | sysupgrade + itb |

定时构建编 `star_sg350h` + `zte_f7005mv3` + `zte_g7615` + `zte_g7615av5`，四台并行、一次出齐；面板也只有这四项机型勾选。

### 关于输入页的排版

GitHub 的 Run workflow 面板是按 input 顺序竖排的一列，无法分组或折叠。所以这里的做法是：

- 四台机型放在最上面，开关（`release` / `check_only` / `publish_run_id` / `upstream_ref`）放最后
- description 全部压到一行以内，避免每个选项占三行
- 产品名放 description，Profile 名放 README，面板里保持干净

---

## 怎么触发

**手动**

Actions → 左侧 `Build Firmware` → `Run workflow`，按需勾选：

| 参数 | 默认 | 说明 |
|---|:---:|---|
| `dev_*` | 四台全选 | 要编哪些机型，可多选，并行上限 4 |
| `release` | ✅ | 编完创建 Release，并更新 GitHub Pages 门户与在线软件源；定时触发总是创建 |
| `check_only` | ⬜ | 只验证配置不编译，约 2~5 分钟，用来验证包名 |
| `publish_run_id` | 留空 | 仅重新发布在线软件源与门户：填一个历史 run 的 ID（如 `50502544704`），复用该次 `ZWRT-PKGS-*` 产物重新部署 Pages，跳过编译；仅对**最近 3 天内且未被后续 3 次构建挤掉**的 run 有效 |
| `upstream_ref` | 留空 | 上游的 ref，可填分支 / 标签 / commit；留空时用 `vars.UPSTREAM_REF` 或 `master` |

只想验证配置时勾 `check_only` 即可，编译、上传 artifact 和 Release 都会自动跳过（不需要再手动关 `release`）。

只想补发/重发在线软件源时，填 `publish_run_id`（在目标 run 的 URL 里能看到 ID），工作流会跳过编译、直接从该 run 下载 `ZWRT-PKGS-*` artifact 并重新生成索引后部署 GitHub Pages。可重发的范围有限：`ZWRT-PKGS-*` 默认保留 30 天，但工作流会把它改为 **3 天**，且 cleanup 每机型只保留最近 3 份——超出范围的 run 下载不到产物，此时本次不会改动站点（保留上一版），只在 Actions 日志里发一条 warning 并在 Step Summary 写明原因（job 仍显示绿色），需要重发时请改用最近 3 次构建内的 run，或直接重新构建。

一个机型都不勾会直接 `::error::` 退出，不会偷偷回落到默认四台（回落只对定时触发生效）。

**定时**

默认每天一次，北京时间 **01:07**：

```yaml
  schedule:
    - cron: '7 1 * * *'
      timezone: "Asia/Shanghai"
```

改间隔只动这个 block：

```yaml
    - cron: '7 1 * * *'        # 每天 01:07（当前）
    - cron: '7 1 */3 * *'      # 每 3 天 01:07
    - cron: '7 1 * * 1'        # 每周一 01:07
```

三个要点：

- `timezone` 填 IANA 时区名（`Asia/Shanghai`），cron 按该时区解释，**不用再自己换算 UTC**。如果哪天发现任务晚了 8 小时，先检查 `timezone`，别急着手动减 8。
- 分钟故意写 `7` 而不是 `0`：整点是 `schedule` 最拥堵的时刻，容易被延迟几分钟甚至直接丢弃。
- `schedule` 只认默认分支上的 workflow 文件。

---

## 固定上游版本

不填 `upstream_ref` 时，定时触发会优先读取仓库变量 `UPSTREAM_REF`（Settings → Secrets and variables → Actions → Variables），变量未设置则跟随 `master`，上游推什么就编什么。若该变量仍指向已下线的 `next`，需要一并改为 `master` 或删除，否则构建会在拉取上游时失败。手动触发可在 `upstream_ref` 输入框直接覆盖。想复现某次成功的构建，或者上游推了半成品想回退：

```yaml
upstream_ref: '9c7a7060'          # 某个 commit（示例）
upstream_ref: 'master'            # 跟随最新
```

这比 fork + Sync 更直接：不需要合并，不需要解决冲突，只改一个输入或仓库变量。每次 Release 的发布说明都会记录本次实际构建的上游短 commit 与 ref。

---

## 产物

**命名**

```
zwrt-25.12-snapshot-<yymmdd-HHMM>-zte-zx279133-star_sg350h-squashfs-sysupgrade.bin
zwrt-25.12-snapshot-<yymmdd-HHMM>-zte-zx279133-star_sg350h-initramfs.itb
```

前缀 `zwrt` 来自上游默认发行版标识（`VERSION_DIST=ZWRT`）；`25.12-snapshot-<yymmdd-HHMM>` 为固件版本号，文件名经 sanitize 转为小写（`/etc/openwrt_release` 中仍为 `25.12-SNAPSHOT-<yymmdd-HHMM>`）。时间戳为北京时间 `yymmdd-HHMM`（如 `261231-0307`），同一次构建的版本号会同时写进文件名和 `/etc/openwrt_release`，刷完后在 LuCI 概览页可以对照。

**两种镜像**

| 文件 | 用途 |
|---|---|
| `*-squashfs-sysupgrade.bin` | 系统内升级（LuCI「备份/刷写固件」或 `sysupgrade`） |
| `*-initramfs.itb` | U-Boot / 原厂工具首次刷入、救砖 |

当前四台机型均为 `squashfs-sysupgrade.bin` + `initramfs.itb` 两种齐全。

`initramfs-factory.bin` 已由上游移除（kernel1 槽只有 31.5 MiB，装不下带大插件的 initramfs）。需要救砖场景请自备一份历史 factory 镜像长期保存。

**整合包**

编译完成后，每台机型的全部产物会打成一个 zip，Actions artifact 是这份 zip；所有成功机型的 zip 一起发布在**同一个 Release**（tag 为 `zwrt-<yymmdd-HHMM>`，默认四台机型共用）：

```
zwrt-<时间戳>                          # Release tag，如 zwrt-261220-0310
├── zwrt-star_sg350h-261220-0310.zip
├── zwrt-zte_f7005mv3-261220-0310.zip
├── zwrt-zte_g7615-261220-0310.zip
└── zwrt-zte_g7615av5-261220-0310.zip
```

每个 zip 解压后包含：

- `zwrt-25.12-snapshot-<yymmdd-HHMM>-zte-<subtarget>-<机型>-squashfs-sysupgrade.bin`
- `zwrt-25.12-snapshot-<yymmdd-HHMM>-zte-<subtarget>-<机型>-initramfs.itb`

其中 `<subtarget>` 为 `zx279133` 或 `zx279132`：上游 2026-12-26 起将 ZX279132 拆为独立 subtarget，本表仅 `zte_g7615`（G7615 V1）属 `zx279132`，其产物目录与文件名均为 `zte-zx279132`，其余机型为 `zte-zx279133`；工作流会自动按机型选择对应 subtarget。
- `sha256sums.txt`：包内文件校验，解压后 `sha256sum -c sha256sums.txt`
- `packages-<机型>.txt`（完整包清单）、`config-<机型>.txt`（编译配置）、`*.manifest`（镜像文件清单）、`release-notes.md`（发布说明）
- 整合包自身的 SHA256 追加在 Release 说明中对应机型的段落末尾
- Release 说明把各机型的发布说明合并在一起；某台机型编译失败时，其余成功机型照常发布，并在说明开头注明缺失机型

**按机型更新 Release**

与合并 Release 同时，每个成功机型还会发一个 `<机型>-<yymmdd-HHMM>` 的 Release，供 `luci-app-zwrt-update` 在线升级：

```
star_sg350h-261231-0443/      # 每个 Release 包含 upload/ 下全部文件
├── zwrt-25.12-snapshot-261231-0443-zte-zx279133-star_sg350h-squashfs-sysupgrade.bin   ← 插件刷这个
├── zwrt-25.12-snapshot-261231-0443-zte-zx279133-star_sg350h-initramfs.itb
├── sha256sums.txt            ← 插件校验用（含上列 bin 文件名的哈希行）
├── config-<机型>.txt
├── packages-<机型>.txt
├── *.manifest / *.sha256sums
├── release-notes.md
└── zwrt-<机型>-<时间戳>.zip
```

按机型 Release 用 `--latest=false`，不抢合并 Release 的 Latest；发布顺序上 `build` 先于 `publish-release`，所以 Releases 页从上到下依次是「最新合并（Latest）→ 历史合并 → 按机型更新 Release」。在线软件源不受打包方式影响，仍只发布 `.apk`。

**保留策略**

- Actions artifact：30 天（软件源中转用的 `ZWRT-PKGS-*` 保留 3 天）
- 合并 Release（`zwrt-<yymmdd-HHMM>`，Latest）：自动保留最近 3 次
- 按机型更新 Release（`<机型>-<yymmdd-HHMM>`）：每个机型保留最近 3 份；旧版 `ota-<机型>` 滚动 Release 会自动清理
- 在线软件源：GitHub Pages 站点（`https://<owner>.github.io/<repo>/`），每次部署整站覆盖，不计入上面的 3 次保留策略
- Actions 缓存：`dl` 周缓存保留最近 2 份（`zwrt-dl-*`），`ccache` 滚动缓存只留最新 1 份（`zwrt-ccache-*`）；旧版 `zwrt-shared-*` 与按机型拆分的 `dl-*` / `ccache-*` 缓存会被自动清理；两族缓存由 `cache-keepalive.yml` 每 3 天保活一次

---

## 在线更新

固件内置 [`luci-app-zwrt-update`](https://github.com/cheneylaw/luci-app-zwrt-update)（源码来自 `packages.extra.conf`），入口在 LuCI「系统 → ZWRT 固件更新」。

- **按机型匹配**：读取 `/tmp/sysinfo/board_name`，在 Release 列表中按 `^<机型>-[0-9]{6}-[0-9]{4}$` 挑最新一条，取其中第一个 `*-squashfs-sysupgrade.bin`；与 `/etc/openwrt_release` 的 `DISTRIB_RELEASE` 时间戳比较判断是否有新版本。
- **双重校验**：优先用 GitHub API 资产 `sha256` digest，取不到则下载同一 Release 的 `sha256sums.txt` 按文件名精确匹配；刷入前再跑 `sysupgrade -T` 检查镜像。
- **保留配置**：默认保留配置升级，可取消勾选改用 `sysupgrade -n`；保留配置时自动写入 `system.@system[0].zte_onu_net_init=1`，避免首启脚本把自定义 LAN IP 重置为 `192.168.1.1`。
- **下载容错**：默认直连重试 3 次，失败后依次回退 `ghproxy.net`、`gh-proxy.com`；加速镜像只用于传输，完成后仍强制 SHA-256 校验。可在页面自定义仓库（`owner/repo`）、API/下载地址与镜像列表，设置保存在 `/etc/config/zwrt_update`。
- **固件内配置**：构建时写入 `/etc/config/zwrt_update` 的 `repository` 指向当前构建仓库，其余选项沿用插件默认值；插件本身与 `/etc/config/network`、`/etc/config/system` 均在 sysupgrade 保留清单内。
- **旧固件过渡**：已刷旧版且未装本插件的，可在光猫上执行 `sh -c "$(curl -fsSL https://raw.githubusercontent.com/cheneylaw/luci-app-zwrt-update/main/install.sh)"` 一键安装。
- **限制**：只刷 `sysupgrade.bin`，不刷 `initramfs.itb`；路由器需能访问 `api.github.com` 与 `github.com`（未认证 API 限 60 次/小时/IP）。升级前建议先 `sysupgrade -b` 备份配置。

---

## 在线软件源与 GitHub Pages 门户（apk）

固件使用 apk 管理软件包。每次构建（定时或勾选 `release`）结束后，`deploy-pages` job 会把本次各成功机型编译出的 `.apk` **按机型分别**整理到 `pkgs/<机型>/`，每个机型各自用 `apk mkndx` 重建带签名的 `packages.adb` 索引，连同门户页面一起部署到 GitHub Pages。**每个机型一份独立软件源，互不混用**：`kmod-*` 等内核模块、`base-files` 等设备相关包只来自该机型自己的编译产物，不再跨机型合并或互相覆盖。

| 地址 | 内容 |
|---|---|
| `https://<owner>.github.io/<repo>/` | 门户：最新固件下载、在线更新说明、各机型软件源与包列表（可搜索、可直接下载） |
| `https://<owner>.github.io/<repo>/pkgs/<机型>/packages.adb` | 该机型带签名的索引（apk 客户端请求的入口） |
| `https://<owner>.github.io/<repo>/pkgs/<机型>/*.apk` | 该机型的软件包本体 |
| `https://<owner>.github.io/<repo>/pkgs/<机型>/customfeeds.list` | 一行该机型索引地址，方便 `wget` 写入固件 |

固件内自动写入：

- `/etc/apk/repositories.d/customfeeds.list` → `https://<owner>.github.io/<repo>/pkgs/<本机型>/packages.adb`
- `/etc/apk/repositories.d/distfeeds.list` → 清空（官方 `downloads.openwrt.org` 没有这个第三方 target，留着只会让 `apk update` 报 404）

**首次启用 Pages**：仓库 Settings → Pages → Build and deployment → Source 选 **GitHub Actions**（不要选分支，也不要走 Jekyll）。否则 `deploy-pages` 步骤会报 `Get Pages site failed`。Pages 托管依赖仓库为公开仓库（设备需免认证访问）。

**必须先配置固定签名密钥**。固件只信任打包时写入 `/etc/apk/keys/public-key.pem` 的公钥，源索引必须用对应私钥签名；不固定的话每次构建都会换密钥，旧固件会对新源验签失败。在仓库 Settings → Secrets and variables → Actions 添加 Secret `APK_SIGNING_KEY`，值是一把 EC P-256 私钥：

```bash
openssl ecparam -name prime256v1 -genkey -noout -out apk-signing-key.pem
gh secret set APK_SIGNING_KEY --repo <owner>/ZWRT-builder < apk-signing-key.pem
```

- **不要提交** `apk-signing-key.pem`，工作流只从 Secret 读取，公钥由它现场派生
- 未配置时：构建照常进行，但会发出 warning；固件不写入在线源（`customfeeds.list` 为空注释），也不部署 Pages
- 旧的 `pkgs` Release 会在 Pages 首次部署成功后自动删除（在线源已迁移，固件不再指向它）

**能装什么**

软件源只包含本次构建实际编译出的包，不是上游全部包。固件内已有的包可直接用 `apk` 重装/升级；要新增预装插件，在 `plugins.conf` 加入后重编，编出的包会同时进入固件和软件源。

手动接入（固件已内置时无需；把 `<机型>` 换成自己的机型，如 `star_sg350h`）：

```sh
wget -qO /etc/apk/repositories.d/customfeeds.list https://<owner>.github.io/<repo>/pkgs/<机型>/customfeeds.list
apk update
apk add luci-app-ttyd          # 例：安装/重装软件包（强制重装可加 --reinstall）
apk upgrade                    # 按软件源升级已装包（整机升级请用 LuCI「ZWRT 固件更新」）
```

**发布说明**

- 整站原子替换：每次都是一次新的 Pages deployment，不存在旧版先删再传的空窗期；通常 1~2 分钟生效，CDN 缓存最多约 10 分钟
- 限制：Pages 站点上限 1 GiB（按机型分源后合计约 150~200 MiB，约为原来的 4 倍）、带宽软限制约 100 GB/月，个人设备完全够用；软件包合计超过 900 MiB 时工作流会提前告警
- 按机型独立：`pkgs/<机型>/` 只放该机型本次编译出的 `.apk`，同名包不再跨机型合并，`kmod-*`、`base-files`、`default-settings` 等设备相关包天然匹配本机型；门户与构建摘要会逐机型列出包数量与索引地址
- 某机型构建失败或未生成包时，本次该机型没有对应目录，其索引地址暂不可用（门户标注「本次未发布该机型软件源」，固件内地址仍指向它，下一次该机型成功构建后自动恢复）；其余机型不受影响
- 索引缺失时的降级：若本次找不到可用的 host apk、无法重建签名索引，工作流**不会**把上一版 `packages.adb` 硬塞回新站点（Pages 是整站原子替换，旧索引引用的旧版本 `.apk` 可能已不在站点里，设备 `apk update` 后装包会 404 或索引/包校验不符），而是所有机型都不发布索引、不写 `customfeeds.list`，门户逐机型标注「在线软件源暂不可用」并移除已签名徽章；固件下载与在线更新照常，下一次构建成功后自动恢复
- 旧固件过渡：早期版本固件内写的是共用地址 `/pkgs/packages.adb`，按机型分源后该地址不再提供；刷入本次及之后的固件即自动指向本机型索引，旧固件也可按上面的 `wget` 命令手动改为本机型地址
- 门户顶部区块：在「在线软件源（apk）」上方显示黄色**刷机提示**（上游、机型数量、实机验证与刷机前核对提醒）和三张**构建信息卡片**——「当前编译上游 COMMIT」（含内核版本与页面生成时间）、「远程上游最新 COMMIT」（浏览器加载时实时查询 GitHub API 的 `fxfall/ZWRT@master`，与当前编译 commit 不同则显示「上游有新提交」并提供 Compare 链接与刷新按钮）、「当前编译工作流 COMMIT」（含分支与 Run 号、APK 来源机型）。上游 commit / 内核版本 / 工作流 commit 由构建 job 写入软件包集合内的 `meta.json`，`deploy-pages` 汇总为 `build-meta.json` 传给 `gen_pages.py --meta`；历史产物缺少 `meta.json` 时卡片显示占位符，不影响其他内容
- 设备需能访问 `*.github.io`；LuCI 的「系统 → 软件包」使用本机型的那一份源

---

## 刷机

1. 核对机型，确认文件名里的 `DEVICE` 与你的设备一致
2. 备份原厂固件和当前配置（`sysupgrade -b`）
3. `squashfs-sysupgrade.bin` 用于系统内升级；`initramfs.itb` 用于 U-Boot 救砖
4. 刷入后首次登录**立刻修改密码**

默认管理地址 `192.168.1.1`，用户 `root`，密码按上游默认（空）。刷机有风险，务必保留原厂固件备份。

---

## 目前编入的内容

插件清单以 `plugins.conf` 为准，当前在上游默认包基础上额外编入（除特别注明外均来自上游主树，编出的 `.apk` 会自动汇入在线软件源）：

- **ZTE 光猫功能**：`luci-app-zte-audit` + `zte-audit`（L7 行为审计）、`luci-app-zmesh` + `zmeshd` + `zmesh-agent`（Wi-Fi Mesh / EasyMesh）、`luci-app-zte-iptv` + `zte-iptv-omcproxy` + `zte-iptv-msd`（IPTV）、`luci-app-zte-oc`（NPU / CCI / NPPT 频率控制）
- **代理 / 网关**：`luci-app-prism`（轻量透明代理路由 + NPU TUN 控制器）、`luci-app-flowproxy`（流量分流管理界面）、`luci-app-lumen`（纯 C 轻量网关）
- **固件升级**：`luci-app-zwrt-update`（按机型 Release 匹配、SHA-256 校验与在线升级，源码来自 `packages.extra.conf`）
- **可选主题**：`luci-theme-lusion`（玻璃风格 LuCI 主题，自带首页仪表盘与亮/暗/自动模式；默认主题保持上游原版 `Design`，Lusion 仅注册为可选主题，可在 LuCI 中手动切换；源码来自 `packages.extra.conf`）

其余保持上游默认：

- **ZTE 光猫（机型默认）**：`luci-app-zte-pon`、`luci-app-zte-sqm`、`npu-qos`、`sqm-npu-policy`、`zte-pon-tools`、`zte-core` 等机型自带包
- **外部包与 feed**：外部包源码由 `packages.extra.conf` 管理，额外 feed 由 `feeds.extra.conf` 管理
- **中文界面**：`CONFIG_LUCI_LANG_zh_Hans=y`，已启用包的中文翻译自动编入

完整清单在每次 Release 整合包内的 `packages-<机型>.txt` 里，可逐项核对；各机型的在线软件源地址为 `https://<owner>.github.io/<repo>/pkgs/<机型>/packages.adb`。

---

## 常见问题

**`::error::插件 'xxx' 在配置里不存在`**

三种可能：包名拼错；所在 feed 没装（检查 `feeds.conf.default`）；包在上游不存在（`upstream_ref` 太旧）。先跑 `check_only` 定位。

**`::error::插件 'xxx' 存在但被关闭了`**

依赖不满足，或与其它包冲突。多为第三方包对内核版本敏感（本仓库是 Linux 7.3）。

**构建一小时才失败在 `target/linux/install`**

多为镜像超出分区槽位。检查是否又把体积大的插件塞进了 initramfs 路径。

**Release 创建 403**

新仓库默认只读。Settings → Actions → General → Workflow permissions 改成 `Read and write permissions`。

**上游改了 feed，缓存里是旧包**

`dl` 缓存按「仓库 + ref + ISO 周」分 key，上游同一周内更新 feed 时旧包可能仍留在当周缓存里。遇到旧包时到 Actions → Caches 删除对应的 `zwrt-dl-*` 缓存即可（若 ccache 也疑似过期，删最新的 `zwrt-ccache-*`），下一次构建会自动重建。

**想用旧 fork 的产物**

旧 fork 的 Release 不会自动迁移，链接会失效。需要历史版本请提前下载留档。

---

## 致谢

- 源码与补丁：[fxfall/ZWRT](https://github.com/fxfall/ZWRT)
- 上游基线：[ImmortalWrt](https://github.com/immortalwrt/immortalwrt) / [OpenWrt](https://github.com/openwrt/openwrt)
- 在线更新插件：[luci-app-zwrt-update](https://github.com/cheneylaw/luci-app-zwrt-update)
- 主题：[luci-theme-lusion](https://github.com/cheneylaw/luci-theme-lusion)

各组件版权归原作者所有，遵循各自的许可证。

---

<sub>本仓库仅存放构建配置。固件按「原样」提供，不对任何设备损坏、数据丢失或法律风险负责。</sub>
