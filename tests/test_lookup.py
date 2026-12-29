import json

import pytest

BANNERS_JS = """export const banners = {
  standard: [
    {
      name: 'S',
      start: '2000-01-01 00:00:00',
      end: '2200-01-01 00:00:00',
    },
  ],
  characters: [
    {
      name: 'A',
      start: '2025-01-01 00:00:00',
      end: '2025-01-21 17:59:59',
      featured: ['furina'],
      featuredRare: ['xiangling', "angelos'"],
    },
  ],
  weapons: [
    {
      name: 'B',
      start: '2025-01-01 00:00:00',
      end: '2025-01-21 17:59:59',
      featured: ['staff_of_homa'],
    },
  ],
};
"""


@pytest.fixture(scope="module")
def fl():
    from pipeline import fetch_lookup
    return fetch_lookup


def test_parse_banners(fl):
    out = fl.parse_banners(BANNERS_JS)
    assert [b["kind"] for b in out] == ["characters", "weapons"]
    assert out[0]["featured"] == ["furina", "xiangling", "angelos'"]
    assert out[1]["end"] == "2025-01-21 17:59:59"


def test_parse_enka(fl):
    raw = {"10000089": {"NameTextMapHash": 1, "QualityType": "QUALITY_ORANGE"},
           "11301": {"NameTextMapHash": 2, "Rarity": 3},
           "10000005-504": {"NameTextMapHash": 1, "QualityType": "QUALITY_ORANGE"},
           "99": {"NameTextMapHash": 404, "Rarity": 4}}
    assert fl.parse_enka(raw, {"1": "Furina", "2": "Cool Steel"}) == {
        "10000089": {"name": "Furina", "rarity": 5}, "11301": {"name": "Cool Steel", "rarity": 3}}


# ---- publish_lookup (validation + atomic write) ----------------------------------
@pytest.fixture(scope="module")
def utils():
    from pipeline import utils
    return utils


def good(n=60):
    return {str(i): {"name": f"n{i}", "rarity": 4} for i in range(n)}


def test_new_file_is_written(utils, tmp_path):
    path = tmp_path / "l.json"
    assert utils.publish_lookup(path, good(), min_items=50) == "updated"
    assert len(json.loads(path.read_text())) == 60
    assert not list(tmp_path.glob("*.tmp"))


def test_too_small_without_existing_file_fails(utils, tmp_path):
    assert utils.publish_lookup(tmp_path / "l.json", good(10), min_items=50) == "failed"
    assert not (tmp_path / "l.json").exists()


@pytest.mark.parametrize("bad", [
    {**good(), "x": {"name": "x", "rarity": None}},     # no rarity
    {**good(), "x": {"name": None, "rarity": 4}},       # no name
    {**good(), "x": {"name": "x", "rarity": 9}},        # rarity out of range
])
def test_incomplete_download_keeps_the_old_file(utils, tmp_path, bad):
    path = tmp_path / "l.json"
    utils.publish_lookup(path, good(), min_items=50)
    before = path.read_text()
    assert utils.publish_lookup(path, bad, min_items=50) == "kept"
    assert path.read_text() == before


def test_shrunk_download_keeps_the_old_file(utils, tmp_path):
    path = tmp_path / "l.json"
    utils.publish_lookup(path, good(100), min_items=50)
    assert utils.publish_lookup(path, good(60), min_items=50) == "kept"
    assert len(json.loads(path.read_text())) == 100


def test_force_skips_the_checks(utils, tmp_path):
    path = tmp_path / "l.json"
    assert utils.publish_lookup(path, good(5), min_items=50, force=True) == "updated"


def test_finish_exit_codes(utils):
    assert utils.finish({"a": "updated", "b": "kept"}) == 0
    assert utils.finish({"a": "failed"}) == 1
