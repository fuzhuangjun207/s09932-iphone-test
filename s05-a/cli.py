#!/usr/bin/env python3
"""S05-A CLI: channels / plan / init-db / register / stats / pending.
Discovery metadata only; never downloads, contacts, pays, or trains."""
import argparse, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from discovery import (load_channels, generate_search_plan, plan_summary,
                       Registry, production_stats, evaluate_license)

def main(argv=None):
    ap = argparse.ArgumentParser(description="S05-A dialect discovery")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("channels")
    p = sub.add_parser("plan")
    p.add_argument("--levels", default="province")
    p.add_argument("--channels", default="")
    p.add_argument("--jiangxi-sample", action="store_true")
    p.add_argument("--combine-pairs", action="store_true")
    p.add_argument("--out", default="")
    p.add_argument("--summary-only", action="store_true")
    d = sub.add_parser("init-db"); d.add_argument("--db", required=True)
    d.add_argument("--save-plan", action="store_true")
    r = sub.add_parser("register"); r.add_argument("--db", required=True)
    r.add_argument("--url", required=True); r.add_argument("--channel", required=True)
    r.add_argument("--title", default="unknown")
    r.add_argument("--access-method", default="manual_public_page_registration")
    s = sub.add_parser("stats"); s.add_argument("--db", default="")
    sub.add_parser("pending").add_argument("--db", required=True)
    lic = sub.add_parser("license"); lic.add_argument("--name", required=True)
    lic.add_argument("--use", default="ai_training")
    args = ap.parse_args(argv)
    if args.cmd == "channels":
        print(json.dumps(load_channels(), ensure_ascii=False, indent=2))
    elif args.cmd == "plan":
        tasks = generate_search_plan(
            levels=tuple(args.levels.split(",")),
            channel_ids=args.channels.split(",") if args.channels else None,
            combine_pairs=args.combine_pairs,
            include_jiangxi_sample=args.jiangxi_sample)
        print(json.dumps(plan_summary(tasks), ensure_ascii=False, indent=2))
        if args.out and not args.summary_only:
            pathlib.Path(args.out).write_text(
                json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"wrote {len(tasks)} tasks to {args.out}")
    elif args.cmd == "init-db":
        reg = Registry(args.db)
        n = 0
        if args.save_plan:
            n = reg.save_search_plan(generate_search_plan(
                levels=("province",), include_jiangxi_sample=True))
        print(json.dumps({"db": args.db, "search_tasks_saved": n,
                          "stats": reg.stats()}, ensure_ascii=False, indent=2))
    elif args.cmd == "register":
        reg = Registry(args.db)
        print(json.dumps(reg.register_resource(
            url=args.url, channel_id=args.channel, title=args.title,
            access_method=args.access_method), ensure_ascii=False, indent=2))
    elif args.cmd == "stats":
        print(json.dumps(Registry(args.db).stats() if args.db
                         else production_stats(), ensure_ascii=False, indent=2))
    elif args.cmd == "pending":
        print(json.dumps(Registry(args.db).pending_reviews(),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "license":
        print(json.dumps(evaluate_license(args.name, args.use),
                         ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
