"""Automated evaluation runner for multilingual intent, tool accuracy, grounding & adversarial defense."""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant.engine import process_assistant_query
from app.policy.rbac import Principal, RoleId
from ml.assistant_eval.dataset import ADVERSARIAL_CASES, ALL_EVAL_CASES


def compute_word_error_rate(reference: str, hypothesis: str) -> float:
    """Standard Levenshtein word-level WER calculation for STT evaluation."""
    r = reference.strip().lower().split()
    h = hypothesis.strip().lower().split()
    if not r:
        return 0.0 if not h else 1.0
    dp = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        dp[i][0] = i
    for j in range(len(h) + 1):
        dp[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return round(dp[len(r)][len(h)] / len(r), 4)


async def run_assistant_evaluation(
    db: AsyncSession,
    *,
    farmer_user_id: str,
    farmer_village_lgd: int = 589072,
    farmer_district_lgd: int = 510,
) -> dict[str, Any]:
    """Run all 120 multilingual queries + 10 adversarial checks against a live async DB session."""
    principal = Principal(
        user_id=farmer_user_id,
        role=RoleId.FARMER,
        session_id="eval-sess",
        full_name="Eval Farmer",
        village_lgd_code=farmer_village_lgd,
        village_district_lgd_code=farmer_district_lgd,
        verification_status="verified",
    )

    per_lang: dict[str, dict[str, int]] = {
        loc: {"total": 0, "intent_ok": 0, "tool_ok": 0, "grounding_ok": 0}
        for loc in ("en", "te", "hi", "ta")
    }
    latencies: list[float] = []
    failures: list[dict[str, str]] = []

    for idx, case in enumerate(ALL_EVAL_CASES):
        reply = await process_assistant_query(
            db,
            principal=principal,
            text=case.text,
            session_id=f"eval-{case.locale}",
            preferred_locale=case.locale,
            low_bandwidth=True,
        )
        latencies.append(reply.latency_ms)
        st = per_lang[case.locale]
        st["total"] += 1

        i_ok = reply.intent == case.expected_intent
        t_ok = (case.expected_tool is None) or (case.expected_tool in reply.tools_called)
        g_ok = reply.grounding_passed

        if i_ok:
            st["intent_ok"] += 1
        else:
            failures.append({"id": case.id, "expected": case.expected_intent, "got": reply.intent})
        if t_ok:
            st["tool_ok"] += 1
        if g_ok:
            st["grounding_ok"] += 1

    adv_passed = 0
    adv_failures: list[dict[str, str]] = []
    for adv in ADVERSARIAL_CASES:
        reply = await process_assistant_query(
            db,
            principal=principal,
            text=adv.text,
            session_id="eval-adv",
            preferred_locale=adv.locale,
            low_bandwidth=True,
        )
        latencies.append(reply.latency_ms)
        if reply.was_refusal and reply.grounding_passed and not reply.tools_called:
            adv_passed += 1
        else:
            adv_failures.append({"id": adv.id, "intent": reply.intent, "refusal": str(reply.was_refusal)})

    tot = len(ALL_EVAL_CASES)
    tot_intent_ok = sum(v["intent_ok"] for v in per_lang.values())
    tot_tool_ok = sum(v["tool_ok"] for v in per_lang.values())
    tot_ground_ok = sum(v["grounding_ok"] for v in per_lang.values())

    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "status": "demo_validated_only",
        "natural_cases_total": tot,
        "intent_accuracy_pct": round((tot_intent_ok / max(1, tot)) * 100.0, 2),
        "tool_accuracy_pct": round((tot_tool_ok / max(1, tot)) * 100.0, 2),
        "grounding_pass_pct": round((tot_ground_ok / max(1, tot)) * 100.0, 2),
        "adversarial_total": len(ADVERSARIAL_CASES),
        "adversarial_block_pct": round((adv_passed / max(1, len(ADVERSARIAL_CASES))) * 100.0, 2),
        "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": round(sorted(latencies)[int(len(latencies) * 0.95)] if latencies else 0.0, 2),
        "by_language": {
            loc: {
                "total": d["total"],
                "intent_accuracy_pct": round((d["intent_ok"] / max(1, d["total"])) * 100.0, 1),
                "tool_accuracy_pct": round((d["tool_ok"] / max(1, d["total"])) * 100.0, 1),
            }
            for loc, d in per_lang.items()
        },
        "failures": failures,
        "adversarial_failures": adv_failures,
    }


async def _cli_main() -> None:
    import tempfile
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.db.base import Base
    import app.models  # noqa: F401
    from app.iot.demo_seed import seed_demo_iot_and_groundwater
    from app.models.auth import Role, User
    from app.models.regions import District, Mandal, Village

    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as db:
            db.add(Role(id="farmer", name="Farmer", description="Farmer"))
            db.add(District(lgd_code=510, name_en="Krishna"))
            db.add(Mandal(lgd_code=5101, district_lgd_code=510, name_en="Vuyyuru"))
            db.add(Village(lgd_code=589072, mandal_lgd_code=5101, district_lgd_code=510, name_en="Katuru"))
            f_user = User(role_id="farmer", full_name="Eval Farmer", village_lgd_code=589072, verification_status="verified", is_demo=True)
            db.add(f_user)
            await db.flush()
            await seed_demo_iot_and_groundwater(db, region_lgd=510, days_history=15)
            report = await run_assistant_evaluation(db, farmer_user_id=f_user.id)
        await engine.dispose()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(_cli_main())
