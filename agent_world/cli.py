from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agent_world.config.loader import DEFAULT_CONFIG_PATH, ConfigValidationError, load_project
from agent_world.llm.selection import LLMSelectionError, select_adapter
from agent_world.runtime.loop import RuntimeLoop


DEFAULT_STATE_PATH = Path("runtime_data/state/latest.json")


def emit(payload: Any) -> None:
    if isinstance(payload, str):
        print(payload)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-world")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate")
    validate.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))

    start = sub.add_parser("start")
    start.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    start.add_argument("--mock-llm", action="store_true")
    start.add_argument("--seed", type=int, default=42)

    tick = sub.add_parser("tick")
    tick.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    tick.add_argument("--minutes", type=int, default=15)

    render = sub.add_parser("render")
    render.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    render.add_argument("--actor", default="slave.main")

    observe = sub.add_parser("observe")
    observe.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    observe.add_argument("--actor", default="slave.main")

    move = sub.add_parser("move")
    move.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    move.add_argument("--actor", default="slave.main")
    move.add_argument("--to", required=True)

    take = sub.add_parser("take")
    take.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    take.add_argument("--actor", default="slave.main")
    take.add_argument("--item", required=True)

    use = sub.add_parser("use")
    use.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    use.add_argument("--actor", default="slave.main")
    use.add_argument("--object", required=True)

    talk = sub.add_parser("talk")
    talk.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    talk.add_argument("--actor", default="slave.main")
    talk.add_argument("--to", required=True)
    talk.add_argument("--message", required=True)

    run_days = sub.add_parser("run-days")
    run_days.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    run_days.add_argument("--days", type=int, required=True)
    run_days.add_argument("--mock-llm", action="store_true")
    run_days.add_argument("--seed", type=int, default=42)

    export = sub.add_parser("export-state")
    export.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    export.add_argument("--out", required=True)

    return parser


def runtime_for(args: argparse.Namespace) -> RuntimeLoop:
    llm = select_adapter(args.mock_llm) if hasattr(args, "mock_llm") else None
    return RuntimeLoop.load_or_create(
        getattr(args, "config", DEFAULT_CONFIG_PATH), args.state, getattr(args, "seed", 42), llm=llm
    )


def require_slave_actor(actor_id: str) -> None:
    if actor_id != "slave.main":
        raise ValueError(f"Unsupported actor for CLI command: {actor_id}. Supported actor: slave.main")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            project = load_project(args.config)
            emit(
                {
                    "ok": True,
                    "config": args.config,
                    "world_id": project.world["world_id"],
                    "npc_count": len(project.npc_roster["npcs"]),
                    "prompt_count": len(project.prompt_registry.get("prompts", {})),
                }
            )
            return 0

        if args.command == "start":
            runtime = RuntimeLoop(load_project(args.config), llm=select_adapter(args.mock_llm), seed=args.seed)
            runtime.save_latest(args.state)
            emit({"ok": True, "message": "world started", "summary": runtime.summary()})
            return 0

        runtime = runtime_for(args)
        if args.command == "tick":
            emit(runtime.tick(args.minutes))
        elif args.command == "render":
            require_slave_actor(args.actor)
            emit(runtime.world.render(runtime.slave_state, runtime.npcs, runtime.flags))
        elif args.command == "observe":
            require_slave_actor(args.actor)
            emit(runtime.observe())
        elif args.command == "move":
            require_slave_actor(args.actor)
            emit(runtime.move(args.to))
        elif args.command == "take":
            require_slave_actor(args.actor)
            emit(runtime.take(args.item))
        elif args.command == "use":
            require_slave_actor(args.actor)
            emit(runtime.use_object(args.object))
        elif args.command == "talk":
            require_slave_actor(args.actor)
            emit(runtime.talk(args.to, args.message))
        elif args.command == "run-days":
            emit(runtime.run_days(args.days))
        elif args.command == "export-state":
            emit({"ok": True, "out": args.out, "summary": runtime.export_state(args.out)["summary"]})
        else:
            parser.error("unknown command")
        runtime.save_latest(args.state)
        return 0
    except LLMSelectionError as exc:
        emit({"ok": False, "error": {"code": "LLM_CONFIG_ERROR", "message": str(exc), "retryable": False}})
        return 2
    except ConfigValidationError as exc:
        emit({"ok": False, "error": {"code": exc.code, "message": str(exc), "retryable": False}})
        return 2
    except Exception as exc:  # CLI boundary should return JSON, not traceback.
        emit({"ok": False, "error": {"code": "RUNTIME_ERROR", "message": str(exc), "retryable": False}})
        return 1


if __name__ == "__main__":
    sys.exit(main())
