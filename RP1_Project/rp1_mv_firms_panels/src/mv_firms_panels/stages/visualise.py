"""Summarise balanced monthly panels while preserving unavailable observations.

The two levels describe the same study at different spatial scales. Compute their
totals separately. A missing measurement is distinct from an observed zero.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from mv_firms_panels.core.archive_authority import STARTS
from mv_firms_panels.core.config import AppConfig, candidate_format_order
from mv_firms_panels.core.hashing import sha256_file
from mv_firms_panels.io.paths import build_run_dir, panel_monthly_wide_path
from mv_firms_panels.io.writers import stable_sort_df, write_dataframe_csv, write_json


class VisualiseError(ValueError):
    """Raised when visualise fails."""


@dataclass(frozen=True)
class VisualiseResult:
    summaries_monthly: pd.DataFrame
    qa_summary: dict[str, object]
    summaries_monthly_path: Path | None = None
    figures_dir: Path | None = None
    qa_summary_path: Path | None = None
    manifest_path: Path | None = None


def _discover_panel_path(run_dir: Path, *, cfg: AppConfig) -> Path:
    pref = cfg.outputs.write_formats.get("monthly_panels", ["csv.gz", "csv"])
    candidates = candidate_format_order(pref, context="outputs.write_formats.monthly_panels")
    for fmt in candidates:
        p = panel_monthly_wide_path(run_dir=run_dir, fmt=fmt)
        if p.exists():
            return p
    return panel_monthly_wide_path(run_dir=run_dir, fmt=candidates[0] if candidates else "csv.gz")


def _safe_import_matplotlib():
    try:
        import matplotlib.pyplot as plt  # type: ignore

        return plt
    except Exception:
        return None


def _calendar_series(df: pd.DataFrame, key: str) -> pd.DataFrame:
    """Index a single reporting level by consecutive months, including missing months."""
    labels = df[key].astype("string")
    if df.empty or not labels.str.fullmatch(r"[0-9]{6}", na=False).all():
        raise VisualiseError("Monthly totals require six-digit YYYYMM codes")
    dates = pd.to_datetime(labels, format="%Y%m", errors="coerce").dt.to_period("M")
    if dates.isna().any() or dates.duplicated().any():
        raise VisualiseError("Monthly totals require one valid entry per reporting month")
    return df.set_index(dates).reindex(pd.period_range(dates.min(), dates.max(), freq="M"))


def check_visualise_reuse(run_dir: Path, cfg: AppConfig, *, make_plots: bool) -> None:
    """Do not reuse stale totals, foreign plot files or summaries of a different panel."""
    manifest = json.loads((run_dir / "qa/visualise_manifest.json").read_text(encoding="utf-8"))
    panel = _discover_panel_path(run_dir, cfg=cfg)
    if manifest.get("missing_totals") != "preserve" or manifest.get("month_axis") != "calendar":
        raise VisualiseError("The summary lacks calendar or missing-value checks")
    if manifest.get("panel_sha256") != sha256_file(panel):
        raise VisualiseError("The monthly panel has changed")
    summary = run_dir / "qa/visualise_summary.json"
    totals = run_dir / "summaries/panel_monthly_totals_by_level.csv.gz"
    for key, path in (("qa_summary_json", summary), ("summaries_monthly_csv_gz", totals)):
        if manifest[key]["sha256"] != sha256_file(path):
            raise VisualiseError(f"Changed visualisation output {path.name}")
    if make_plots:
        levels = json.loads(summary.read_text(encoding="utf-8"))["steps"]["monthly_totals"]["levels"]
        expected = {
            f"timeseries_{level}.{ext}" for level in levels for ext in ("png", "pdf")
        }
        entries = {Path(row["path"]).name: row["sha256"] for row in manifest.get("figures", [])}
        if set(entries) != expected or any(
            sha256_file(run_dir / "figures" / name) != digest for name, digest in entries.items()
        ):
            raise VisualiseError("The requested figures are incomplete or changed")


def _plot_timeseries(
    *,
    df: pd.DataFrame,
    out_dir: Path,
    level: str,
    x: str,
    y_cols: Sequence[str],
    title: str,
) -> list[Path]:
    """Draw one time step per calendar month, leaving gaps in unavailable series."""
    plt = _safe_import_matplotlib()
    if plt is None:
        return []

    plot_df = _calendar_series(df, x)
    dates = plot_df.index
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    names = {"viirs_det_nh": "VIIRS", "modis_det_nh": "MODIS"}
    colours = {"viirs_det_nh": "#006a87", "modis_det_nh": "#ba5017"}
    try:
        for col in y_cols:
            if col in plot_df:
                values = plot_df[col].to_numpy(dtype=float, na_value=float("nan"))
                ax.plot(
                    range(len(dates)), values, label=names.get(col, col),
                    color=colours.get(col), linewidth=1.25, marker=".", markersize=2.5,
                )
        if len(dates) > 36:
            january = [i for i, month in enumerate(dates) if month.month == 1]
            ticks = january[::max(1, (len(january) + 11) // 12)]
            labels = [str(dates[i].year) for i in ticks]
        else:
            ticks = list(range(0, len(dates), max(1, (len(dates) + 7) // 8)))
            labels = [dates[i].strftime("%b %Y") for i in ticks]
        ax.set_xticks(ticks, labels)
        ax.set_xlim(-0.5, len(dates) - 0.5)
        ax.set_ylim(bottom=0, top=max(1, ax.get_ylim()[1]))
        ax.set_title(title, loc="left", fontsize=11, pad=12)
        ax.set_ylabel("Nominal and high confidence detections")
        ax.set_xlabel("Month (UTC)")
        ax.grid(axis="y", alpha=0.22)
        ax.spines[["top", "right"]].set_visible(False)
        if ax.lines:
            ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2, frameon=False)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"timeseries_{level}".replace("/", "_")
        png = out_dir / f"{stem}.png"
        pdf = out_dir / f"{stem}.pdf"
        fig.savefig(png, dpi=150)
        fig.savefig(pdf, metadata={"CreationDate": None, "ModDate": None})
    finally:
        plt.close(fig)
    return [png, pdf]


def visualise(
    *,
    cfg: AppConfig,
    repo_root: Path,
    run_id: str,
    panel_monthly_path: Path | None = None,
    panel_monthly_df: pd.DataFrame | None = None,
    write_outputs: bool = True,
    make_plots: bool = True,
) -> VisualiseResult:
    """Produce deterministic summaries (and optional plots) from panel_monthly."""

    repo_root = Path(repo_root)
    run_dir = build_run_dir(
        repo_root=repo_root, outputs_base_dir=cfg.outputs.base_dir, run_id=run_id
    )

    qa: dict[str, object] = {
        "stage": "visualise",
        "run_id": run_id,
        "ts_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "steps": {},
        "plots": {"requested": bool(make_plots), "written": 0},
    }

    panel_hash = None
    if panel_monthly_df is None:
        p = panel_monthly_path or _discover_panel_path(run_dir, cfg=cfg)
        if not p.exists():
            raise VisualiseError(f"panel_monthly not found: {p}")
        panel_hash = sha256_file(p)
        panel = pd.read_csv(p)
        qa["steps"]["read_panel_monthly"] = {
            "path": p.relative_to(repo_root).as_posix(),
            "n_rows": int(len(panel)),
        }
    else:
        panel = panel_monthly_df.copy()
        qa["steps"]["read_panel_monthly"] = {"source": "in-memory", "n_rows": int(len(panel))}

    required = ["level", "unit_id", "yyyymm", "year", "month"]
    missing = [c for c in required if c not in panel.columns]
    if missing:
        raise VisualiseError(f"panel_monthly missing required columns: {missing}")

    metric_cols = [
        "viirs_det_low",
        "viirs_det_nominal",
        "viirs_det_high",
        "viirs_det_nh",
        "viirs_frp_active_days",
        "viirs_frp_sum_daily_max_mw",
        "modis_det_low",
        "modis_det_nominal",
        "modis_det_high",
        "modis_det_nh",
        "modis_frp_active_days",
        "modis_frp_sum_daily_max_mw",
    ]
    metric_cols = [c for c in metric_cols if c in panel.columns]

    group = ["level", "yyyymm", "year", "month"]
    # An entirely unavailable sensor month must remain blank in both reporting levels.
    for col in metric_cols:
        panel[col] = pd.to_numeric(panel[col], errors="raise")
    sums = panel.groupby(group, dropna=False)[metric_cols].sum(min_count=1).reset_index()
    sums = stable_sort_df(sums, ["level", "yyyymm"])

    qa["steps"]["monthly_totals"] = {
        "n_groups": int(len(sums)),
        "levels": sorted([str(x) for x in sums["level"].dropna().unique().tolist()]),
        "metric_cols": metric_cols,
        "missing_by_metric": {col: int(sums[col].isna().sum()) for col in metric_cols},
    }

    summaries_monthly_path: Path | None = None
    figures_dir: Path | None = None
    qa_path: Path | None = None
    manifest_path: Path | None = None

    written_plots: list[Path] = []
    if write_outputs:
        out_dir = run_dir / "summaries"
        summaries_monthly_path = out_dir / "panel_monthly_totals_by_level.csv.gz"
        write_dataframe_csv(
            df=sums, path=summaries_monthly_path, sort_keys=["level", "yyyymm"], column_order=None
        )

        if make_plots:
            figures_dir = run_dir / "figures"
            y_cols = [c for c in ["viirs_det_nh", "modis_det_nh"] if c in sums.columns]
            for level in sorted([str(x) for x in sums["level"].dropna().unique().tolist()]):
                sub = sums.loc[sums["level"].astype(str) == level].copy()
                label = {"acz": "agro-climatic zones", "district": "districts"}.get(level, level)
                title = f"Monthly active-fire detections across {label}"
                viirs = cfg.io.inputs.firms_points.get("viirs")
                first = STARTS["viirs"]
                if (
                    viirs is not None and viirs.input_profile == "ghana_firms_archive_sp_v1"
                    and "viirs_det_nh" in sub
                    and sub.loc[sub["yyyymm"].astype(str) == first.strftime("%Y%m"), "viirs_det_nh"].notna().any()
                ):
                    title += f"\nVIIRS coverage begins on {first:%d %B %Y} (partial month)."
                written_plots.extend(
                    _plot_timeseries(
                        df=sub,
                        out_dir=figures_dir,
                        level=level,
                        x="yyyymm",
                        y_cols=y_cols,
                        title=title,
                    )
                )

        qa["plots"]["written"] = int(len(written_plots))
        qa["plots"]["files"] = [p.name for p in sorted(written_plots)]

        qa_dir = run_dir / "qa"
        qa_path = qa_dir / "visualise_summary.json"
        write_json(obj=qa, path=qa_path)

        manifest: dict[str, object] = {
            "missing_totals": "preserve",
            "month_axis": "calendar",
            "panel_sha256": panel_hash,
            "summaries_monthly_csv_gz": {
                "path": summaries_monthly_path.relative_to(repo_root).as_posix(),
                "sha256": sha256_file(summaries_monthly_path),
            },
            "qa_summary_json": {
                "path": qa_path.relative_to(repo_root).as_posix(),
                "sha256": sha256_file(qa_path),
            },
        }
        if written_plots:
            manifest["figures"] = [
                {"path": p.relative_to(repo_root).as_posix(), "sha256": sha256_file(p)}
                for p in sorted(written_plots)
            ]

        manifest_path = run_dir / "qa" / "visualise_manifest.json"
        write_json(obj=manifest, path=manifest_path)

    return VisualiseResult(
        summaries_monthly=sums,
        qa_summary=qa,
        summaries_monthly_path=summaries_monthly_path,
        figures_dir=figures_dir,
        qa_summary_path=qa_path,
        manifest_path=manifest_path,
    )
