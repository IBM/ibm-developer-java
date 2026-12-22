#!/usr/bin/env bash
set -euo pipefail

args=(--mode ask --format json --accept-license --trust --max-cost 0.50 --max-turns 3
      --disable-mcp --disable-subagents --disable-tool-groups 'read,edit,execute,browser,mcp,skill,todo,subagent,mode')

case "${1:-}" in
    check)
        # Inspect the CLI without a prompt, credentials or a model request.
        help=$(bob run --help)
        for flag in "${args[@]}" --team-id; do
            [[ $flag == --* ]] || continue
            if ! grep -Eq -- "(^|[[:space:]])$flag([[:space:]]|$)" <<< "$help"; then
                echo "Bob Shell does not support $flag" >&2
                exit 1
            fi
        done
        ;;
    repair)
        : "${BOB_API_KEY:?Missing BOB_API_KEY in renovate-bob}"
        cd "$(mktemp -d)"
        if [[ -n ${BOB_TEAM_ID:-} ]]; then args+=(--team-id "$BOB_TEAM_ID"); fi
        bob run "${args[@]}" < "$RUNNER_TEMP/prompt.txt" > "$RUNNER_TEMP/result.json" 2> bob.stderr
        ;;
    *) echo "Use check or repair" >&2; exit 2 ;;
esac
