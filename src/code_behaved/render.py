"""Plain-text renderings shared by the CLI and the MCP server (agents read
compact text better than nested JSON)."""

from __future__ import annotations


def where(node: dict) -> str:
    return f"{node['file']}:{node['line']}" if node.get("file") else ""


def edge_label(edge: dict) -> str:
    parts = [edge["resolution"]]
    if edge["calls"]:
        n = edge["tests"]
        tests = f" in {n} test{'s' if n > 1 else ''}" if n else ""
        parts.append(f"×{edge['calls']}{tests}")
        if edge["p"] is not None:
            parts.append(f"p={edge['p']:.2f}")
    return "[" + " ".join(parts) + "]"


def tree(root: dict, arrow: str) -> str:
    lines = [f"{root['id']}  {where(root)}"]

    def children(node: dict, indent: str) -> None:
        for child in node.get("children", []):
            seen = "  (expanded above)" if child.get("repeated") else ""
            lines.append(
                f"{indent}  {arrow} {child['id']}  {edge_label(child['edge'])}  "
                f"{where(child)}{seen}".rstrip()
            )
            children(child, indent + "    ")
        if node.get("truncated"):
            lines.append(f"{indent}    ... {node['truncated']} more")

    children(root, "")
    return "\n".join(lines)


def tests(nid: str, found: list[dict]) -> str:
    lines = [f"{nid} is reached by {len(found)} test{'s' if len(found) != 1 else ''}"]
    for t in found:
        failed = "  FAILED" if t["outcome"] == "failed" else ""
        lines.append(f"  ×{t['calls']:<5} {t['test']}{failed}")
    return "\n".join(lines)


def suspects(result: dict) -> str:
    if result.get("error"):
        return result["error"]
    failing, passed = result["failing"], result["passed"]
    if not failing:
        return f"No test failed ({len(passed)} passed): nothing to localize."
    suite = result.get("suite_traced", 0)
    contrast = (
        f"contrasted with {suite} passing tests of the traced suite"
        if suite
        else "no traced suite to contrast with (run `code-behaved trace`): weaker ranking"
    )
    lines = [f"{len(failing)} failing test(s), {contrast}.", "Most suspect first:"]
    for i, s in enumerate(result["suspects"], start=1):
        why = [f"ran in {s['failing']}/{len(failing)} failing, {s['passing']} passing tests"]
        if s["traceback"] is not None:
            why.append("raised the exception" if s["traceback"] == 0 else "on the traceback")
        if s["text"] >= 0.5:
            why.append("matches the description")
        lines.append(f"{i:>3}. {s['id']}  {s['file']}:{s['line']}  [{'; '.join(why)}]")
    return "\n".join(lines)
