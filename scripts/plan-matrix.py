#!/usr/bin/env python3
"""Plan the GitHub Actions build matrix for ZWRT-builder.

Supports:
  - Single device slug (e.g. zte_f7005mv3, zte_g7615av5, zte_zxslc-sr1010, ...)
  - Hardware-isolated batch groups: pon-nowifi, pon-wifi, routers
  - Full build across all ZWRT devices: all

MT7916 Wi-Fi 6 devices use open-source `mt76` (or `none` if omitted).
Built-in Wi-Fi 7 devices (e.g. `zte_g7715v5` with `ath12k`) and non-Wi-Fi devices always use `wifi=none`
(so neither MT7916 driver fragment is appended).
"""

import argparse
import json
import os
import sys
from pathlib import Path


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

    wifi_modes = [wifi_driver]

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
        cache_scope: str,
        apk_repo: bool = False,
    ) -> None:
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
            }
        )

    if target == "all":
        add_job(
            job_id="pon-nowifi",
            label=f"PON ONUs without Wi-Fi ({len(pon_nowifi)} boards, incl. F7005MV3)",
            mode="multi",
            profiles=pon_nowifi,
            wifi="none",
            cache_scope="pon-nowifi",
            apk_repo=want_apk,
        )
        for rslug in router_dualslot + router_ubi:
            add_job(
                job_id=rslug,
                label=f"Router {by_slug[rslug]['name']} [untested]",
                mode="single",
                profiles=[rslug],
                wifi="none",
                cache_scope=rslug,
                apk_repo=False,
            )
        for wm in wifi_modes:
            tag = "mt76 开源" if wm == "mt76" else "no-wifi"
            add_job(
                job_id=f"pon-wifi-{wm}",
                label=f"PON ONUs with Wi-Fi 6 - {tag} ({len(pon_wifi)} boards) [untested]",
                mode="multi",
                profiles=pon_wifi,
                wifi=wm,
                cache_scope=f"pon-wifi-{wm}",
                apk_repo=False,
            )
        for wslug in pon_wifi_ath12k:
            dev = by_slug[wslug]
            builtin = dev.get("wifi_builtin", "ath12k")
            add_job(
                job_id=wslug,
                label=f"{dev['name']} ({builtin} 内置) [untested]",
                mode="single",
                profiles=[wslug],
                wifi="none",
                cache_scope=wslug,
                apk_repo=False,
            )
    elif target == "pon-nowifi":
        add_job(
            job_id="pon-nowifi",
            label=f"PON ONUs without Wi-Fi ({len(pon_nowifi)} boards, incl. F7005MV3)",
            mode="multi",
            profiles=pon_nowifi,
            wifi="none",
            cache_scope="pon-nowifi",
            apk_repo=want_apk,
        )
    elif target == "routers":
        for idx, rslug in enumerate(router_dualslot + router_ubi):
            add_job(
                job_id=rslug,
                label=f"Router {by_slug[rslug]['name']} [untested]",
                mode="single",
                profiles=[rslug],
                wifi="none",
                cache_scope=rslug,
                apk_repo=(want_apk and idx == 0),
            )
    elif target == "pon-wifi":
        apk_assigned = False
        for wm in wifi_modes:
            can_apk = want_apk and not apk_assigned
            if can_apk:
                apk_assigned = True
            tag = "mt76 开源" if wm == "mt76" else "no-wifi"
            add_job(
                job_id=f"pon-wifi-{wm}",
                label=f"PON ONUs with Wi-Fi 6 - {tag} ({len(pon_wifi)} boards) [untested]",
                mode="multi",
                profiles=pon_wifi,
                wifi=wm,
                cache_scope=f"pon-wifi-{wm}",
                apk_repo=can_apk,
            )
        for wslug in pon_wifi_ath12k:
            dev = by_slug[wslug]
            builtin = dev.get("wifi_builtin", "ath12k")
            add_job(
                job_id=wslug,
                label=f"{dev['name']} ({builtin} 内置) [untested]",
                mode="single",
                profiles=[wslug],
                wifi="none",
                cache_scope=wslug,
                apk_repo=False,
            )
    elif target in by_slug:
        dev = by_slug[target]
        if dev["wifi"]:
            apk_assigned = False
            for wm in wifi_modes:
                can_apk = want_apk and not apk_assigned
                if can_apk:
                    apk_assigned = True
                tag = "mt76 开源" if wm == "mt76" else "no-wifi"
                jid = f"{target}-{wm}" if wm != "none" else target
                add_job(
                    job_id=jid,
                    label=f"{dev['name']} ({tag}) [untested]",
                    mode="single",
                    profiles=[target],
                    wifi=wm,
                    cache_scope=jid,
                    apk_repo=can_apk,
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
                cache_scope=target,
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
        print(f"  - {j['id']:24s} | mode={j['mode']:6s} | wifi={j['wifi']:6s} | apk_repo={str(j['apk_repo']):5s} | profiles={j['profiles']}")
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
