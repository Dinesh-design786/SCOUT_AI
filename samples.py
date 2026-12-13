"""Recreate the two published examples against live sources."""

from pathlib import Path

from langgraph.types import Command

from scout.analysis import markdown
from scout.graph import Request, build, model_client


def save():
    graph = build(model_client())
    for name, role, city in [
        ("clear", "Product Manager", "San Francisco"),
        ("ambiguous", "Engineer", "California"),
    ]:
        config = {"configurable": {"thread_id": name}, "max_concurrency": 2}
        result = graph.invoke(
            {
                "request": Request(role=role, location=city),
                "notes": [f"Initial request: {role}, {city}"],
            },
            config,
        )
        if name == "ambiguous":
            print(result["__interrupt__"], flush=True)
            result = graph.invoke(
                Command(
                    resume={"role": "Security Engineer", "location": "San Francisco"}
                ),
                config,
            )
        b = result["brief"]
        path = Path("samples") / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "brief.json").write_text(b.model_dump_json(indent=2), encoding="utf8")
        (path / "brief.md").write_text(markdown(b), encoding="utf8")
        print(ascii(b.summary), flush=True)


if __name__ == "__main__":
    save()
