"""In-process fixtures. No CLI, Web listener, real account or user storage."""

from pathlib import Path
from types import SimpleNamespace

from bot.benchmarks.artifacts import Artifact
from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.graders import grade
from bot.benchmarks.permissions import BenchmarkPermissions
from bot.benchmarks.records import TargetSnapshot
from bot.benchmarks.store import BenchmarkStore
from bot.models import BotProfile
from bot.web.auth_store import WebAuthStore
from bot.web.permission_store import BotPermissionStore

OWNER = "local-admin"
SUITE = "legacy-24@1.0"
TARGET = TargetSnapshot("codex", "a"*64, "b"*64, "official", requested_model="demo", requested_effort="high",
                        capabilities=("text", "native_image"))
BANK = QuestionBank()


def permissions(tmp: Path) -> BenchmarkPermissions:
    accounts = WebAuthStore(tmp / "accounts", tmp / "codes.json", tmp / "auth.json")
    bots = BotPermissionStore(tmp / "permissions")
    profiles = {"main": BotProfile(alias="main", working_dir=str(tmp))}
    manager = SimpleNamespace(get_profile=profiles.__getitem__, managed_profiles=profiles, main_profile=profiles["main"])
    return BenchmarkPermissions(accounts, bots, manager)


def one(store: BenchmarkStore, *, owner=OWNER, key="one", alias="main", **kwargs):
    run_id = store.create_run(owner, alias, SUITE, [TARGET], request_key=key, question_ids=["dials-0"], **kwargs)
    instance = store.get_run(owner, run_id)["instances"][0]
    return run_id, instance["id"]


def result(*, wrong=False):
    material = BANK.grading(BANK.question(SUITE, "dials-0"))
    return grade(material, "ANSWER: 0,0,0,0" if wrong else material.reference)


def completed(store: BenchmarkStore, *, wrong=False, **kwargs):
    run, instance = one(store, **kwargs)
    attempt = store.claim_attempt(OWNER, run, instance)
    store.finish_attempt(OWNER, attempt, result(wrong=wrong), artifacts=[Artifact("作品.svg", b"<svg/>")])
    artifact = store.get_instance(OWNER, instance)["artifacts"][0]
    return run, instance, artifact["id"]
