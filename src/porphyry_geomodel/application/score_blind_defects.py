"""Score the validator against a blind defect manifest: recall per defect type, false positives.

A defect is *detected* when at least one issue points at its locus (the sample or batch keys it
touched, or the hole it sits in). An issue that points at no injected defect is a *false positive*:
the blind dataset is a defect-free dataset plus the injected defects, so everything else is noise.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from porphyry_geomodel.domain.validation import ValidationIssue


@dataclass(frozen=True)
class InjectedDefect:
    """Where one defect was injected: by ``key`` (sample or batch ids) or by ``hole``."""

    defect_type: str
    scope: str  # "key": an issue whose key is in ``keys``; "hole": an issue on ``hole_id``
    hole_id: str | None
    keys: tuple[str, ...]
    detail: str = ""  # what exactly was done, for the reader of the manifest; not used in scoring

    def matches(self, issue: ValidationIssue) -> bool:
        """True when the issue points at this defect."""
        if self.scope == "hole":
            # surrounding whitespace is ignored: a hole id with a trailing space is a defect of
            # that hole, and the rows it leaves behind raise issues on the clean id
            return issue.hole_id.strip() == self.hole_id
        return issue.key in self.keys

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form (the manifest)."""
        return {
            "defect_type": self.defect_type,
            "scope": self.scope,
            "hole_id": self.hole_id,
            "keys": list(self.keys),
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "InjectedDefect":
        """Read one manifest entry."""
        return cls(
            str(data["defect_type"]),
            str(data["scope"]),
            None if data["hole_id"] is None else str(data["hole_id"]),
            tuple(str(k) for k in data["keys"]),
            str(data.get("detail", "")),
        )


@dataclass(frozen=True)
class TypeScore:
    """Detection of one defect type."""

    defect_type: str
    injected: int
    detected: int
    detected_by: dict[str, int]  # rule (defect type of the issue) -> defects it flagged

    @property
    def recall(self) -> float:
        """Share of the injected defects that were detected."""
        return self.detected / self.injected if self.injected else float("nan")


@dataclass(frozen=True)
class BlindScore:
    """Recall per type, overall recall and the false positives."""

    by_type: tuple[TypeScore, ...]
    n_issues: int
    false_positives: tuple[ValidationIssue, ...]

    @property
    def n_injected(self) -> int:
        """All injected defects."""
        return sum(t.injected for t in self.by_type)

    @property
    def n_detected(self) -> int:
        """All detected defects."""
        return sum(t.detected for t in self.by_type)

    @property
    def recall(self) -> float:
        """Overall recall."""
        return self.n_detected / self.n_injected if self.n_injected else float("nan")

    @property
    def false_positives_by_rule(self) -> dict[str, int]:
        """False-positive issues per rule (defect type of the issue)."""
        return dict(sorted(Counter(i.defect_type.value for i in self.false_positives).items()))

    def to_markdown(self, descriptions: Mapping[str, str]) -> str:
        """The recall table and the false-positive line."""
        lines = [
            "| Defect type | What was injected | Injected | Detected | Recall |",
            "|---|---|---:|---:|---:|",
        ]
        for t in self.by_type:
            lines.append(
                f"| {t.defect_type} | {descriptions.get(t.defect_type, '')} | {t.injected} | "
                f"{t.detected} | {t.recall * 100:.0f} % |"
            )
        lines.append(
            f"| **all** | | {self.n_injected} | {self.n_detected} | {self.recall * 100:.0f} % |"
        )
        lines += [
            "",
            f"Issues raised: {self.n_issues}; false positives (issues on no injected defect): "
            f"{len(self.false_positives)}"
            + (f" ({self.false_positives_by_rule})" if self.false_positives else "")
            + ".",
        ]
        return "\n".join(lines) + "\n"


def score(defects: Sequence[InjectedDefect], issues: Sequence[ValidationIssue]) -> BlindScore:
    """Match issues to injected defects."""
    types: dict[str, list[InjectedDefect]] = {}
    for d in defects:
        types.setdefault(d.defect_type, []).append(d)
    by_type: list[TypeScore] = []
    for name, members in types.items():
        by: Counter[str] = Counter()
        hit = 0
        for d in members:
            rules = {i.defect_type.value for i in issues if d.matches(i)}
            if rules:
                hit += 1
                by.update(rules)
        by_type.append(TypeScore(name, len(members), hit, dict(sorted(by.items()))))
    stray = tuple(i for i in issues if not any(d.matches(i) for d in defects))
    return BlindScore(tuple(by_type), len(issues), stray)
