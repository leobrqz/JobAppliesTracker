"""Command-line entry point for reproducible AI evaluation experiments."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from typing import Any, Callable

from app.ai.evals import prompts
from app.ai.evals.fixtures import CaseSpec, build_case_specs
from app.ai.evals.models import EvalInput, EvalOutput, Expected
from app.ai.evals.tasks import copy_baseline_task, live_task, offline_task


def _evaluators(kind: str) -> list:
    try:
        from app.ai.evals.evaluators import (
            AchievementRetention,
            FactRetention,
            NaturalWriting,
            Privacy,
            QualityProxy,
            ScopePermissions,
            SkillRelevance,
            ToolArguments,
            ToolRouting,
        )
    except ImportError:
        raise RuntimeError("Install evaluation tools with: python -m pip install -e '.[dev]'") from None
    shared = [Privacy(), ScopePermissions()]
    if kind == "routing":
        return [*shared, ToolRouting(), ToolArguments()]
    return [
        *shared,
        SkillRelevance(),
        NaturalWriting(),
        FactRetention(),
        AchievementRetention(),
        QualityProxy(),
    ]


def _dataset(label: str, specs: list[CaseSpec]):
    try:
        from pydantic_evals import Case, Dataset
    except ImportError:
        raise RuntimeError(
            "Install evaluation tools with: python -m pip install -e '.[dev]'"
        ) from None
    cases = [
        Case[EvalInput, EvalOutput, Expected](
            name=spec.name,
            inputs=spec.inputs,
            metadata=spec.expected,
            evaluators=_evaluators(spec.expected.kind),
        )
        for spec in specs
    ]
    return Dataset[EvalInput, EvalOutput, Expected](name=label, cases=cases)


def _report_summary(label: str, report, metadata: dict[str, Any]) -> dict[str, Any]:
    scores: dict[str, list[float]] = {}
    outputs = []
    case_failures = 0
    assertion_failures = 0
    for case in report.cases:
        outputs.append(case.output)
        case_failures += len(case.evaluator_failures)
        results = {**case.scores, **case.assertions}
        for name, result in results.items():
            value = getattr(result, "value", None)
            if isinstance(value, bool):
                scores.setdefault(name, []).append(float(value))
                assertion_failures += int(not value)
            elif isinstance(value, (int, float)):
                scores.setdefault(name, []).append(float(value))
    latencies = [output.latency_ms for output in outputs if output and output.latency_ms is not None]
    latency_source = "provider"
    if not latencies:
        latencies = [case.task_duration * 1000 for case in report.cases if case.task_duration is not None]
        latency_source = "evaluation task"
    usages = [output.usage for output in outputs if output and output.usage]
    costs = [output.cost_usd for output in outputs if output and output.cost_usd is not None]
    return {
        "name": label,
        "metadata": metadata,
        "cases": len(report.cases),
        "task_failures": len(report.failures),
        "evaluator_failures": case_failures,
        "assertion_failures": assertion_failures,
        "scores": {
            name: {"mean": round(statistics.fmean(values), 4), "n": len(values)}
            for name, values in sorted(scores.items())
        },
        "latency_ms": {
            "mean": round(statistics.fmean(latencies), 2),
            "median": round(statistics.median(latencies), 2),
            "n": len(latencies),
            "source": latency_source,
        } if latencies else None,
        "tokens": {
            "input": sum(usage.input_tokens for usage in usages),
            "output": sum(usage.output_tokens for usage in usages),
            "n": len(usages),
        } if usages else None,
        "cost_usd": round(sum(costs), 8) if costs else None,
    }


def _print_summary(summary: dict[str, Any]) -> None:
    print(f"\n{summary['name']} — {summary['cases']} cases")
    print(
        f"  task failures: {summary['task_failures']}; evaluator failures: {summary['evaluator_failures']}; "
        f"failed assertions: {summary['assertion_failures']}"
    )
    for name, score in summary["scores"].items():
        print(f"  {name}: {score['mean']:.1%} (n={score['n']})")
    latency = summary["latency_ms"]
    if latency:
        print(
            f"  {latency['source']} latency: mean {latency['mean']:.0f} ms, "
            f"median {latency['median']:.0f} ms (n={latency['n']})"
        )
    tokens = summary["tokens"]
    if tokens:
        print(f"  tokens: {tokens['input']:,} in / {tokens['output']:,} out (n={tokens['n']})")
    if summary["cost_usd"] is not None:
        print(f"  provider-reported cost: ${summary['cost_usd']:.8f}")
    prompt_ids = summary["metadata"].get("prompt_ids")
    if prompt_ids:
        for language, versions in prompt_ids.items():
            print(f"  {language} prompt hashes: {versions['resume']} / {versions['routing']}")


def _run(
    label: str,
    specs: list[CaseSpec],
    task: Callable[[EvalInput], Any],
    *,
    progress: bool,
    metadata: dict[str, Any],
    max_concurrency: int,
) -> dict[str, Any]:
    dataset = _dataset(label, specs)
    report = dataset.evaluate_sync(
        task,
        name=label,
        metadata=metadata,
        progress=progress,
        max_concurrency=max_concurrency,
        task_timeout=150 if metadata.get("live") else 30,
    )
    return _report_summary(label, report, metadata)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ai.evals",
        description="Compare safe offline baselines and opt-in live model runs on fictional PT/EN fixtures.",
    )
    parser.add_argument("--live", action="store_true", help="Also send the fictional fixtures to a provider.")
    parser.add_argument("--provider", choices=("openai", "anthropic"), default="openai")
    parser.add_argument("--model", help="Configured provider model override.")
    parser.add_argument("--effort", help="Provider-supported reasoning effort.")
    parser.add_argument("--resume-prompt", choices=prompts.variants("resume"), default="v1")
    parser.add_argument("--routing-prompt", choices=prompts.variants("routing"), default="v1")
    parser.add_argument("--compare-prompts", action="store_true", help="Compare matching v1 and v2 prompt pairs (live only).")
    parser.add_argument("--case", action="append", dest="cases", help="Run one fixture by name; may be repeated.")
    parser.add_argument("--list-prompts", action="store_true", help="List prompt versions and content hashes.")
    parser.add_argument("--json", action="store_true", help="Print aggregate metrics as JSON.")
    parser.add_argument("--quiet", action="store_true", help="Disable Pydantic Evals progress output.")
    return parser


def _prompt_metadata(resume_variant: str, routing_variant: str, language: str) -> dict[str, str]:
    return {
        "resume": prompts.prompt_id("resume", resume_variant, language),
        "routing": prompts.prompt_id("routing", routing_variant, language),
    }


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.list_prompts:
        print(json.dumps(prompts.describe(), indent=2, sort_keys=True))
        return 0
    if args.compare_prompts and not args.live:
        print("--compare-prompts requires --live.", file=sys.stderr)
        return 2

    specs = build_case_specs()
    if args.cases:
        by_name = {case.name: case for case in specs}
        unknown = [name for name in args.cases if name not in by_name]
        if unknown:
            print(f"Unknown case: {unknown[0]}", file=sys.stderr)
            return 2
        specs = [by_name[name] for name in args.cases]
    if not specs:
        print("No evaluation cases selected.", file=sys.stderr)
        return 2

    summaries = []
    progress = not args.quiet and not args.json
    offline_runs = [
        ("offline-copy-baseline", copy_baseline_task),
        ("offline-production-tailor", offline_task),
    ]
    for label, task in offline_runs:
        summaries.append(
            _run(label, specs, task, progress=progress, metadata={"strategy": label}, max_concurrency=4)
        )

    if args.live:
        from app.ai.evals import live

        if not live.available(args.provider):
            print(
                f"Configure a valid {args.provider.upper()}_API_KEY in backend/.env before using --live.",
                file=sys.stderr,
            )
            return 2
        variants = [("v1", "v1"), ("v2", "v2")] if args.compare_prompts else [
            (args.resume_prompt, args.routing_prompt)
        ]
        for resume_variant, routing_variant in variants:
            label = f"live-{args.provider}-{resume_variant}-{routing_variant}"
            task = live_task(
                args.provider,
                args.model,
                args.effort,
                resume_variant,
                routing_variant,
            )
            prompt_ids = {
                language: _prompt_metadata(resume_variant, routing_variant, language)
                for language in ("pt", "en")
            }
            summaries.append(
                _run(
                    label,
                    specs,
                    task,
                    progress=progress,
                    metadata={
                        "live": True,
                        "provider": args.provider,
                        "model": args.model,
                        "resume_prompt": resume_variant,
                        "routing_prompt": routing_variant,
                        "prompt_ids": prompt_ids,
                    },
                    max_concurrency=1,
                )
            )

    if args.json:
        print(json.dumps({"runs": summaries}, indent=2, sort_keys=True))
    else:
        for summary in summaries:
            _print_summary(summary)
    failed = any(
        summary["task_failures"] or summary["evaluator_failures"] or summary["assertion_failures"]
        for summary in summaries
    )
    return 1 if failed else 0
