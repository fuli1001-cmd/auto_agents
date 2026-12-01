"""One read-only rule for selecting existing work or starting a new root."""

from .types import ControlError

NEW_SESSION_COMMANDS = {"fix", "collab", "provider-resolve", "provider-research"}


def selected_work(store, args):
    selectors = [getattr(args, name, None) for name in ("session", "workflow", "run")]
    selectors = [value for value in selectors if value]
    if selectors:
        if not store.path.exists():
            raise ControlError("unknown_work", "Unknown work item: " + selectors[0])
        selected = [store.work(value) for value in selectors]
        if len({work["id"] for work in selected}) != 1:
            raise ControlError("selection", "Selectors identify different work items")
        work = selected[0]
        if args.command in NEW_SESSION_COMMANDS or args.command == "run":
            mode = args.command.replace("-", "_")
            if work["mode"] != ("provider_resolve" if mode == "provider_research" else mode):
                raise ControlError("selection", "Requested mode differs from retained work item")
        return work
    if args.command in NEW_SESSION_COMMANDS or not store.path.exists():
        return None
    roots = [
        work
        for work in store.works()
        if not work["parent"] and work["status"] not in {"COMPLETED", "CANCELLED"}
    ]
    if args.command == "run":
        roots = [
            work
            for work in roots
            if work["mode"] == "run"
            and not store.contract(work["contract"]).inputs.get("release_only")
            and not store.contract(work["contract"]).inputs.get("variant_only")
        ]
    if len(roots) == 1:
        return roots[0]
    if len(roots) > 1 and args.command in {
        "run",
        "resume",
        "approve",
        "reject",
        "answer",
        "cancel",
    }:
        raise ControlError("selection", "Choose --session or --workflow explicitly")
    return None
