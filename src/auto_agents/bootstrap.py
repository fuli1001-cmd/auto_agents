"""Launch the installed business controller."""

import sys


def print_failure(message, *, diagnostics=None):
    from .diagnostic_redaction import sanitize

    summary = " ".join(sanitize(str(message)).split())
    if len(summary) > 400:
        summary = summary[:397] + "…"
    print("执行已停止：" + summary, file=sys.stderr)
    if diagnostics:
        print("详细诊断：" + str(diagnostics), file=sys.stderr)


def main(argv=None):
    from .control.cli import main as dispatch

    try:
        return dispatch(argv)
    except KeyboardInterrupt:
        print_failure(
            "Interrupted; retained operations must be reconciled before retry"
        )
        return 130
    except (OSError, RuntimeError, ValueError, TypeError) as error:
        print_failure(error)
        return 3
