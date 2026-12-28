"""Shared validation for the Copilot factory's trusted operator configuration."""

import json
import os
import re
from pathlib import Path

STAGES = {"intake", "spec-writer", "builder", "approver"}
REVIEWERS = {"code", "security", "ux", "ui"}
NOMINATED_ROLES = STAGES | {"reviewer-code"}
WORKER_FIELDS = ("models", "routing", "surface_reviewers")
MODEL_FIELDS = (*WORKER_FIELDS, "nominated_models", "single_issue_model")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")


def check_model_id(model):
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model) or model.lower() == "auto":
        raise ValueError("an explicit Copilot model identifier is required")
    if model.lower() in {"fable", "opus", "sonnet", "haiku"}:
        raise ValueError("a Claude alias is not a Copilot model identifier")


def check_nominated_models(models):
    if not isinstance(models, dict) or set(models) != NOMINATED_ROLES:
        raise ValueError("nominated_models must define every nominated role")
    for model in models.values():
        check_model_id(model)
    return models


def nominated_policy(config):
    if "nominated_models" in config:
        roles = check_nominated_models(config["nominated_models"])
    else:
        model = config.get("single_issue_model")
        check_model_id(model)
        roles = dict.fromkeys(sorted(NOMINATED_ROLES), model)
    return {"version": 1, "roles": dict(roles)}


def check_nominated_policy(policy):
    if (not isinstance(policy, dict) or set(policy) != {"version", "roles"}
            or type(policy["version"]) is not int or policy["version"] != 1):
        raise ValueError("the nominated model policy is missing or unsupported")
    check_nominated_models(policy["roles"])
    return policy


def check_worker_models(config):
    models = config.get("models", {})
    if not isinstance(models, dict) or set(models) != STAGES:
        raise ValueError("models must define intake, spec-writer, builder and approver")
    routing = config.get("routing", {})
    if not isinstance(routing, dict) or set(routing) != {"low", "medium", "high"}:
        raise ValueError("routing must define low, medium and high")
    surfaces = config.get("surface_reviewers", {})
    if not isinstance(surfaces, dict) or set(surfaces) != {"ui", "security"}:
        raise ValueError("surface_reviewers must define ui and security")
    for table in [*routing.values(), *surfaces.values()]:
        if not isinstance(table, dict) or not table or set(table) - REVIEWERS:
            raise ValueError("reviewer tables must contain supported reviewer names")
    if any("code" not in table for table in routing.values()):
        raise ValueError("every risk must route a code reviewer")
    if not {"ux", "ui"} <= set(surfaces["ui"]) or "security" not in surfaces["security"]:
        raise ValueError("ui needs ux/ui reviewers; security needs a security reviewer")
    for model in [*models.values(), *(m for t in (*routing.values(), *surfaces.values()) for m in t.values())]:
        check_model_id(model)


def worker_policy(config, nominated):
    if nominated:
        return nominated_policy(config)
    return {"version": 1, "models": dict(config["models"]),
            **{key: {name: dict(table) for name, table in config[key].items()}
               for key in ("routing", "surface_reviewers")}}


def job_policy(job):
    policy = job.get("model_policy")
    if not isinstance(policy, dict) or type(policy.get("version")) is not int or policy["version"] != 1:
        raise ValueError("job has no trustworthy pinned model policy; inspect before resuming")
    if job.get("pipeline") == "nominated":
        return check_nominated_policy(policy)
    if set(policy) != {"version", *WORKER_FIELDS}:
        raise ValueError("job has an invalid pinned worker policy")
    check_worker_models(policy)
    return policy


def routed_agents(job):
    policy = job_policy(job)
    intake = job.get("intake") or {}
    risk, surfaces = intake.get("risk"), intake.get("surfaces")
    if risk not in ("low", "medium", "high") or not isinstance(surfaces, list):
        raise ValueError("intake must specify a supported risk and surfaces")
    for surface in surfaces:
        if surface not in ("ui", "security"):
            raise ValueError(f"surface {surface!r} isn't in the pinned worker policy")
    if job.get("pipeline") == "nominated":
        roles = policy["roles"]
        return {"stages": {role: roles[role] for role in roles if role in STAGES},
                "reviewers": {"code": roles["reviewer-code"]}}
    reviewers = dict(policy["routing"][risk])
    for surface in surfaces:
        reviewers.update(policy["surface_reviewers"][surface])
    return {"stages": dict(policy["models"]), "reviewers": reviewers}


def check_environment():
    # Only pass tool lookup, locale and scratch settings, not arbitrary ambient variables.
    return {name: os.environ[name] for name in ("PATH", "LANG", "LC_ALL", "TMPDIR")
            if name in os.environ}


def validate_config(config):
    if not isinstance(config, dict):
        raise ValueError("configuration must be an object")
    for key in ("concurrency", "max_rounds"):
        if type(config.get(key)) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if type(config.get("auto_merge")) is not bool:
        raise ValueError("auto_merge must be explicitly true or false")
    if config.get("single_issue_model") is not None:
        check_model_id(config["single_issue_model"])
    if "nominated_models" in config:
        check_nominated_models(config["nominated_models"])
    check = config.get("single_issue_check")
    if check is not None and (not isinstance(check, dict) or set(check) != {"name", "app_id"}
                              or not isinstance(check["name"], str) or not check["name"].strip()
                              or type(check["app_id"]) is not int or check["app_id"] < 1):
        raise ValueError("single_issue_check requires a nonempty name and positive app_id")
    if config.get("merge_method") not in {"merge", "squash", "rebase"}:
        raise ValueError("merge_method must be merge, squash or rebase")
    if not isinstance(config.get("base_branch"), str) or not config["base_branch"].strip():
        raise ValueError("base_branch must be nonempty")
    check_worker_models(config)
    labels = config.get("labels", {})
    if (not isinstance(labels, dict) or set(labels) != {"queue", "needs_info", "needs_human"}
            or any(not isinstance(v, str) or not v.strip() for v in labels.values())
            or len(set(labels.values())) != 3):
        raise ValueError("labels must define three distinct, nonempty queue/needs_info/needs_human names")
    paths = config.get("protected_paths")
    if not isinstance(paths, list) or not paths or any(not isinstance(p, str) or not p for p in paths):
        raise ValueError("protected_paths must be a nonempty list of patterns")
    ports = config.get("ports", {})
    if (not isinstance(ports, dict)
            or any(type(ports.get(k)) is not int or ports[k] < 1 for k in ("base", "step"))):
        raise ValueError("ports must have positive integer base and step")
    return config


def load_config(factory):
    return validate_config(json.loads((Path(factory) / "config.json").read_text()))


def non_model_config(config):
    return {key: value for key, value in config.items() if key not in MODEL_FIELDS}


def pinned_check_config(raw, policy=None):
    if policy is None:
        return raw
    return {"model_policy": policy, "config": non_model_config(validate_config(json.loads(raw)))}
