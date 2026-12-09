"""doctor：只读静态配置，不发起任何网络请求。"""

from __future__ import annotations

import json

from .config import Config


def doctor_payload(config: Config) -> dict:
    return {
        "ok": True,
        "config": str(config.path) if config.path else "built-in defaults",
        "config_hash": config.config_hash(),
        "sources": config.doctor_entries(),
    }


def render_doctor(payload: dict) -> str:
    rows = payload["sources"]
    widths = {
        "name": max([len("源")] + [len(row["name"]) for row in rows]),
        "kind": max([len("类型")] + [len(row["kind"]) for row in rows]),
        "status": max([len("状态")] + [len(row["status"]) for row in rows]),
        "availability": max([len("静态")] + [len(row["availability"]) for row in rows]),
    }
    lines = [
        f"cn-pulse doctor · config={payload['config']} · hash={payload['config_hash']}",
        "",
        f"{'源'.ljust(widths['name'])}  {'类型'.ljust(widths['kind'])}  "
        f"{'状态'.ljust(widths['status'])}  {'静态'.ljust(widths['availability'])}  "
        "需要 / 备注",
        f"{'-' * widths['name']}  {'-' * widths['kind']}  {'-' * widths['status']}  {'-' * widths['availability']}  ----------",
    ]
    for row in rows:
        detail = row.get("needs") or ""
        if row.get("note"):
            detail = (detail + " · " + row["note"]).strip(" ·")
        lines.append(
            f"{row['name'].ljust(widths['name'])}  {row['kind'].ljust(widths['kind'])}  "
            f"{row['status'].ljust(widths['status'])}  {row['availability'].ljust(widths['availability'])}  {detail}"
        )
    lines.extend([
        "",
        "说明：doctor 只做静态检查，不联网；`ok` 表示前置条件齐，不代表这次一定抓得到。",
        "      B站/GitHub 已实现；36氪因 4 个 feed 均返回 HTML 默认 disabled。",
    ])
    return "\n".join(lines)


def run_doctor(config: Config, as_json: bool = False) -> int:
    payload = doctor_payload(config)
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_doctor(payload))
    return 0
