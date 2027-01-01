"""Check completeness before publishing presentation graphics."""
from types import SimpleNamespace

import pytest
from rp1_analysis_v1 import presentation_export as export


def test_export_requires_each_configured_format_and_exact_inventory(tmp_path):
    spec = SimpleNamespace(export_id="test_map", group="study", formats=("png", "pdf"),
                           output_filename="test_map.{format}")
    (tmp_path / "study").mkdir()
    for name in (export.AGGREGATE_MANIFEST_NAME, export.AGGREGATE_REPORT_NAME):
        (tmp_path / name).write_text("test", encoding="utf-8")
    png = tmp_path / "study/test_map.png"
    png.write_bytes(bytes.fromhex("89504e470d0a1a0a"))
    records = [dict(export_id="test_map", status="PASS", output_path="study/test_map.png",
                    output_format="png", output_sha256=export.sha256_file(png))]
    export._write_aggregate_output_inventory(tmp_path)

    def check(formats=None):
        export._validate_aggregate_estate(
            staging=tmp_path, selected=(spec,), records=records,
            overall_status="PASS", requested_formats=formats,
        )

    with pytest.raises(export.PresentationOutputError, match="figure format"):
        check()
    check(("png",))
    records.append(records[0])
    with pytest.raises(export.PresentationOutputError, match="duplicate"):
        check(("png",))
    records.pop()
    (tmp_path / export.AGGREGATE_REPORT_NAME).write_text("altered", encoding="utf-8")
    with pytest.raises(export.PresentationOutputError, match="inventory mismatch"):
        check(("png",))
