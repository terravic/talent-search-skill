#!/usr/bin/env python3
"""
Talent Search & Executive Intelligence Engine
=============================================
A CLI and Python module for talent intelligence, search strategy generation,
candidate data modeling, and executive report formatting.

Supports export to Markdown tables, JSON, and CSV for QBRs and executive reviews.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:
    from ._common import (
        configure_utf8_stdio,
        is_missing_field,
        is_table_line,
        is_valid_http_url,
        non_empty_str,
        parse_markdown_link,
        positive_int,
        split_markdown_row,
    )
except ImportError:
    from _common import (
        configure_utf8_stdio,
        is_missing_field,
        is_table_line,
        is_valid_http_url,
        non_empty_str,
        parse_markdown_link,
        positive_int,
        split_markdown_row,
    )


def _quote_term(term: str) -> str:
    """Strip embedded quotes and collapse whitespace before quoting a search term."""
    cleaned = re.sub(r"\s+", " ", term.replace('"', "")).strip()
    return f'"{cleaned}"' if cleaned else ""


@dataclass
class CandidateProfile:
    """Represents a verified executive candidate profile."""
    index: int
    name: str
    position: str
    company: str
    background: str
    expertise: str
    source_url: str
    source_title: str = "Public Profile / Company Bio"

    def clean_text(self, text: str) -> str:
        """Remove newlines and idempotently escape pipe characters for Markdown tables."""
        normalized = re.sub(r"\s+", " ", text).strip()
        return re.sub(r"(?<!\\)\|", r"\|", normalized)

    def to_markdown_row(self) -> str:
        """Render the candidate profile as a valid Markdown table row."""
        c_name = self.clean_text(self.name)
        c_pos = self.clean_text(self.position)
        c_comp = self.clean_text(self.company)
        c_bg = self.clean_text(self.background)
        c_exp = self.clean_text(self.expertise)
        c_url = self.source_url.strip()
        c_src_title = self.clean_text(self.source_title) or "Source Link"
        link_md = f"[{c_src_title}]({c_url})" if c_url else "N/A"

        return f"| {self.index} | {c_name} | {c_pos} | {c_comp} | {c_bg} | {c_exp} | {link_md} |"

    def to_dict(self) -> Dict[str, Any]:
        """Convert candidate profile to a structured dictionary."""
        return {
            "index": self.index,
            "full_name": self.name.strip(),
            "current_position": self.position.strip(),
            "current_company": self.company.strip(),
            "relevant_background": self.background.strip(),
            "key_expertise_achievements": self.expertise.strip(),
            "source_url": self.source_url.strip(),
            "source_title": self.source_title.strip(),
        }

    def validate(self) -> List[str]:
        """Validate candidate profile against minimum requirements."""
        errors: List[str] = []
        if not isinstance(self.index, int) or isinstance(self.index, bool) or self.index < 1:
            errors.append("Index must be a positive integer (>= 1).")
        if is_missing_field(self.name):
            errors.append("Full Name is required and cannot be empty.")
        if is_missing_field(self.position):
            errors.append("Current Position is required.")
        if is_missing_field(self.company):
            errors.append("Current Company is required.")
        if not self.background or not self.background.strip():
            errors.append("Relevant Background is required and cannot be empty.")
        if not self.expertise or not self.expertise.strip():
            errors.append("Key Expertise is required and cannot be empty.")
        if not is_valid_http_url(self.source_url):
            errors.append(
                f"Invalid or missing Source URL: '{self.source_url}'. "
                "Must be a valid http:// or https:// URL."
            )
        return errors


@dataclass
class SearchStrategy:
    """Encapsulates targeted search queries for a specific talent search mission."""
    role: str
    industry: str
    location: str = ""
    keywords: List[str] = field(default_factory=list)
    queries: List[str] = field(default_factory=list)

    @classmethod
    def generate(
        cls,
        role: str,
        industry: str,
        location: str = "",
        keywords: Optional[List[str]] = None,
    ) -> SearchStrategy:
        """Generate multi-angle targeted boolean and dorking queries for talent search."""
        role_q = _quote_term(role)
        industry_q = _quote_term(industry)
        if not role_q:
            raise ValueError("role must be a non-empty string.")
        if not industry_q:
            raise ValueError("industry must be a non-empty string.")

        loc_str = _quote_term(location)
        cleaned_kws = [
            re.sub(r"\s+", " ", k.replace('"', "")).strip()
            for k in (keywords or [])
        ]
        cleaned_kws = [k for k in cleaned_kws if k]
        kw_str = " ".join(f'"{k}"' for k in cleaned_kws)

        queries = [
            # 1. Leadership and Executive Bios
            f'{role_q} {industry_q} {loc_str} ("leadership team" OR "executive leadership" OR "board of directors" OR "management team") {kw_str}',
            # 2. Executive Appointments & Press Releases
            f'(site:businesswire.com OR site:prnewswire.com) {role_q} {industry_q} {loc_str} (appointed OR named OR joins) {kw_str}',
            # 3. Industry Conferences, Keynotes & Panels
            f'{role_q} {industry_q} {loc_str} (speaker OR keynote OR panelist OR moderator) (2024 OR 2025 OR 2026) {kw_str}',
            # 4. Public LinkedIn Profiles
            f'site:linkedin.com/in {role_q} {industry_q} {loc_str} {kw_str}',
            # 5. Regulatory & SEC Filings (Public Enterprises)
            f'{industry_q} ("DEF 14A" OR "Form 10-K") "executive officer" {role_q} {loc_str} {kw_str}',
            # 6. Industry Awards & Recognition
            f'{role_q} {industry_q} {loc_str} ("top 50" OR "top 100" OR "leader of the year" OR "executive award" OR "innovator") {kw_str}',
        ]

        cleaned_queries = [" ".join(q.split()) for q in queries]
        return cls(
            role=role.strip(),
            industry=industry.strip(),
            location=location.strip(),
            keywords=cleaned_kws,
            queries=cleaned_queries,
        )


TABLE_HEADER = (
    "| # | Full Name | Current Position | Current Company | Relevant Background & Prior Experience | Key Expertise & Notable Achievements | Public Source URL |\n"
    "|---|---|---|---|---|---|---|"
)


def render_markdown_table(candidates: List[CandidateProfile]) -> str:
    """Render a list of candidates into a compliant Markdown table."""
    rows = [TABLE_HEADER]
    for c in candidates:
        rows.append(c.to_markdown_row())
    return "\n".join(rows)


def render_json(candidates: List[CandidateProfile], indent: int = 2) -> str:
    """Render candidates list to formatted JSON."""
    data = [c.to_dict() for c in candidates]
    return json.dumps(data, indent=indent)


def render_csv(candidates: List[CandidateProfile]) -> str:
    """Render candidates list to CSV string."""
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "index",
            "full_name",
            "current_position",
            "current_company",
            "relevant_background",
            "key_expertise_achievements",
            "source_url",
            "source_title",
        ],
    )
    writer.writeheader()
    for c in candidates:
        writer.writerow(c.to_dict())
    return output.getvalue()


def parse_markdown_table(markdown_text: str) -> List[CandidateProfile]:
    """Parse a standard Talent Search Markdown table back into CandidateProfile objects."""
    lines = [
        line.strip()
        for line in markdown_text.lstrip("\ufeff").strip().splitlines()
        if line.strip()
    ]
    candidates: List[CandidateProfile] = []

    table_lines = [line for line in lines if is_table_line(line)]
    if len(table_lines) < 3:
        return candidates  # Needs header, delimiter, and at least 1 row

    for line in table_lines[2:]:
        parts = split_markdown_row(line)
        if len(parts) != 7:
            continue

        digits = re.sub(r"\D", "", parts[0])
        idx = int(digits) if digits else len(candidates) + 1

        name, position, company, background, expertise, raw_source = parts[1:]

        title, url, _ = parse_markdown_link(raw_source)
        if url is not None:
            source_url = url
            source_title = title or "Public Source"
        else:
            source_url = raw_source
            source_title = "Source"

        candidates.append(
            CandidateProfile(
                index=idx,
                name=name,
                position=position,
                company=company,
                background=background,
                expertise=expertise,
                source_url=source_url,
                source_title=source_title,
            )
        )

    return candidates


def get_curated_sample_profiles(role_type: str = "cio") -> List[CandidateProfile]:
    """Return synthetic sample profiles for demonstration and testing."""
    if "actuary" in role_type.lower():
        return [
            CandidateProfile(
                index=1,
                name="Sarah Jenkins, FSA, MAAA",
                position="Chief Actuary & SVP Health Analytics",
                company="Meridian Health Plan",
                background="20+ years in actuarial leadership; previously VP Actuarial Pricing at Northstar Managed Care. MS in Actuarial Science from State University.",
                expertise="Value-based care risk modeling, GLM predictive pricing, ML-driven medical cost trend forecasting, and CMS Stars rating optimization.",
                source_url="https://example.com/meridian-health/leadership",
                source_title="Meridian Health Leadership",
            ),
            CandidateProfile(
                index=2,
                name="David M. Miller, FSA, FCAS",
                position="Chief Actuary & Chief Risk Officer",
                company="Crestview Health Plans",
                background="Former Chief Actuary at Heartland Health Plans; prior actuarial consulting director at Beacon Actuarial Advisory. BS in Mathematics from Midwest Technical University.",
                expertise="Medicaid managed care risk adjustment, enterprise risk management (ERM), IFRS 17 adoption, and pharmacy benefit analytics.",
                source_url="https://example.com/crestview-health/leadership",
                source_title="Crestview Health Leadership",
            ),
            CandidateProfile(
                index=3,
                name="Elena Rostova, FSA, CERA",
                position="Executive Director & Chief Actuary, Commercial Markets",
                company="Pacific Shield Health",
                background="16 years at Pacific Shield and Harbor Benefit Plans leading underwriting and pricing teams. Fellow of Society of Actuaries (FSA) and Chartered Enterprise Risk Analyst (CERA).",
                expertise="Commercial group pricing algorithms, stop-loss underwriting automation, employer digital health ROI modeling.",
                source_url="https://example.com/pacific-shield/leadership",
                source_title="Pacific Shield Leadership",
            ),
            CandidateProfile(
                index=4,
                name="Marcus Thorne, FSA, MAAA",
                position="VP & Chief Actuary, Medicare Advantage",
                company="SummitCare Insurance",
                background="18 years in healthcare actuarial leadership; former Director of Actuarial Services at Coastal Health Alliance.",
                expertise="Medicare Advantage Bid Pricing Tool (BPT) submission, hierarchical condition categories (HCC) risk adjustment, dual-eligible SNP analytics.",
                source_url="https://example.com/summitcare/leadership",
                source_title="SummitCare Executive Leadership",
            ),
            CandidateProfile(
                index=5,
                name="Priya Patel, FSA, MAAA",
                position="Chief Actuary & Head of Underwriting",
                company="Lumina Digital Health Plan",
                background="Pioneer in tech-enabled health plan pricing; previously Principal Actuary at Sterling Risk Consulting. BS in Statistics from Metro University.",
                expertise="Real-time claims predictive modeling, individual ACA exchange risk pool analytics, automated underwriting engines, and insurtech scalability.",
                source_url="https://example.com/lumina-health/about",
                source_title="Lumina Health Team",
            ),
        ]

    # Default synthetic Healthcare CIO profiles (consistent with README.md)
    return [
        CandidateProfile(
            index=1,
            name="Jane Doe, MD, MS, MBA",
            position="Chief Digital & Information Officer (CDIO)",
            company="Apex Health System",
            background="Former VP of Clinical Informatics at Metro Health; 20+ years in healthcare IT leadership. MD from State Medical University, MS Healthcare Informatics.",
            expertise="Enterprise cloud EHR modernization (Epic on Azure), clinical generative AI copilots, pediatric digital health transformation, and HITRUST cybersecurity.",
            source_url="https://example.com/leadership/jane-doe",
            source_title="Apex Health Leadership",
        ),
        CandidateProfile(
            index=2,
            name="Alex Morgan, MS",
            position="EVP, Chief Transformation & Digital Officer",
            company="Horizon Healthcare",
            background="Former Chief Digital Officer at Enterprise Logistics Corp; MS in Computer Science. Recognized healthcare digital innovation leader.",
            expertise="AI-powered patient triage systems, conversational AI in patient engagement, enterprise virtual care networks, and digital medicine ecosystem scaling.",
            source_url="https://example.com/about-us/leadership",
            source_title="Horizon Executive Team",
        ),
        CandidateProfile(
            index=3,
            name="Jordan Taylor",
            position="Executive Vice President & Chief Information Officer",
            company="Summit Health Network",
            background="25-year technology veteran; led multi-region cloud migrations across large healthcare enterprise workloads. BS in Business Information Systems.",
            expertise="Multi-hospital EHR consolidation, large-scale healthcare cloud deployment, clinical ambient voice documentation rollout, and IT cost optimization.",
            source_url="https://example.com/leadership",
            source_title="Summit Health Leadership",
        ),
        CandidateProfile(
            index=4,
            name="Morgan Lee, MS, FASHP",
            position="Chief Information Officer & SVP",
            company="Vanguard Academic Medical Center",
            background="30+ years in healthcare informatics and clinical operations; Fellow of Health-System Pharmacists. MS in Health Informatics.",
            expertise="Academic medical center digital transformation, federated clinical data registries, predictive sepsis analytics, and clinical research IT enablement.",
            source_url="https://example.com/leadership/executive-team",
            source_title="Vanguard Leadership",
        ),
        CandidateProfile(
            index=5,
            name="Taylor Reed, MBA, FACHE",
            position="Chief Digital & Information Officer",
            company="Integrated Health Partners",
            background="Former CDIO at Regional Health System and SVP & CIO at National Health Alliance. CHIME-HIMSS Healthcare Leadership recognition.",
            expertise="AI governance frameworks in health systems, integrated telehealth platforms, enterprise ERP/EHR merger integrations, and digital workforce enablement.",
            source_url="https://example.com/about/who-we-are/leadership",
            source_title="Integrated Health Leadership",
        ),
    ]


def _write_or_print(content: str, output_path: Optional[str], *, is_csv: bool = False) -> int:
    """Write output to a file (with CSV-safe newlines) or stdout."""
    if output_path is not None:
        # CSV strings from csv.DictWriter already contain CRLF; newline="" prevents \r\r\n on Windows.
        open_kwargs: Dict[str, Any] = {"encoding": "utf-8", "newline": ""} if is_csv else {"encoding": "utf-8"}
        try:
            with open(output_path, "w", **open_kwargs) as f:
                f.write(content)
        except OSError as exc:
            print(f"Error writing file '{output_path}': {exc}", file=sys.stderr)
            return 1
        return 0

    if is_csv:
        sys.stdout.write(content)
    else:
        print(content)
    return 0


def main() -> int:
    configure_utf8_stdio()

    parser = argparse.ArgumentParser(
        description="Talent Search & Executive Intelligence Engine - Generates search strategies and formats candidate profiles."
    )
    parser.add_argument("--role", type=non_empty_str, default="Chief Information Officer", help="Target executive role (e.g. 'Chief Actuary', 'CIO')")
    parser.add_argument("--industry", type=non_empty_str, default="Healthcare", help="Target industry (e.g. 'Healthcare', 'Health Insurance')")
    parser.add_argument("--location", type=str, default="United States", help="Geographical location filter")
    parser.add_argument("--count", type=positive_int, default=5, help="Number of target candidates (default: 5)")
    parser.add_argument("--keywords", nargs="*", default=[], help="Specific keywords or focus areas (e.g. 'Generative AI', 'Cloud')")
    parser.add_argument("--format", choices=["markdown", "json", "csv"], default="markdown", help="Output format (default: markdown)")
    parser.add_argument("--output", type=non_empty_str, default=None, help="Output file path (prints to stdout if not specified)")
    parser.add_argument("--generate-queries-only", action="store_true", help="Print generated search queries and exit")
    parser.add_argument("--sample", action="store_true", help="Generate report using synthetic sample profiles")

    args = parser.parse_args()

    strategy = SearchStrategy.generate(
        role=args.role,
        industry=args.industry,
        location=args.location,
        keywords=args.keywords,
    )

    if args.generate_queries_only:
        lines = [f"=== Search Queries for: {args.role} ({args.industry}) ==="]
        lines.extend(f"[{i}] {q}" for i, q in enumerate(strategy.queries, 1))
        rc = _write_or_print("\n".join(lines) + ("\n" if args.output is not None else ""), args.output)
        if rc == 0 and args.output is not None:
            print(f"Successfully exported {len(strategy.queries)} search queries to {args.output}", file=sys.stderr)
        return rc

    if not args.sample:
        print(
            "Error: Live candidate sourcing requires an external search provider. "
            "Pass --generate-queries-only to emit search queries or --sample for demo profiles.",
            file=sys.stderr,
        )
        return 2

    candidates = get_curated_sample_profiles(args.role)[: args.count]

    if args.format == "json":
        output_str = render_json(candidates)
    elif args.format == "csv":
        output_str = render_csv(candidates)
    else:
        output_str = render_markdown_table(candidates)

    rc = _write_or_print(output_str, args.output, is_csv=(args.format == "csv"))
    if rc == 0 and args.output is not None:
        print(f"Successfully exported {len(candidates)} candidate profiles to {args.output}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
