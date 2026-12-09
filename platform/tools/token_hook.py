"""Accumulate Claude Code transcript usage for the active exercise."""

import json
import sys

USAGE_FIELDS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_read": "cache_read_input_tokens",
    "cache_write": "cache_creation_input_tokens",
}


def collect_usage() -> None:
    import learning

    hook = json.load(sys.stdin)
    session = hook["session_id"]
    if not isinstance(session, str) or not session:
        raise ValueError("Invalid session ID")

    with learning.update(blocking=False) as state:
        active = state.get("active")
        if not active:
            return
        offsets = state.get("_token_offsets", {})
        offset = offsets.get(session, 0)
        added = dict.fromkeys(USAGE_FIELDS, 0)
        with open(hook["transcript_path"], "rb") as transcript:
            transcript.seek(offset)
            for line in transcript:
                entry = json.loads(line)
                if entry.get("type") != "assistant":
                    continue
                usage = entry.get("message", {}).get("usage")
                if usage is None:
                    continue
                for field, usage_field in USAGE_FIELDS.items():
                    count = usage.get(usage_field, 0)
                    if type(count) is not int or count < 0:
                        raise ValueError("Invalid token count")
                    added[field] += count
            new_offset = transcript.tell()
        if new_offset == offset:
            return

        module = state.setdefault("modules", {}).setdefault(active, {})
        counts = learning.token_counts(module)
        module["tokens"] = {field: counts[field] + added[field] for field in counts}
        offsets[session] = new_offset
        state["_token_offsets"] = offsets


def main() -> None:
    try:
        collect_usage()
    except Exception:
        # Tracking is optional and a Stop hook must always succeed quietly.
        pass


if __name__ == "__main__":
    main()
