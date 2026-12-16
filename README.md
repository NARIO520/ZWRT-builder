# ZWRT-builder

面向 [fxfall/ZWRT](https://github.com/fxfall/ZWRT) **`next` 分支**（ZWRT v4.0 / `ZFP V4.0`，ImmortalWrt 25.12 + Linux 7.3.9，中兴 ZX279133 / ZX279132 平台）的高速 GitHub Actions 云编译仓库，使用 `ubuntu-24.04` (x86_64) Runner，支持 **全部 17 款 ZWRT 机型**，涵盖 MT7916 Wi-Fi 6 机型的 **开源 `mt76` 驱动** 以及 QCN9224 Wi-Fi 7 机型的 **内置开源 `ath12k` 驱动** 构建（亦支持通过 `zwrt_ref` 手动指定 `master` 或任意提交 SHA）。

> [!IMPORTANT]
> **维护者实机持有声明（请务必阅读）**
> - 维护者本人**仅持有并实机测试过 `ZTE ZXHN F7005MV3` (`zte_f7005mv3`) 一款设备**。
> - 其余 16 款机型（含 SR1010 系列路由、其他无 Wi-Fi 光猫、7 款 MT7916 Wi-Fi 6 光猫的开源 `mt76` 固件，以及 G7715V5 Wi-Fi 7 光猫的内置 `ath12k` 固件）均严格按照上游 `fxfall/ZWRT` 的官方板型与驱动方案自动云编译产出，**维护者无对应真机、未经实机验证**。
> - 刷写非 `zte_f7005mv3` 固件前，请务必查阅上游 [`docs/README.md`](https://github.com/fxfall/ZWRT/blob/next/docs/README.md) 做好原厂闪存/校准分区备份并确认 TTL 救砖方式。

---

## 支持的全部 17 款 ZWRT 设备

| 分类 | Target Profile | 机型名称 | 无线驱动支持 | 维护者实测状态 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **无 Wi-Fi 光猫**<br>(`pon-nowifi`) | **`zte_f7005mv3`** | **ZTE ZXHN F7005MV3** | 无 | **已自持实测（默认目标）** | 16M `kernel` + 233M UBI |
| | `zte_f7005tv3` | ZTE ZXHN F7005TV3 *(电信)* | 无 | 无真机 / 未实测 | SecBoot 16M `kernel` + 216M UBI（保留 4M `parameter tags`） |
| | `star_sg350h` | STAR SG350H *(兼容 SG351 / SG350 v1.1)* | 无 | 无真机 / 未实测 | `zxboot` 32M FIT + 211M UBI |
| | `cmdc_hx5-9salite` | CMDC HX5-9saLite *(OEM F627 V6.0)* | 无 | 无真机 / 未实测 | `zxboot` 32M FIT（多 SOFT VID 节点）+ 211M UBI |
| | `skyworth_sk-d840n` | Skyworth SK-D840N *(移动)* | 无 | 无真机 / 未实测 | `zxboot` 32M FIT (`conf@133`) + 196M UBI |
| | `zte_f7015tv3` | ZTE ZXHN F7015TV3 | 无 | 无真机 / 未实测 | 16M `kernel` + 230M UBI |
| | `zte_f7015uv3b` | ZTE ZXHN F7015UV3b *(联通)* | 无 | 无真机 / 未实测 | 16M `kernel` + 216M UBI |
| **DSA 路由器**<br>(`routers`) | `zte_zxslc-sr1010` | ZTE ZXSLC SR1010 *(原厂双槽)* | 无 | 无真机 / 未实测 | RTL8372N DSA，保留原厂双槽 + 共享叠加层 |
| | `zte_zxslc-sr1010-max` | ZTE ZXSLC SR1010 Max *(单槽 UBI)* | 无 | 无真机 / 未实测 | RTL8372N DSA，16M `kernel` + 106M UBI |
| **Wi-Fi 6 / 7 光猫**<br>(`pon-wifi`) | `zte_g7615` | ZTE ZXHN G7615 *(ZX279132)* | 开源 `mt76` | 无真机 / 未实测 | Syzygy U-Boot 12M 64-bit FIT + 双 UBI 持久化，含 EasyMesh |
| | `zte_g7615av5` | ZTE ZXHN G7615AV5 *(FTTR 主网关)* | 开源 `mt76` | 无真机 / 未实测 | 上行 Combo PON，内置 FTTR 与 EasyMesh |
| | `skyworth_sk-d849n-cu` | Skyworth SK-D849N CU *(联通)* | 开源 `mt76` | 无真机 / 未实测 | 22M `kernel` + 224M UBI |
| | `zte_f7615uv3b` | ZTE ZXHN F7615UV3b *(联通 FTTR)* | 开源 `mt76` | 无真机 / 未实测 | 暂不含 FTTR mini-OLT |
| | `zte_g7615v2` | ZTE ZXHN G7615V2 *(联通 FTTR)* | 开源 `mt76` | 无真机 / 未实测 | 暂不含 FTTR mini-OLT |
| | `zte_f7615mv30` | ZTE ZXHN F7615MV30 *(移动 FTTH)* | 开源 `mt76` | 无真机 / 未实测 | `vid=83`，16M `kernel` + 217M UBI，无语音口 |
| | `zte_f7615mv3` | ZTE ZXHN F7615MV3 *(移动)* | 开源 `mt76` | 无真机 / 未实测 | `vid=29`，上游首阶段全闪存只读，仅产 `initramfs.itb` |
| | `zte_g7715v5` | ZTE ZXHN G7715V5 *(移动 FTTR Wi-Fi 7)* | 内置开源 `ath12k` | 无真机 / 未实测 | QCN9224 Wi-Fi 7，16M `kernel` + 217M UBI + 双 USB |

### 无线驱动与单文件二次打包说明

- **每个设备（或无线驱动变体）在 GitHub Release 中仅提供单个 `.zip` 整合包**：
  - 无 Wi-Fi 设备 & 内置单驱动 Wi-Fi 7 设备：`zwrt-<profile>-<short_sha>.zip`（如 `zwrt-zte_f7005mv3-9c7a7060.zip`、`zwrt-zte_g7715v5-9c7a7060.zip`）
  - MT7916 无线设备开源 `mt76`：`zwrt-<profile>-mt76-<short_sha>.zip`
  - 解压后包含：`*-squashfs-sysupgrade.bin`（`zte_f7615mv3` 除外）、`*-initramfs.itb`、`sha256sums.txt`、`README.txt` 与 `buildinfo/`。
- **MT7916 无线驱动**（`configs/wifi-mt76.config`）：上游已统一采用开源主线 `mac80211` / `mt76` 驱动（`kmod-mt7915e` + `kmod-mt7916-firmware` + `wpad-openssl` + `zte-wlan-caldata`），可通过 `wifi_driver` 参数选择 `mt76` 或 `none`。
- **QCN9224 Wi-Fi 7（`zte_g7715v5`）**：上游板型默认内置开源 `ath12k`（`kmod-ath12k` + `ath12k-firmware-qcn9274` + `wpad-openssl`），在统一 Per-Device Rootfs 流水线中按板型独立隔离编译，不受 `wifi_driver` 选项干扰。

---

## 高速与模块隔离架构

1. **预构建 Docker 编译环境（GHCR + `zstd` 分层压缩）**
   - `docker/Dockerfile` 基于 `ubuntu:24.04` 预装全部 OpenWrt / Linux 7.3 / ZWRT 编译依赖（并在镜像构建时做 `gcc`/`clang`/`dtc`/`perl`/`python3` 自检），由 `build-docker-env.yml` 推送至 `ghcr.io/nattsu39/zwrt-build-env:ubuntu24.04`。
   - Runner 先清理宿主机冗余 SDK 释放 ~35 GB 空间，再拉取预构建镜像（约 10–15 秒，省去每个并行 Job 1.5–2.5 分钟的 `apt` 安装与软件源抖动）；容器采用宿主机 `UID:GID` 与相同的 `/workdir/zwrt` 路径挂载，**与预编译工具链缓存 100% 兼容且无 root 权限问题**；若镜像尚未拉通则自动平滑回退到宿主机 `apt` 安装。
2. **单 Job Per-Device Rootfs 统一构建（全 17 机型严格隔离 + `vermagic` 100% 统一）**
   - `target=all` 通过 OpenWrt 原生 `CONFIG_TARGET_MULTI_PROFILE=y` + `CONFIG_TARGET_PER_DEVICE_ROOTFS=y` 在 **1 个统一 Job** 中仅编 1 次 Linux 7.3 内核与全量裁剪后 `kmod-*`，再按每款机型的 `DEVICE_PACKAGES` 生成各自独立隔离的 `squashfs-sysupgrade.bin` 与 `initramfs.itb`（路由器绝无 PON 驱动，无 Wi-Fi 光猫绝无 `mt76`/`ath12k`，`sr1010-max` 绝无双槽叠加层，`g7615av5` 的 `zte-fttrd` 也不再混入其他 Wi-Fi 6 机型；`zte_zxslc-sr1010` 双槽版在同 Job 末尾用轻量后置步重链其内嵌 `initramfs.itb`）。
   - 全部 17 款设备天然共享**完全一致的 `LINUX_VERMAGIC`**，全部兼容同一个 GitHub Pages 在线 APK/kmod 源。
3. **全量 `CONFIG_ALL_KMODS=y` + 智能硬件裁剪与编译加速**
   - 全局启用 `CONFIG_ALL_KMODS=y`、`CONFIG_REPRODUCIBLE_DEBUG_INFO=y`，关闭未入包的 `# CONFIG_KERNEL_DEBUG_INFO is not set`（运行时崩溃调用栈仍由 `CONFIG_KALLSYMS` + `CONFIG_FRAME_POINTER` 完整保留），配合 `4 GiB` 共享 `ccache`（`cache_scope=zx279133`）与 `make IGNORE_ERRORS=m`（防止 Linux 7.3 下冷门外置 `=m` 模块阻断构建）。
   - 通过 `scripts/prune-kmods.py` + `configs/kmod-exclusions.conf` 在 `make defconfig` 后自动裁掉光猫/路由不存在的硬件驱动（声卡、视频/V4L2、CAN、FireWire、IIO、WPAN、PCMCIA、PCIe 服务器网卡以及所有非板卡 PCIe/USB 无线驱动及其孤立大固件），完整保留全部文件系统、USB 存储/有线网卡/串口、网络协议栈/Netfilter/VPN/加密/容器模块与板卡内置 `mt7915e`/`ath12k` 驱动。
4. **工具链单次预构建 + 全局复用**
   - 所有 17 款机型共享同一份 `staging_dir/{host,toolchain-*}` 预编译工具链缓存（持久化在 `toolchain-cache` prerelease，~156 MB）。
   - `ensure-toolchain` 前置步骤保证仅在缓存未命中时构建并上传一次工具链。
5. **统一增量缓存**
   - 单一 `zx279133` 缓存作用域共享 `feeds/`、`dl/`（排除 `dl/go-mod-cache`）、`4 GiB` `ccache`（`zstd`）与 OpenWrt Go 缓存（`tmp/go-build` + `dl/go-mod-cache`），单机与全量构建无缝复用缓存，彻底避免多 Scope 互相挤爆 GitHub Actions 10 GB 缓存配额。
6. **精简固件 + GitHub Pages 门户与预置在线 APK 软件源**
   - `configs/optional-packages.config` 中的扩展包（含通过 `configs/external-packages.conf` 自定义引入的第三方仓库）以 `=m` 编译（不预装进固件）并部署至 **https://nattsu39.github.io/ZWRT-builder/**。
   - 同时在固件编译阶段通过 `scripts/gen-apk-repo-list.py` 自动将本项目软件源写入固件 `/etc/apk/repositories.d/zwrt-builder.list`（连同签名公钥 `/etc/apk/keys/public-key.pem`）。
   - Pages 首页同时集成：
     - **版本状态卡片**：展示当前编译的 `fxfall/ZWRT` 分支与 Commit SHA、远程 `fxfall/ZWRT@next` 最新 Commit SHA（实时检测是否落后）以及当前 `ZWRT-builder` 工作流 Commit SHA；
     - **最新固件下载列表**：自动汇总所有 GitHub Releases 中各机型（及无线 `mt76` / `ath12k` 变体）的最新 `sysupgrade.bin` / `initramfs.itb` 直链；
     - **可搜索包目录树**：按目录结构展开所有 `.apk` 与 `packages.adb`，支持关键词筛选、复制直链与**单包直接下载**（每个 Feed 子目录亦生成静态 `index.html` 防 404）。
   - 仅从标准无无线或兼容内核任务发布在线源（保证 `kmod-*` 与 `zte_f7005mv3` 的 Linux 7.3.x `vermagic` 完全匹配）。

---

## 目录结构

```text
.
├── .github/workflows/
│   ├── build-docker-env.yml # 预构建 Ubuntu 24.04 x86_64 Docker 编译环境（推送至 GHCR）
│   ├── build-firmware.yml   # 全机型 / 单机型主编译与发布流水线
│   ├── build-toolchain.yml  # 工具链缓存独立构建 / 每周巡检流水线
│   └── poll-upstream.yml    # 每小时轮询 fxfall/ZWRT@next 更新并在有新提交时自动触发编译
├── docker/
│   └── Dockerfile           # 预装全部 ZWRT 编译依赖的 Docker 环境定义
├── configs/
│   ├── devices.json             # 全部 17 款 ZWRT 设备元数据与分组注册表
│   ├── common.config            # 公共 CI 加速与全量 kmod 选项（ALL_KMODS/CCACHE/AUTOREMOVE/BPF_TOOLCHAIN_HOST）
│   ├── kmod-exclusions.conf     # CONFIG_ALL_KMODS 硬件无关驱动裁剪规则（保留文件系统/USB有线/网络/VPN/板卡无线）
│   ├── zte_f7005mv3.config      # 维护者主力机型 F7005MV3 独立种子配置
│   ├── wifi-mt76.config         # MT7916 开源 mt76 驱动配置片段（单机模式使用）
│   ├── external-packages.conf   # 外部第三方 OpenWrt 包仓库清单（注入 package/custom/，保持上游 feeds 锁定缓存）
│   └── optional-packages.config # 在线 APK 源可选包清单（全部 =m）
└── scripts/
    ├── plan-matrix.py            # 解析 target/wifi_driver 并生成统一 Per-Device Rootfs 构建计划
    ├── gen-config.sh             # 按单机/多机 Per-Device Rootfs 与无线驱动动态拼装有效 .config
    ├── prune-kmods.py            # defconfig 后按规则安全裁剪无关 =m kmod 及孤立大固件包
    ├── sync-external-packages.sh # 解析并锁定外部包仓库 SHA、提取有效 OpenWrt 包至 package/custom/
    ├── collect-artifacts.sh      # 调用 pack-firmware.py 打包单设备 .zip 并输出汇总校验
    ├── pack-firmware.py          # 将单设备（或单无线驱动）的 bin/itb/buildinfo 二次打包为单个 .zip
    ├── free-disk.sh              # 清理 Runner 冗余 SDK 释放 ~35 GB 磁盘
    ├── prepare-build-env.sh      # 释放磁盘并拉取 GHCR Docker 编译镜像（失败自动回退 setup-host.sh）
    ├── run-in-env.sh             # 以宿主机 UID:GID 在 Docker 容器（或回退宿主机）内执行编译命令
    ├── setup-host.sh             # 宿主机 apt 依赖安装（Docker 不可用时的兜底方案）
    ├── compute-keys.sh           # 计算确定性缓存 Key
    ├── toolchain-cache.sh        # 工具链打包、解压与 stamp 时间戳同步
    ├── stage-apk-repo.sh         # 汇总 .apk 与 packages.adb 并调用 Pages 站点生成器
    ├── gen-apk-repo-list.py      # 编译时按有效配置生成并注入 /etc/apk/repositories.d/zwrt-builder.list
    └── build-pages-site.py       # 生成 Pages 首页（最新固件、编译/远程 SHA、可搜索包目录树与子目录页）
```

---

## 设备端使用预置的在线 APK 软件源

扩展包默认不预装进固件镜像（保持体积精简），但**编译时已将本项目软件源 `/etc/apk/repositories.d/zwrt-builder.list` 与签名公钥 `/etc/apk/keys/public-key.pem` 预置到固件中**。刷机后在设备 SSH 或 LuCI 软件包页面直接更新即可按需安装 `configs/optional-packages.config` 中的软件包：

```sh
apk update

# 示例：按需安装 Prism 或 Lumen 插件
apk add luci-app-prism
apk add luci-app-lumen
```

如需手动重置或覆盖软件源列表，可执行：

```sh
wget -qO /etc/apk/repositories.d/zwrt-builder.list https://nattsu39.github.io/ZWRT-builder/zwrt-builder.list
apk update
```

---

## 使用方式（`gh` CLI）

> [!NOTE]
> **自动轮询上游更新**：`poll-upstream.yml` 每小时（`:17` 分）自动检测 `fxfall/ZWRT@next` 是否有新提交；若检测到新提交且当前无进行中的构建，会自动按精确 Commit SHA 触发 `build-firmware.yml`（默认 `target=all`、`wifi_driver=mt76`），并通过 Actions Cache 去重与 Release 校验避免重复或失败死循环。如需修改自动编译目标或上游分支，可在 GitHub 仓库 `Settings -> Secrets and variables -> Actions -> Variables` 中设置 `AUTO_BUILD_TARGET`、`AUTO_BUILD_WIFI_DRIVER` 与 `AUTO_BUILD_ZWRT_BRANCH`。

```bash
# 1. 默认：编译维护者自持主力机型 F7005MV3 并更新在线 APK 软件源
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder

# 2. 一键统一编译全部 17 款 ZWRT 机型（MT7916 无线机型产出开源 mt76，G7715V5 产出内置 ath12k）
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder \
  -f target=all \
  -f wifi_driver=mt76

# 3. 单独编译某款无线机型（可选 mt76 / none）
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder \
  -f target=zte_g7615av5 \
  -f wifi_driver=mt76 \
  -f publish_apk_repo=false

# 4. 仅批量编译无线光猫（7 款 MT7916 开源 mt76 + G7715V5 内置 ath12k）
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder \
  -f target=pon-wifi \
  -f wifi_driver=mt76 \
  -f publish_apk_repo=false

# 5. 手动指定上游旧版 master 分支或特定提交 SHA 编译
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder \
  -f target=zte_f7005mv3 \
  -f zwrt_ref=master

# 6. 在 dev 分支测试触发
gh workflow run build-firmware.yml -R Nattsu39/ZWRT-builder --ref dev -f target=zte_f7005mv3

# 查看构建历史与已发布固件
gh run list -R Nattsu39/ZWRT-builder
gh release list -R Nattsu39/ZWRT-builder
```

## 本地复用预构建 Docker 编译环境

```bash
# 拉取预构建镜像并在本地 ZWRT 源码目录中启动交互式编译环境
docker pull ghcr.io/nattsu39/zwrt-build-env:ubuntu24.04
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  -v /etc/passwd:/etc/passwd:ro \
  -v /etc/group:/etc/group:ro \
  -v "$PWD:/workdir/zwrt" \
  -w /workdir/zwrt \
  ghcr.io/nattsu39/zwrt-build-env:ubuntu24.04 bash
```
