from pathlib import Path

from sift_eval import TargetOutput, TrialContext, run_suite


async def target(task: dict, ctx: TrialContext) -> TargetOutput:
    ctx.trace.tool_call('c1', 'lookup_order', {'order': 'A1'}, turn=1)
    ctx.trace.tool_result('c1', 'lookup_order', {'ok': True}, turn=1)
    return TargetOutput(output='{"action": "refunded"}')

if __name__ == '__main__':
    summary = run_suite(Path(__file__).parent, target=target, n=1, grade='default')
    print(summary)
