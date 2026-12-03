def section(lines: list[str], chinese: str, english: str, *, title: bool = False) -> None:
    if lines:
        lines.append("")
    lines.extend((f"{chinese}<br>", english, "===" if title else "---", ""))


def bullet(lines: list[str], chinese: str, english: str) -> None:
    lines.extend((f"- {chinese}<br>", f"  {english}"))
