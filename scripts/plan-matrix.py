#!/usr/bin/env python3
"""Plan the GitHub Actions build matrix for ZWRT-builder.

With CONFIG_ALL_KMODS=y + CONFIG_TARGET_PER_DEVICE_ROOTFS=y, all 17 ZWRT ZX279133/ZX279132
boards share one unified kernel/vermagic and compile in a single build job with strict
per-device rootfs package isolation:
  - Single device slug (e.g. zte_f7005mv3, zte_g7615av5, zte_zxslc-sr1010, ...)
  - Batch groups: pon-nowifi, pon-wifi, routers
  - Full build across all ZWRT devices: all

All targets share `cache_scope="zx279133"` so single-device and full builds reuse the same
warm 4 GiB ccache and dl/ cache and emit an identical LINUX_VERMAGIC.
"""

import argparse
import json
import os
import sys
from pathlib import Path

SR1010_DUALSLOT_SLUG = "zte_zxslc-sr1010"


def parse_bool(val: str) -> bool:
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--devices", required=True, help="Path to configs/devices.json")
    ap.add_argument("--target", required=True, help="Device slug, group, or 'all'")
    ap.add_argument("--wifi-driver", default="mt76", choices=("mt76", "none"))
    ap.add_argument("--publish-apk-repo", default="true")
    ap.add_argument("--build-ib", default="false")
    args = ap.parse_args()

    reg = json.loads(Path(args.devices).read_text(encoding="utf-8"))
    devices = reg["devices"]
    by_slug = {d["slug"]: d for d in devices}

    want_apk = parse_bool(args.publish_apk_repo)
    build_ib = parse_bool(args.build_ib)
    wifi_driver = args.wifi_driver
    target = args.target.strip()

    all_slugs = [d["slug"] for d in devices]
    pon_nowifi = [d["slug"] for d in devices if d["group"] == "pon-nowifi"]
    pon_wifi = [d["slug"] for d in devices if d["group"] == "pon-wifi"]
    pon_wifi_ath12k = [d["slug"] for d in devices if d["group"] == "pon-wifi-ath12k"]
    router_dualslot = [d["slug"] for d in devices if d["group"] == "router-dualslot"]
    router_ubi = [d["slug"] for d in devices if d["group"] == "router-ubi"]

    jobs = []

    def add_job(
        job_id: str,
        label: str,
        mode: str,
        profiles: list[str],
        wifi: str,
        cache_scope: str = "zx279133",
        apk_repo: bool = False,
    ) -> None:
        # Upstream zte_zxslc-sr1010 uses embedded initramfs (no `with-initrd` in FIT recipe).
        # In multi-profile SEPARATE_INITRAMFS builds, rebuild sr1010's initramfs.itb in a quick
        # post-step inside the same job after all packages and the APK repo are staged.
        sr1010_embedded = mode == "multi" and SR1010_DUALSLOT_SLUG in profiles
        jobs.append(
            {
                "id": job_id,
                "label": label,
                "mode": mode,
                "profiles": ",".join(profiles),
                "wifi": wifi,
                "cache_scope": cache_scope,
                "apk_repo": apk_repo,
                "build_ib": build_ib,
                "sr1010_embedded_initramfs": sr1010_embedded,
            }
        )

    if target == "all":
        tag = "mt76 开源" if wifi_driver == "mt76" else "no-wifi"
        add_job(
            job_id="all",
            label=f"All {len(all_slugs)} ZWRT Devices (Per-Device Rootfs, Wi-Fi 6: {tag})",
            mode="multi",
            profiles=all_slugs,
            wifi=wifi_driver,
            apk_repo=want_apk,
        )
    elif target == "pon-nowifi":
        add_job(
            job_id="pon-nowifi",
            label=f"PON ONUs without Wi-Fi ({len(pon_nowifi)} boards, incl. F7005MV3)",
            mode="multi",
            profiles=pon_nowifi,
            wifi="none",
            apk_repo=want_apk,
        )
    elif target == "routers":
        routers = router_dualslot + router_ubi
        add_job(
            job_id="routers",
            label=f"ZTE SR1010 DSA Routers ({len(routers)} boards, Per-Device Rootfs) [untested]",
            mode="multi",
            profiles=routers,
            wifi="none",
            apk_repo=want_apk,
        )
    elif target == "pon-wifi":
        wifi_boards = pon_wifi + pon_wifi_ath12k
        tag = "mt76 开源" if wifi_driver == "mt76" else "no-wifi"
        add_job(
            job_id="pon-wifi",
            label=f"PON ONUs with Wi-Fi 6/7 ({len(wifi_boards)} boards, MT7916: {tag}) [untested]",
            mode="multi",
            profiles=wifi_boards,
            wifi=wifi_driver,
            apk_repo=want_apk,
        )
    elif target in by_slug:
        dev = by_slug[target]
        if dev["wifi"]:
            tag = "mt76 开源" if wifi_driver == "mt76" else "no-wifi"
            jid = f"{target}-{wifi_driver}" if wifi_driver != "none" else target
            add_job(
                job_id=jid,
                label=f"{dev['name']} ({tag}) [untested]",
                mode="single",
                profiles=[target],
                wifi=wifi_driver,
                apk_repo=want_apk,
            )
        else:
            tested_tag = "" if dev["tested_by_maintainer"] else " [untested]"
            builtin = dev.get("wifi_builtin")
            builtin_tag = f" ({builtin} 内置)" if builtin else ""
            add_job(
                job_id=target,
                label=f"{dev['name']}{builtin_tag}{tested_tag}",
                mode="single",
                profiles=[target],
                wifi="none",
                apk_repo=want_apk,
            )
    else:
        valid = ["all", "pon-nowifi", "pon-wifi", "routers"] + sorted(by_slug.keys())
        print(f"ERROR: Unknown target '{target}'. Valid targets: {', '.join(valid)}", file=sys.stderr)
        return 1

    deploy_pages = any(j["apk_repo"] for j in jobs)
    multi_job = len(jobs) > 1
    matrix_json = json.dumps({"include": jobs}, ensure_ascii=False)

    print(f"Target:       {target}")
    print(f"Wi-Fi driver: {wifi_driver}")
    print(f"Jobs ({len(jobs)}):")
    for j in jobs:
        print(
            f"  - {j['id']:24s} | mode={j['mode']:6s} | wifi={j['wifi']:6s} | "
            f"apk_repo={str(j['apk_repo']):5s} | sr1010_initrd={str(j['sr1010_embedded_initramfs']):5s} | "
            f"profiles={j['profiles']}"
        )
    print(f"Deploy Pages: {deploy_pages}")

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"matrix={matrix_json}\n")
            fh.write(f"deploy_pages={'true' if deploy_pages else 'false'}\n")
            fh.write(f"multi_job={'true' if multi_job else 'false'}\n")
            fh.write(f"job_count={len(jobs)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
