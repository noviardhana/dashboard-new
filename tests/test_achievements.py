from pipeline import achievements


def test_gi_tiers_are_flattened():
    raw = {"0": {"name": "Cat", "achievements": [
        {"id": 1, "name": "A", "desc": "d", "reward": 5},
        [{"id": 2, "name": "B", "desc": "d", "reward": 5}, {"id": 3, "name": "B", "desc": "d", "reward": 10}]]}}
    assert list(achievements.parse_lookup("gi", raw)) == ["1", "2", "3"]


def test_star_rail_series_reward_and_hidden():
    meta = achievements.parse_hsr_meta(
        [{"AchievementID": 1, "SeriesID": 7, "QuestID": 1, "ShowType": "ShowAfterFinish"}],
        [{"SeriesID": 7, "SeriesTitle": {"Hash": 9}}], [{"QuestID": 1, "RewardID": 5}],
        [{"RewardID": 5, "Hcoin": 10}], {"9": "Eager for Battle"})
    out = achievements.parse_lookup("hsr", {"1": {"series_id": "7", "title": "T", "desc": "D"}}, meta)
    assert (out["1"]["category"], out["1"]["reward"], out["1"]["hidden"]) == ("Eager for Battle", 10, True)


def test_done_flag_summary_and_mask():
    lookup = {str(i): {"category": "C", "name": "n", "desc": "d", "reward": 5} for i in (1, 2, 3)}
    df = achievements.build_table(lookup, {800000000: {1, 2}}, mask=True)
    assert df["done"].tolist() == [True, True, False]
    assert df["uid"].iloc[0] == "80xxxxx00"
    row = achievements.summarize(df).iloc[0]
    assert (row["done"], row["total"], row["reward_left"]) == (2, 3, 5)


def test_star_rail_placeholders_are_filled():
    text = "{LAYOUT_MOBILE#Tap}{LAYOUT_CONTROLLER#Press}{LAYOUT_KEYBOARD#Click} {NICKNAME}"
    assert achievements.fill_placeholders(text) == "Click Trailblazer"
