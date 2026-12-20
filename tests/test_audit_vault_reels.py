import copy
import json
import os
import pathlib
import subprocess
import sys
from unittest import mock

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_all_74_vault_reels as audit  # noqa: E402


CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
RESULTS_PATH = REPO_ROOT / "catalog" / "vault_75_audit_results.json"

PRE_SYNC_22_MISMATCHES = {
    "FOX40-0016": "4K Drone",
    "FOX40-0017": "4K Drone",
    "FOX40-0019": "4K Drone",
    "FOX40-0020": "4K Drone",
    "FOX40-0021": "4K Drone",
    "FOX40-0033": "Apple ProRes 422",
    "FOX40-0034": "Audio 48kHz",
    "FOX40-1031": "1080i Broadcast",
    "FOX40-1032": "1080i Broadcast",
    "FOX40-1033": "1080i Broadcast",
    "FOX40-1034": "1080i Broadcast",
    "FOX40-1035": "1080i Broadcast",
    "FOX40-1036": "1080i Broadcast",
    "FOX40-1037": "1080i Broadcast",
    "FOX40-1038": "1080i Broadcast",
    "FOX40-1039": "1080i Broadcast",
    "FOX40-1040": "1080i Broadcast",
    "FOX40-1041": "1080i Broadcast",
    "FOX40-1042": "1080i Broadcast",
    "FOX40-1043": "1080i Broadcast",
    "FOX40-1044": "1080i Broadcast",
    "FOX40-1045": "1080i Broadcast",
}

LEGACY_ALREADY_DONE_TIER1_IDS = {
    "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",  # BLOOPER1
    "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",  # BLOOPER2
    "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",  # BLOOPER3
    "1NlFJDslffHq8szGOYF-rJKP0awNeGd97",  # DJI_0007
    "14ao2wAJtb4NX55FqmNvF8OynO3CDdHET",  # DJI_0011
    "11mptqIMSj8KcZdp_3SFtY-2ZtOkaEb8i",  # PUENTE1
    "1Uzg5Olv1n36v3GBn5z5-fDuDg5XMTGbv",  # CURTIS_DEAN_ANDERSON
    "1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX",  # MARIO_GARCIA
    "1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS",  # NOR_CAL_RAPIST
}


@pytest.fixture(scope="module")
def master_catalog():
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vault_results():
    return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))


def make_mock_ffprobe_multi_audio():
    return {
        "format": {
            "duration": "125.42",
            "bit_rate": "170100000",
            "tags": {
                "creation_time": "2009-08-27T14:22:10.000000Z",
                "location": "+38.5816-121.4944/",
            },
        },
        "streams": [
            {
                "index": 0,
                "codec_type": "video",
                "codec_name": "rawvideo",
                "codec_tag_string": "2vuy",
                "width": 720,
                "height": 486,
                "r_frame_rate": "30000/1001",
                "avg_frame_rate": "30000/1001",
                "field_order": "bt",
                "pix_fmt": "uyvy422",
                "color_space": "smpte170m",
                "color_primaries": "smpte170m",
                "color_transfer": "bt709",
                "sample_aspect_ratio": "10:11",
                "display_aspect_ratio": "4:3",
                "bit_rate": "167790000",
                "nb_frames": "3759",
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "pcm_s24le",
                "codec_tag_string": "in24",
                "channels": 2,
                "channel_layout": "stereo",
                "sample_rate": "48000",
                "bit_rate": "2304000",
                "bits_per_sample": 24,
            },
            {
                "index": 2,
                "codec_type": "audio",
                "codec_name": "pcm_s16be",
                "codec_tag_string": "twos",
                "channels": 1,
                "channel_layout": "mono",
                "sample_rate": "48000",
                "bit_rate": "768000",
                "bits_per_sample": 16,
            },
        ],
    }


def make_mock_ffprobe_silent_drone():
    return {
        "format": {
            "duration": "312.50",
            "bit_rate": "44900000",
            "tags": {"creation_time": "2018-11-13T16:05:00.000000Z"},
        },
        "streams": [
            {
                "index": 0,
                "codec_type": "video",
                "codec_name": "h264",
                "codec_tag_string": "avc1",
                "width": 2720,
                "height": 1530,
                "r_frame_rate": "30000/1001",
                "avg_frame_rate": "30000/1001",
                "field_order": "progressive",
                "pix_fmt": "yuv420p",
                "color_space": "bt709",
                "color_primaries": "bt709",
                "color_transfer": "bt709",
                "sample_aspect_ratio": "1:1",
                "display_aspect_ratio": "16:9",
                "bit_rate": "44850000",
                "nb_frames": "9365",
            }
        ],
    }


def test_default_selection_tier1_and_tier2(master_catalog):
    selected = audit.select_target_assets(master_catalog)
    assert len(selected) == 99

    t1 = [a for a in selected if a["tier"] == audit.TIER_1]
    t2 = [a for a in selected if a["tier"] == audit.TIER_2]
    assert len(t1) == 30
    assert len(t2) == 69

    # Includes Untitled_ reels (8 Tier 1 + 4 Tier 2)
    untitled = [a for a in selected if "Untitled_" in a["drive_name"]]
    assert len(untitled) == 12

    # Includes all 9 Tier 1 reels previously skipped via ALREADY_DONE
    selected_ids = {a["drive_id"] for a in selected}
    assert LEGACY_ALREADY_DONE_TIER1_IDS.issubset(selected_ids)


def test_tier_and_drive_id_cli_filters(master_catalog):
    assert len(audit.select_target_assets(master_catalog, tiers=["1"])) == 30
    assert len(audit.select_target_assets(master_catalog, tiers=["2"])) == 69

    expected_t3_unique = len(
        {
            a["drive_id"]
            for a in master_catalog
            if audit.is_video_asset(a) and a["tier"] == audit.TIER_3
        }
    )
    expected_all_unique = len(
        {a["drive_id"] for a in master_catalog if audit.is_video_asset(a)}
    )
    assert len(audit.select_target_assets(master_catalog, tiers=["3"])) == expected_t3_unique
    assert len(audit.select_target_assets(master_catalog, tiers=["all"])) == expected_all_unique

    # Drive ID filter works even for a Tier 3 video when --tier is omitted
    fire_id = "1goIqLQTDKdYu6q1JvvpMj4Zeb_rsiS_M"
    by_id = audit.select_target_assets(master_catalog, drive_ids=[fire_id])
    assert [a["drive_id"] for a in by_id] == [fire_id]


def test_stub_detection_covers_all_41_stubs_including_fox40_0066(master_catalog):
    stubs = [a for a in master_catalog if audit.is_video_stub(a)]
    assert len(stubs) == 41

    stub_ids = {a["id"] for a in stubs}
    assert "FOX40-0066" in stub_ids

    fox66 = next(a for a in stubs if a["id"] == "FOX40-0066")
    assert fox66["size_bytes"] == 111
    assert fox66["tier"] == audit.TIER_2


def test_inspect_one_quarantines_stub_without_download_or_probe(master_catalog, tmp_path):
    fox66 = next(a for a in master_catalog if a["id"] == "FOX40-0066")
    results = {}
    results_path = tmp_path / "vault_results.json"

    with mock.patch.object(audit.subprocess, "run") as mock_run:
        rec = audit.inspect_one(
            idx=1,
            total=99,
            asset=fox66,
            results=results,
            results_path=results_path,
            contacts_dir=tmp_path / "contacts",
            temp_dl_dir=tmp_path / "temp_dl",
        )

    mock_run.assert_not_called()
    assert rec is not None
    assert rec["status"] == "quarantined"
    assert rec["quarantined"] is True
    assert "111 bytes" in rec["quarantine_reason"]
    assert fox66["drive_id"] in results
    assert results_path.exists()
    assert audit.is_record_complete(rec) is True


def test_parse_ffprobe_metadata_full_schema_multi_audio(master_catalog, tmp_path):
    asset = next(a for a in master_catalog if a["id"] == "FOX40-0001")
    rec = audit.parse_ffprobe_metadata(
        meta=make_mock_ffprobe_multi_audio(),
        asset=asset,
        idx=1,
        contact_path=tmp_path / "contact_01.jpg",
        mean_db="-24.1 dB",
        max_db="-3.2 dB",
        elapsed_sec=4.2,
    )

    for field in audit.REQUIRED_TELEMETRY_FIELDS:
        assert field in rec

    assert rec["pix_fmt"] == "uyvy422"
    assert rec["color_space"] == "smpte170m"
    assert rec["color_primaries"] == "smpte170m"
    assert rec["color_transfer"] == "bt709"
    assert rec["sample_aspect_ratio"] == "10:11"
    assert rec["display_aspect_ratio"] == "4:3"
    assert rec["avg_frame_rate"] == "30000/1001"
    assert rec["bit_rate"] == 167790000
    assert rec["nb_frames"] == 3759
    assert rec["audio_sample_rate"] == 48000
    assert rec["audio_stream_count"] == 2
    assert len(rec["audio_streams"]) == 2
    assert rec["audio_streams"][0]["codec_name"] == "pcm_s24le"
    assert rec["audio_streams"][0]["channels"] == 2
    assert rec["audio_streams"][1]["codec_name"] == "pcm_s16be"
    assert rec["audio_streams"][1]["channels"] == 1
    assert audit.is_record_complete(rec) is True


def test_parse_ffprobe_metadata_silent_drone(master_catalog, tmp_path):
    asset = next(a for a in master_catalog if a["id"] == "FOX40-0016")
    rec = audit.parse_ffprobe_metadata(
        meta=make_mock_ffprobe_silent_drone(),
        asset=asset,
        idx=1,
        contact_path=tmp_path / "contact_01.jpg",
    )
    assert rec["audio_codec"] is None
    assert rec["audio_channels"] == 0
    assert rec["audio_sample_rate"] is None
    assert rec["audio_stream_count"] == 0
    assert rec["audio_streams"] == []
    assert audit.is_record_complete(rec) is True


def test_reprobe_incomplete_cached_record_and_devnull_and_cleanup(
    master_catalog, vault_results, tmp_path
):
    asset = next(a for a in master_catalog if a["id"] == "FOX40-0006")
    legacy_rec = copy.deepcopy(vault_results[asset["drive_id"]])
    assert audit.is_record_complete(legacy_rec) is False

    contacts_dir = tmp_path / "contacts"
    contacts_dir.mkdir(parents=True, exist_ok=True)
    slug = f"01_{audit.clean_slug(asset['drive_name'])}"
    # Even when contact sheet already exists, incomplete schema must trigger re-probe
    (contacts_dir / f"contact_{slug}.jpg").write_bytes(b"old-contact")

    results = {asset["drive_id"]: legacy_rec}
    results_path = tmp_path / "vault_results.json"
    temp_dl_dir = tmp_path / "temp_dl"
    probe_json = json.dumps(make_mock_ffprobe_multi_audio())

    recorded_cmds = []

    def fake_run(cmd, **kwargs):
        recorded_cmds.append(cmd)
        if cmd[0] == audit.FFPROBE_BIN:
            return subprocess.CompletedProcess(cmd, 0, stdout=probe_json, stderr="")
        if cmd[0] == audit.FFMPEG_BIN and "volumedetect" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="",
                stderr="mean_volume: -25.0 dB\nmax_volume: -4.0 dB\n",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with mock.patch.object(audit.subprocess, "run", side_effect=fake_run):
        upgraded = audit.inspect_one(
            idx=1,
            total=1,
            asset=asset,
            results=results,
            results_path=results_path,
            contacts_dir=contacts_dir,
            temp_dl_dir=temp_dl_dir,
        )

    assert upgraded is not None
    assert audit.is_record_complete(upgraded) is True
    assert upgraded["pix_fmt"] == "uyvy422"
    assert upgraded["audio_sample_rate"] == 48000
    assert upgraded["audio_stream_count"] == 2

    # Confirm volumedetect used os.devnull (never Windows "NUL")
    vol_cmds = [c for c in recorded_cmds if "volumedetect" in c]
    assert len(vol_cmds) == 1
    assert vol_cmds[0][-1] == os.devnull

    # Confirm temp download work directory was cleaned up in finally
    assert not (temp_dl_dir / slug).exists()

    # Subsequent call with complete record and existing contact sheet should skip
    with mock.patch.object(audit.subprocess, "run") as mock_run_second:
        skipped = audit.inspect_one(
            idx=1,
            total=1,
            asset=asset,
            results=results,
            results_path=results_path,
            contacts_dir=contacts_dir,
            temp_dl_dir=temp_dl_dir,
        )
    mock_run_second.assert_not_called()
    assert skipped == upgraded


def test_cleanup_temp_dir_on_probe_failure(master_catalog, tmp_path):
    asset = next(a for a in master_catalog if a["id"] == "FOX40-0001")
    temp_dl_dir = tmp_path / "temp_dl"
    slug = f"01_{audit.clean_slug(asset['drive_name'])}"

    def failing_run(cmd, **kwargs):
        if cmd[0] == audit.FFPROBE_BIN:
            raise subprocess.CalledProcessError(1, cmd, stderr="corrupt stream")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with mock.patch.object(audit.subprocess, "run", side_effect=failing_run):
        res = audit.inspect_one(
            idx=1,
            total=1,
            asset=asset,
            results={},
            results_path=tmp_path / "vault_results.json",
            contacts_dir=tmp_path / "contacts",
            temp_dl_dir=temp_dl_dir,
        )

    assert res is None
    assert not (temp_dl_dir / slug).exists()


def test_derive_canonical_format_mapping():
    assert audit.derive_canonical_format(
        {"video_codec": "rawvideo", "codec_tag": "2vuy", "width": 720, "height": 486, "field_order": "bt"}
    ) == ("Uncompressed 8-bit YUV", "Uncompressed 8-bit YUV")

    assert audit.derive_canonical_format(
        {"video_codec": "prores", "codec_tag": "apcn", "width": 720, "height": 486, "field_order": "bt"}
    ) == ("Apple ProRes 422", "Apple ProRes 422")

    assert audit.derive_canonical_format(
        {
            "drive_name": "Old_desktop_stuff__DJI_0009_9223099.MOV",
            "video_codec": "h264",
            "codec_tag": "avc1",
            "width": 2720,
            "height": 1530,
            "field_order": "progressive",
        }
    ) == ("2.7K Drone", "2.7K Drone")

    assert audit.derive_canonical_format(
        {
            "drive_name": "Old_desktop_stuff__DJI_9999.MOV",
            "video_codec": "h264",
            "codec_tag": "avc1",
            "width": 3840,
            "height": 2160,
            "field_order": "progressive",
        }
    ) == ("4K Drone", "4K Drone")

    assert audit.derive_canonical_format(
        {
            "video_codec": "mpeg2video",
            "codec_tag": "xdv9",
            "width": 1280,
            "height": 720,
            "fps": "60000/1001",
            "field_order": "progressive",
        }
    ) == ("720p60 Broadcast", "720p60 Broadcast")

    assert audit.derive_canonical_format(
        {
            "video_codec": "mpeg2video",
            "codec_tag": "[0][0][0][0]",
            "width": 1920,
            "height": 1080,
            "fps": "30000/1001",
            "field_order": "tt",
        }
    ) == ("1080i Broadcast", "1080i Broadcast")

    assert audit.derive_canonical_format(
        {"video_codec": None, "audio_codec": "pcm_s24le"}
    ) == ("Audio 48kHz", "Audio 48kHz")

    assert audit.derive_canonical_format({"status": "quarantined", "quarantined": True}) is None


def test_sync_catalog_dry_run_detects_all_22_mismatches_zero_false_positives(
    master_catalog, tmp_path
):
    # Reconstruct pre-sync catalog state for the 22 known mismatches and 41 stubs
    pre_sync = copy.deepcopy(master_catalog)
    for item in pre_sync:
        item.pop("quarantined", None)
        item.pop("quarantine_reason", None)
        if item["id"] in PRE_SYNC_22_MISMATCHES:
            orig_label = PRE_SYNC_22_MISMATCHES[item["id"]]
            item["format"] = orig_label
            item["quality_badge"] = orig_label

    temp_catalog = tmp_path / "master_catalog.json"
    original_text = json.dumps(pre_sync, indent=2) + "\n"
    temp_catalog.write_text(original_text, encoding="utf-8")

    summary = audit.sync_catalog(
        catalog_path=temp_catalog,
        results_path=RESULTS_PATH,
        dry_run=True,
        docs_dir=REPO_ROOT / "docs",
    )

    assert summary["audited_records_count"] == 75
    assert summary["format_mismatches_count"] == 22
    changed_ids = {ch["id"] for ch in summary["format_changes"]}
    assert changed_ids == set(PRE_SYNC_22_MISMATCHES.keys())
    assert summary["quarantined_stubs_count"] == 41

    # Dry run must not mutate disk
    assert temp_catalog.read_text(encoding="utf-8") == original_text

    # Apply sync and verify backward-compatible fields + idempotency
    audit.sync_catalog(
        catalog_path=temp_catalog,
        results_path=RESULTS_PATH,
        dry_run=False,
        docs_dir=REPO_ROOT / "docs",
    )
    updated = json.loads(temp_catalog.read_text(encoding="utf-8"))
    assert len(updated) == len(pre_sync)
    orig_keys = set(pre_sync[0].keys())
    for item in updated:
        assert orig_keys.issubset(set(item.keys()))

    fox34 = next(a for a in updated if a["id"] == "FOX40-0034")
    assert fox34["format"] == "720p60 Broadcast"
    fox16 = next(a for a in updated if a["id"] == "FOX40-0016")
    assert fox16["format"] == "2.7K Drone"
    fox66 = next(a for a in updated if a["id"] == "FOX40-0066")
    assert fox66["quarantined"] is True

    # Re-running dry-run after sync reports 0 mismatches
    post_summary = audit.sync_catalog(
        catalog_path=temp_catalog,
        results_path=RESULTS_PATH,
        dry_run=True,
        docs_dir=REPO_ROOT / "docs",
    )
    assert post_summary["format_mismatches_count"] == 0


def test_default_audit_never_modifies_catalog(master_catalog, tmp_path):
    temp_catalog = tmp_path / "master_catalog.json"
    raw = json.dumps(master_catalog, indent=2) + "\n"
    temp_catalog.write_text(raw, encoding="utf-8")

    audit.main(
        [
            "--catalog",
            str(temp_catalog),
            "--results",
            str(tmp_path / "results.json"),
            "--work-dir",
            str(tmp_path / "work"),
            "--dry-run",
        ]
    )
    assert temp_catalog.read_text(encoding="utf-8") == raw


def test_doc_drive_id_checks_and_portability(master_catalog, tmp_path):
    # Repo docs are aligned and have 0 missing Drive IDs
    repo_checks = audit.check_doc_drive_ids(master_catalog, docs_dir=REPO_ROOT / "docs")
    assert repo_checks["missing_drive_ids"] == []
    assert repo_checks["blooper1_canonical"]["drive_id"] == "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ"

    # Nonexistent Drive ID in a doc is flagged
    bad_docs = tmp_path / "docs"
    bad_docs.mkdir()
    (bad_docs / "02_complete_103_vault_visual_audit.md").write_text(
        "| 10 | `FOR_AMY_2__BLOOPER1.mov` (`1D13W3aRGLab57dB_SS2u3nV3cN-t7G9t`) |\n",
        encoding="utf-8",
    )
    bad_checks = audit.check_doc_drive_ids(master_catalog, docs_dir=bad_docs)
    assert len(bad_checks["missing_drive_ids"]) == 1
    assert bad_checks["missing_drive_ids"][0]["drive_id"] == "1D13W3aRGLab57dB_SS2u3nV3cN-t7G9t"

    # Script source must have no hardcoded Windows user paths or "NUL" redirects
    script_src = (REPO_ROOT / "scripts" / "audit_all_74_vault_reels.py").read_text(
        encoding="utf-8"
    )
    assert r"C:\Users\adam" not in script_src
    assert '"NUL"' not in script_src
    assert "'NUL'" not in script_src
    assert "os.devnull" in script_src
