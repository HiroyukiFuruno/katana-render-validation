import re


def workflow_job(workflow: str, job_name: str) -> str:
    jobs = workflow.split("jobs:\n", 1)[1]
    marker = f"  {job_name}:\n"
    start = jobs.index(marker)
    remainder = jobs[start + len(marker) :]
    next_job = re.search(r"^  [A-Za-z0-9_-]+:\s*$", remainder, re.MULTILINE)
    return remainder[: next_job.start()] if next_job else remainder


def workflow_steps(job: str) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    current: list[str] = []
    step_section = job.split("    steps:\n", 1)[1]
    for line in step_section.splitlines():
        if line.startswith("      - "):
            if current:
                steps.append(parse_step(current))
            current = [line]
        elif current and (line.startswith("        ") or not line):
            current.append(line)
        elif current:
            steps.append(parse_step(current))
            current = []
    if current:
        steps.append(parse_step(current))
    return steps


def parse_step(lines: list[str]) -> dict[str, str]:
    step: dict[str, str] = {}
    marker = re.match(r"\s*-\s+(name|uses):\s*(.*)$", lines[0])
    if marker:
        step[marker.group(1)] = marker.group(2).strip()
    for index, line in enumerate(lines):
        match = re.match(r"\s{8}(name|id|if|run|continue-on-error):\s*(.*)$", line)
        if match:
            key, value = match.group(1), match.group(2).strip()
            if key == "if" and value in {">-", ">"}:
                folded: list[str] = []
                for continuation in lines[index + 1 :]:
                    if not continuation.startswith("          "):
                        break
                    folded.append(continuation.strip())
                value = " ".join(folded)
            step[key] = value
    return step
