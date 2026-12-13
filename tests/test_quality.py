from pathlib import Path
from statistics import median

from scout.analysis import markdown
from scout.jobs import matches
from scout.models import Brief


def test_role_precision():
    assert matches("Product Manager", "Senior Product Manager, AI")
    assert not matches("Product Manager", "Product Marketing Manager")
    assert matches("Bangalore", "Bengaluru, Karnataka")
    assert not matches("Java", "JavaScript Engineer")


def test_published_evidence():
    for name in ("clear", "ambiguous"):
        folder = Path(__file__).resolve().parents[1] / "samples" / name
        b = Brief.model_validate_json(
            (folder / "brief.json").read_text(encoding="utf8")
        )
        assert markdown(b) == (folder / "brief.md").read_text(encoding="utf8")
        ids = {j.id for j in b.evidence}
        assert len(ids) == len(b.evidence)
        for item in b.insights:
            assert len(set(item.evidence)) == item.count
            assert set(item.evidence) <= ids
        values = [j.annual for j in b.evidence if j.annual is not None]
        if values:
            assert f"{median(values):,.0f}" in b.insights[2].finding
        assert any("Which specific role?" in n for n in b.run_notes) == (
            name == "ambiguous"
        )
