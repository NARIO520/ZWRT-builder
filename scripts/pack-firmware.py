#!/usr/bin/env python3
"""Repackage OpenWrt build outputs into one self-contained .zip per device (+ Wi-Fi driver variant).

Each archive contains:
  - *-squashfs-sysupgrade.bin (if generated; e.g. omitted for zte_g7615 / zte_g7715v5)
  - *-initramfs.itb           (if generated)
  - sha256sums.txt            (SHA256 checksums for the firmware images inside the zip)
  - README.txt                (device metadata, maintainer disclaimer, flashing hints)
  - buildinfo/*               (config.buildinfo, feeds.buildinfo, version.buildinfo, profiles.json)

Binary images (.bin/.itb) are stored with ZIP_STORED (already compressed) for instant packing,
while text metadata uses ZIP_DEFLATED.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024.0 or unit == "GiB":
            return f"{int(size)} B" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"


def build_readme(
    dev: dict,
    slug: str,
    wifi_mode: str,
    zwrt_sha: str,
    zwrt_branch: str,
    kernel_ver: str,
    inner_files: list[str],
) -> str:
    name = dev.get("name", slug)
    tested = dev.get("tested_by_maintainer", False)
    note = dev.get("note", "")

    wifi_builtin = dev.get("wifi_builtin")
    if wifi_mode == "none" and wifi_builtin == "ath12k":
        wifi_desc = "高通 QCN9224 Wi-Fi 7 开源 ath12k 驱动 (kmod-ath12k + ath12k-firmware-qcn9274 + wpad-openssl，上游板型内置)"
    else:
        wifi_desc = {
            "mt76": "开源主线 mac80211 / mt76 驱动 (kmod-mt7915e + kmod-mt7916-firmware + wpad-openssl + zte-wlan-caldata)",
            "none": "无无线驱动",
        }.get(wifi_mode, wifi_mode)

    tested_line = (
        "已实测（维护者自持主力机型）"
        if tested
        else "未实测 — 维护者本人仅持有并实测过 ZTE ZXHN F7005MV3 (zte_f7005mv3)，无此真机！"
    )

    lines = [
        f"ZWRT Firmware Bundle: {name} ({slug})",
        "=" * 64,
        f"Target Profile : {slug}",
        f"Wi-Fi Driver   : {wifi_desc}",
        f"Upstream Branch: {zwrt_branch}",
        f"Upstream ZWRT  : https://github.com/fxfall/ZWRT/commit/{zwrt_sha}",
        f"Linux Kernel   : {kernel_ver}",
        f"Tested Status  : {tested_line}",
    ]
    if note:
        lines.append(f"Device Note    : {note}")

    lines.extend(
        [
            "",
            "Included Firmware Files:",
            *[f"  - {fn}" for fn in inner_files],
            "",
            "Usage Guide:",
            "  1. *-initramfs.itb",
            "     内存引导镜像（不写入闪存），用于首次 TTL/TFTP 引导进入临时系统备份原厂分区或救砖。",
            "  2. *-squashfs-sysupgrade.bin",
            "     正式持久化镜像，用于在内存版中首次 sysupgrade -n 刷入，或后续在 LuCI/SSH 日常升级。",
            "",
            "Documentation & Safety Redlines:",
            f"  https://github.com/fxfall/ZWRT/blob/{zwrt_branch}/docs/README.md",
            "",
            "Online Optional APK Repository (pre-configured in /etc/apk/repositories.d/zwrt-builder.list):",
            "  https://nattsu39.github.io/ZWRT-builder/",
            "  apk update && apk add <package-name>",
            "  (To refresh manually: wget -qO /etc/apk/repositories.d/zwrt-builder.list https://nattsu39.github.io/ZWRT-builder/zwrt-builder.list)",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zwrt-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--devices", required=True)
    ap.add_argument("--job-id", required=True)
    ap.add_argument("--profiles", required=True, help="Comma-separated profile slugs")
    ap.add_argument("--wifi", default="none", choices=("none", "mt76"))
    ap.add_argument("--zwrt-sha", required=True)
    ap.add_argument("--zwrt-branch", default="next")
    ap.add_argument("--kernel-ver", required=True)
    args = ap.parse_args()

    target_dir = Path(args.zwrt_dir) / "bin/targets/zte/zx279133"
    out_dir = Path(args.out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    reg = json.loads(Path(args.devices).read_text(encoding="utf-8"))
    by_slug = {d["slug"]: d for d in reg["devices"]}

    short_sha = args.zwrt_sha[:8]
    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    if not profiles:
        print("ERROR: Empty profiles list", file=sys.stderr)
        return 1

    buildinfo_files = [
        target_dir / name
        for name in ("config.buildinfo", "feeds.buildinfo", "version.buildinfo", "profiles.json")
        if (target_dir / name).is_file()
    ]

    zip_checksums: list[str] = []

    for slug in profiles:
        pat = re.compile(rf"-{re.escape(slug)}-(squashfs-sysupgrade\.bin|initramfs\.itb)$")
        matched = sorted(
            [p for p in target_dir.iterdir() if p.is_file() and pat.search(p.name)],
            key=lambda p: p.name,
        )
        if not matched:
            print(f"ERROR: No firmware images found in {target_dir} for profile '{slug}'", file=sys.stderr)
            for item in sorted(target_dir.iterdir()):
                print(f"  {item.name}", file=sys.stderr)
            return 1

        dev_meta = by_slug.get(slug, {"slug": slug, "name": slug})
        dev_wifi = args.wifi if dev_meta.get("wifi", False) else "none"
        suffix = f"-{dev_wifi}" if dev_wifi == "mt76" else ""
        zip_name = f"zwrt-{slug}{suffix}-{short_sha}.zip"
        zip_path = out_dir / zip_name

        inner_entries: list[tuple[Path, str]] = []
        inner_sums: list[str] = []
        for src in matched:
            inner_name = src.name
            if dev_wifi == "mt76":
                inner_name = inner_name.replace(f"{slug}-", f"{slug}-{dev_wifi}-", 1)
            inner_entries.append((src, inner_name))
            inner_sums.append(f"{sha256_file(src)}  {inner_name}")

        readme_txt = build_readme(
            dev=dev_meta,
            slug=slug,
            wifi_mode=dev_wifi,
            zwrt_sha=args.zwrt_sha,
            zwrt_branch=(args.zwrt_branch.strip() or "next"),
            kernel_ver=args.kernel_ver,
            inner_files=[name for _, name in inner_entries],
        )

        with zipfile.ZipFile(zip_path, mode="w") as zf:
            for src, inner_name in inner_entries:
                # Firmware blobs are already compressed; ZIP_STORED avoids wasted CPU & size inflation
                zf.write(src, arcname=inner_name, compress_type=zipfile.ZIP_STORED)
            zf.writestr("sha256sums.txt", "\n".join(inner_sums) + "\n", compress_type=zipfile.ZIP_DEFLATED)
            zf.writestr("README.txt", readme_txt, compress_type=zipfile.ZIP_DEFLATED)
            for bi in buildinfo_files:
                zf.write(bi, arcname=f"buildinfo/{bi.name}", compress_type=zipfile.ZIP_DEFLATED)

        zhash = sha256_file(zip_path)
        zip_checksums.append(f"{zhash}  {zip_name}")
        print(
            f"[OK] Packed {zip_name} ({human_size(zip_path.stat().st_size)}) "
            f"<- {', '.join(name for _, name in inner_entries)}"
        )

    # Optionally include ImageBuilder tarball if explicitly enabled
    for ib in sorted(target_dir.glob("*imagebuilder*.tar.*")):
        dst_name = f"{args.job_id}-{ib.name}" if args.wifi == "mt76" else ib.name
        dst_path = out_dir / dst_name
        shutil.copy2(ib, dst_path)
        zip_checksums.append(f"{sha256_file(dst_path)}  {dst_name}")
        print(f"[OK] Copied ImageBuilder {dst_name} ({human_size(dst_path.stat().st_size)})")

    (out_dir / f"{args.job_id}.sha256sums").write_text(
        "\n".join(sorted(zip_checksums, key=lambda l: l.split()[-1])) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
